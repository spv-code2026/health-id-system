"""Face matcher + tracking + extended quality (UKZ-17, P2/P3)."""
from __future__ import annotations

import base64
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.config import settings

MIN_SHORT_SIDE = 480
FACE_PRESENCE_FAIL = 0.50
FACE_PRESENCE_WARN = 0.70
MULTIPLE_FACES_RATE_WARN = 0.50
MULTIPLE_FACES_RATE_FAIL = 0.70
LOST_TRACK_RATE_FAIL = 0.30
BLUR_THRESHOLD = 60.0
HEAD_POSE_YAW_MAX = 25.0
HEAD_POSE_PITCH_MAX = 20.0
HEAD_POSE_ROLL_MAX = 15.0
LIGHTING_BRIGHTNESS_MIN = 40.0
LIGHTING_BRIGHTNESS_MAX = 220.0
OCCLUSION_MAX = 0.10
SAMPLE_EVERY_N = 10
MAX_SAMPLED_FRAMES = 120
IOU_TRACK_THRESHOLD = 0.30


@dataclass
class QualityCheck:
    name: str
    value: float | None
    threshold: float | None
    unit: str
    status: str
    calibration_ref: str = "identity_v1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "threshold": self.threshold,
            "unit": self.unit,
            "status": self.status,
            "calibration_ref": self.calibration_ref,
        }


@dataclass
class VideoAnalysis:
    video_path: str
    total_frames: int
    sampled_frames: int
    faces_detected: int
    multiple_faces_frames: int = 0
    lost_track_frames: int = 0
    no_face_frames: int = 0
    quality_checks: list[QualityCheck] = field(default_factory=list)
    embedding: list[float] | None = None
    overall_quality: str = "not_evaluable"
    reason_codes: list[str] = field(default_factory=list)
    best_preview_b64: str | None = None
    frame_face_candidates: list[list[list[float]]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "video_path": self.video_path,
            "total_frames": self.total_frames,
            "sampled_frames": self.sampled_frames,
            "faces_detected": self.faces_detected,
            "multiple_faces_frames": self.multiple_faces_frames,
            "lost_track_frames": self.lost_track_frames,
            "no_face_frames": self.no_face_frames,
            "quality_checks": [c.to_dict() for c in self.quality_checks],
            "overall_quality": self.overall_quality,
            "reason_codes": self.reason_codes,
            "has_embedding": self.embedding is not None,
        }


def _iou(a: tuple, b: tuple) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return float(inter / union) if union > 0 else 0.0


def _norm_vec(face) -> np.ndarray | None:
    vec = getattr(face, "normed_embedding", None)
    if vec is None:
        vec = getattr(face, "embedding", None)
    if vec is None:
        return None
    arr = np.asarray(vec, dtype=np.float32)
    n = float(np.linalg.norm(arr))
    return (arr / n) if n > 0 else None


def _head_pose_from_landmarks(face) -> tuple[float | None, float | None, float | None]:
    try:
        kps = getattr(face, "kps", None)
        if kps is None or len(kps) < 5:
            return None, None, None
        left_eye, right_eye, nose = kps[0], kps[1], kps[2]
        eye_center_x = (left_eye[0] + right_eye[0]) / 2
        eye_center_y = (left_eye[1] + right_eye[1]) / 2
        eye_dist = abs(right_eye[0] - left_eye[0]) + 1e-6
        yaw = (nose[0] - eye_center_x) / eye_dist * 45.0
        pitch = (nose[1] - eye_center_y) / eye_dist * 30.0
        roll = math.degrees(math.atan2(right_eye[1] - left_eye[1], right_eye[0] - left_eye[0]))
        return float(yaw), float(pitch), float(roll)
    except Exception:
        return None, None, None


def _lighting_score(frame: np.ndarray) -> float | None:
    try:
        return float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
    except Exception:
        return None


def _occlusion_ratio(face) -> float | None:
    try:
        bbox = face.bbox
        w, h = float(bbox[2] - bbox[0]), float(bbox[3] - bbox[1])
        if w <= 0 or h <= 0:
            return None
        aspect = w / h
        return 0.0 if 0.65 <= aspect <= 0.90 else min(0.30, abs(aspect - 0.775))
    except Exception:
        return None


def _encode_face_preview(frame: np.ndarray, face) -> str | None:
    vis = frame.copy()
    x1, y1, x2, y2 = [int(v) for v in face.bbox]
    cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 200, 255), 3)
    kps = getattr(face, "kps", None)
    if kps is not None:
        for kp in kps:
            cv2.circle(vis, (int(kp[0]), int(kp[1])), 5, (0, 255, 128), -1)
    ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buf.tobytes()).decode("ascii") if ok else None


class FaceMatcher:
    def __init__(
        self,
        model_root: str | Path | None = None,
        model_name: str = "buffalo_l",
        providers: list[str] | None = None,
        det_size: tuple[int, int] = (640, 640),
    ) -> None:
        try:
            import onnxruntime as ort
            if hasattr(ort, "preload_dlls"):
                ort.preload_dlls()
        except Exception:
            pass
        from insightface.app import FaceAnalysis

        if providers is None:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]

        resolved_root = Path(model_root) if model_root is not None else settings.resolved_models_dir
        self.model_name = model_name
        self._app = FaceAnalysis(
            name=model_name, root=str(resolved_root), providers=providers
        )
        self._app.prepare(ctx_id=0, det_size=det_size)

    def analyze_video(self, video_path: str | Path) -> VideoAnalysis:
        path = Path(video_path)
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            return VideoAnalysis(
                video_path=str(path),
                total_frames=0, sampled_frames=0, faces_detected=0,
                overall_quality="not_evaluable",
                reason_codes=["media_invalid"],
            )

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        step = max(SAMPLE_EVERY_N, total_frames // MAX_SAMPLED_FRAMES) if total_frames > 0 else SAMPLE_EVERY_N

        sampled = 0
        faces_found = 0
        multiple_faces_frames = 0
        lost_track_frames = 0
        no_face_frames = 0

        scored_embeddings: list[tuple[float, float, np.ndarray]] = []
        frame_face_candidates: list[list[list[float]]] = []
        blurs: list[float] = []
        poses: list[tuple[float, float, float]] = []
        lightings: list[float] = []
        occlusions: list[float] = []

        main_bbox: tuple | None = None
        best_q = -1.0
        best_frame: np.ndarray | None = None
        best_face = None

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % step == 0:
                sampled += 1
                faces = self._app.get(frame)

                chosen = None
                if len(faces) == 0:
                    no_face_frames += 1
                    lost_track_frames += 1
                elif len(faces) > 1:
                    multiple_faces_frames += 1
                    chosen = self._pick_main_face(faces, main_bbox)
                    main_bbox = tuple(chosen.bbox)
                    faces_found += 1
                else:
                    chosen = faces[0]
                    bbox = tuple(chosen.bbox)
                    if main_bbox is not None and _iou(main_bbox, bbox) < IOU_TRACK_THRESHOLD:
                        lost_track_frames += 1
                    main_bbox = bbox
                    faces_found += 1

                if faces:
                    hc_vecs = []
                    all_vecs = []
                    for f in faces:
                        v = _norm_vec(f)
                        if v is None:
                            continue
                        ds = float(getattr(f, "det_score", 0.7) or 0.7)
                        vl = v.tolist()
                        all_vecs.append(vl)
                        if ds >= 0.65:
                            hc_vecs.append(vl)
                    if hc_vecs:
                        frame_face_candidates.append(hc_vecs)
                    elif all_vecs:
                        frame_face_candidates.append(all_vecs)

                if chosen is not None:
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    frame_blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                    blurs.append(frame_blur)

                    bx1, by1, bx2, by2 = [max(0, int(v)) for v in chosen.bbox]
                    roi = gray[min(by1, height):min(by2, height), min(bx1, width):min(bx2, width)]
                    face_blur = float(cv2.Laplacian(roi, cv2.CV_64F).var()) if roi.size > 0 else frame_blur

                    y, p_, r = _head_pose_from_landmarks(chosen)
                    if y is not None:
                        poses.append((y, p_, r))

                    light = _lighting_score(frame)
                    if light is not None:
                        lightings.append(light)

                    occ = _occlusion_ratio(chosen)
                    if occ is not None:
                        occlusions.append(occ)

                    emb = _norm_vec(chosen)
                    if emb is not None:
                        det_score = float(getattr(chosen, "det_score", 0.7) or 0.7)
                        area = max(1.0, float((bx2 - bx1) * (by2 - by1)))
                        pose_w = 1.0
                        if y is not None and p_ is not None:
                            pose_w = max(0.15, 1.0 - (abs(y) / 45.0 + abs(p_) / 35.0) * 0.5)
                        q_weight = (
                            (det_score ** 2)
                            * pose_w
                            * min(2.0, math.sqrt(area) / 100.0)
                            * min(2.0, max(0.2, face_blur / 60.0))
                        )
                        scored_embeddings.append((q_weight, det_score, emb))
                        if q_weight > best_q:
                            best_q = q_weight
                            best_frame = frame.copy()
                            best_face = chosen

            frame_idx += 1

        cap.release()

        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        short_side = min(width, height)
        res_ok = short_side >= MIN_SHORT_SIDE
        checks.append(QualityCheck(
            name="resolution", value=float(short_side),
            threshold=float(MIN_SHORT_SIDE), unit="px_short_side",
            status="pass" if res_ok else "warning",
        ))
        if not res_ok:
            reason_codes.append("low_resolution")

        if sampled > 0:
            presence = faces_found / sampled
            if presence >= FACE_PRESENCE_WARN:
                st = "pass"
            elif presence >= FACE_PRESENCE_FAIL:
                st = "warning"
                reason_codes.append("borderline_face_presence")
            else:
                st = "fail"
                reason_codes.append("quality_low")
            checks.append(QualityCheck(
                name="face_presence", value=round(presence, 4),
                threshold=FACE_PRESENCE_WARN, unit="ratio", status=st,
            ))
        else:
            checks.append(QualityCheck(
                name="face_presence", value=None,
                threshold=FACE_PRESENCE_WARN, unit="ratio", status="not_evaluable",
            ))
            reason_codes.append("no_face")

        if sampled > 0:
            mf_rate = multiple_faces_frames / sampled
            if mf_rate <= MULTIPLE_FACES_RATE_WARN:
                mf_status = "pass"
            elif mf_rate <= MULTIPLE_FACES_RATE_FAIL:
                mf_status = "warning"
                reason_codes.append("multiple_faces")
            else:
                mf_status = "fail"
                reason_codes.append("multiple_faces")
            checks.append(QualityCheck(
                name="multiple_faces", value=round(mf_rate, 4),
                threshold=MULTIPLE_FACES_RATE_WARN, unit="rate", status=mf_status,
            ))

        if sampled > 0:
            lt_rate = lost_track_frames / sampled
            checks.append(QualityCheck(
                name="lost_track", value=round(lt_rate, 4),
                threshold=LOST_TRACK_RATE_FAIL, unit="rate",
                status="pass" if lt_rate <= LOST_TRACK_RATE_FAIL else "warning",
            ))
            if lt_rate > LOST_TRACK_RATE_FAIL:
                reason_codes.append("lost_track")

        if blurs:
            median_blur = float(np.median(blurs))
            blur_ok = median_blur >= BLUR_THRESHOLD
            checks.append(QualityCheck(
                name="blur", value=round(median_blur, 2),
                threshold=BLUR_THRESHOLD, unit="laplacian_var",
                status="pass" if blur_ok else "warning",
            ))
            if not blur_ok:
                reason_codes.append("high_blur")
        else:
            checks.append(QualityCheck(
                name="blur", value=None, threshold=BLUR_THRESHOLD,
                unit="laplacian_var", status="not_evaluable",
            ))

        if poses:
            yaw_med = float(np.median([p[0] for p in poses]))
            pitch_med = float(np.median([p[1] for p in poses]))
            roll_med = float(np.median([p[2] for p in poses]))
            pose_ok = (abs(yaw_med) <= HEAD_POSE_YAW_MAX
                       and abs(pitch_med) <= HEAD_POSE_PITCH_MAX
                       and abs(roll_med) <= HEAD_POSE_ROLL_MAX)
            checks.append(QualityCheck(
                name="head_pose",
                value=round(max(abs(yaw_med), abs(pitch_med), abs(roll_med)), 2),
                threshold=HEAD_POSE_YAW_MAX, unit="degrees",
                status="pass" if pose_ok else "warning",
            ))
            if not pose_ok:
                reason_codes.append("head_pose_out_of_range")
        else:
            checks.append(QualityCheck(
                name="head_pose", value=None, threshold=HEAD_POSE_YAW_MAX,
                unit="degrees", status="not_evaluable",
            ))

        if lightings:
            brightness = float(np.median(lightings))
            light_ok = LIGHTING_BRIGHTNESS_MIN <= brightness <= LIGHTING_BRIGHTNESS_MAX
            checks.append(QualityCheck(
                name="lighting", value=round(brightness, 1),
                threshold=LIGHTING_BRIGHTNESS_MIN, unit="brightness_0_255",
                status="pass" if light_ok else "warning",
            ))
            if not light_ok:
                reason_codes.append("lighting_poor")
        else:
            checks.append(QualityCheck(
                name="lighting", value=None, threshold=LIGHTING_BRIGHTNESS_MIN,
                unit="brightness_0_255", status="not_evaluable",
            ))

        if occlusions:
            occ_med = float(np.median(occlusions))
            occ_ok = occ_med <= OCCLUSION_MAX
            checks.append(QualityCheck(
                name="occlusion", value=round(occ_med, 4),
                threshold=OCCLUSION_MAX, unit="ratio",
                status="pass" if occ_ok else "warning",
            ))
            if not occ_ok:
                reason_codes.append("occlusion_high")
        else:
            checks.append(QualityCheck(
                name="occlusion", value=None, threshold=OCCLUSION_MAX,
                unit="ratio", status="not_evaluable",
            ))

        if any(c.status == "fail" for c in checks):
            overall = "fail"
        elif any(c.status == "warning" for c in checks):
            overall = "pass_with_warnings"
        elif any(c.status == "not_evaluable" for c in checks):
            overall = "not_evaluable"
        else:
            overall = "pass"

        embedding = None
        if scored_embeddings:
            high_conf = [x for x in scored_embeddings if x[1] >= 0.60]
            pool = high_conf if high_conf else scored_embeddings
            pool.sort(key=lambda x: x[0], reverse=True)
            top_k = pool[: min(20, max(5, len(pool) // 3))]
            weights = np.array([max(1e-4, x[0]) for x in top_k], dtype=np.float32)
            vecs = np.stack([x[2] for x in top_k], axis=0)
            agg = np.sum(vecs * weights[:, None], axis=0)
            norm = float(np.linalg.norm(agg))
            if norm > 0:
                agg = agg / norm
            embedding = agg.tolist()

        preview_b64 = _encode_face_preview(best_frame, best_face) if best_frame is not None and best_face is not None else None

        return VideoAnalysis(
            video_path=str(path),
            total_frames=total_frames,
            sampled_frames=sampled,
            faces_detected=faces_found,
            multiple_faces_frames=multiple_faces_frames,
            lost_track_frames=lost_track_frames,
            no_face_frames=no_face_frames,
            quality_checks=checks,
            embedding=embedding,
            overall_quality=overall,
            reason_codes=reason_codes,
            best_preview_b64=preview_b64,
            frame_face_candidates=frame_face_candidates,
        )

    def match_video_to_reference(self, vid_res: VideoAnalysis, ref_embedding: list[float]) -> float:
        """1:1 сходство по top-5 лучшим кадрам (устойчиво к поворотам и посторонним в кадре)."""
        if vid_res.frame_face_candidates:
            per_frame_best = [
                max(self.cosine_similarity(vec, ref_embedding) for vec in frame_vecs)
                for frame_vecs in vid_res.frame_face_candidates
                if frame_vecs
            ]
            if per_frame_best:
                per_frame_best.sort(reverse=True)
                top = per_frame_best[: min(5, len(per_frame_best))]
                return float(sum(top) / len(top))
        if vid_res.embedding is None:
            return 0.0
        return self.cosine_similarity(vid_res.embedding, ref_embedding)

    @staticmethod
    def _pick_main_face(faces, prev_bbox):
        def rank(f) -> float:
            b = f.bbox
            area = max(1.0, float((b[2] - b[0]) * (b[3] - b[1])))
            det = float(getattr(f, "det_score", 0.5) or 0.5)
            iou_bonus = (1.0 + 2.0 * _iou(prev_bbox, tuple(b))) if prev_bbox is not None else 1.0
            return math.sqrt(area) * det * iou_bonus
        return max(faces, key=rank)

    @staticmethod
    def cosine_similarity(a: list[float], b: list[float]) -> float:
        va = np.asarray(a, dtype=np.float32)
        vb = np.asarray(b, dtype=np.float32)
        na = np.linalg.norm(va)
        nb = np.linalg.norm(vb)
        if na == 0 or nb == 0:
            return 0.0
        return float(np.dot(va, vb) / (na * nb))

    def verify_1to1(
        self,
        video_embedding: list[float],
        reference_embedding: list[float],
        threshold: float = 0.31,
    ) -> dict[str, Any]:
        score = self.cosine_similarity(video_embedding, reference_embedding)
        if score >= threshold:
            decision = "verification_pass"
        elif score >= threshold - 0.11:
            decision = "manual_review"
        else:
            decision = "fail"
        return {
            "match_score": round(score, 4),
            "threshold": threshold,
            "decision": decision,
            "algorithm_version": f"face_{self.model_name}_v1",
        }

    def analyze_image(self, image_path: str | Path) -> VideoAnalysis:
        path = Path(image_path)
        img = cv2.imread(str(path))
        if img is None:
            return VideoAnalysis(
                video_path=str(path),
                total_frames=0, sampled_frames=0, faces_detected=0,
                overall_quality="not_evaluable",
                reason_codes=["media_invalid"],
            )

        h, w = img.shape[:2]
        faces = self._app.get(img)
        if not faces:
            pad_y, pad_x = max(32, h // 4), max(32, w // 4)
            padded = cv2.copyMakeBorder(img, pad_y, pad_y, pad_x, pad_x, cv2.BORDER_REPLICATE)
            if min(h, w) < 320:
                padded = cv2.resize(padded, (0, 0), fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            faces = self._app.get(padded)

        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        short_side = min(w, h)
        res_ok = short_side >= MIN_SHORT_SIDE
        checks.append(QualityCheck(
            name="resolution", value=float(short_side),
            threshold=float(MIN_SHORT_SIDE), unit="px_short_side",
            status="pass" if res_ok else "warning",
        ))
        if not res_ok:
            reason_codes.append("low_resolution")

        if len(faces) == 0:
            checks.append(QualityCheck(
                name="face_presence", value=0.0, threshold=1.0,
                unit="ratio", status="fail",
            ))
            reason_codes.append("no_face")
            return VideoAnalysis(
                video_path=str(path),
                total_frames=1, sampled_frames=1, faces_detected=0,
                quality_checks=checks,
                overall_quality="fail",
                reason_codes=reason_codes,
            )

        if len(faces) > 1:
            reason_codes.append("multiple_faces")

        face = max(
            faces,
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]) * float(getattr(f, "det_score", 0.5) or 0.5),
        )
        checks.append(QualityCheck(
            name="face_presence", value=1.0, threshold=1.0,
            unit="ratio", status="pass",
        ))

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blur_val = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        blur_ok = blur_val >= BLUR_THRESHOLD
        checks.append(QualityCheck(
            name="blur", value=round(blur_val, 2),
            threshold=BLUR_THRESHOLD, unit="laplacian_var",
            status="pass" if blur_ok else "warning",
        ))
        if not blur_ok:
            reason_codes.append("high_blur")

        light = float(gray.mean())
        light_ok = LIGHTING_BRIGHTNESS_MIN <= light <= LIGHTING_BRIGHTNESS_MAX
        checks.append(QualityCheck(
            name="lighting", value=round(light, 1),
            threshold=LIGHTING_BRIGHTNESS_MIN, unit="brightness_0_255",
            status="pass" if light_ok else "warning",
        ))
        if not light_ok:
            reason_codes.append("lighting_poor")

        y, p_, r = _head_pose_from_landmarks(face)
        if y is not None:
            pose_ok = (abs(y) <= HEAD_POSE_YAW_MAX
                       and abs(p_) <= HEAD_POSE_PITCH_MAX
                       and abs(r) <= HEAD_POSE_ROLL_MAX)
            checks.append(QualityCheck(
                name="head_pose",
                value=round(max(abs(y), abs(p_), abs(r)), 2),
                threshold=HEAD_POSE_YAW_MAX, unit="degrees",
                status="pass" if pose_ok else "warning",
            ))
            if not pose_ok:
                reason_codes.append("head_pose_out_of_range")

        if any(c.status == "fail" for c in checks):
            overall = "fail"
        elif any(c.status == "warning" for c in checks):
            overall = "pass_with_warnings"
        else:
            overall = "pass"

        emb = _norm_vec(face)
        return VideoAnalysis(
            video_path=str(path),
            total_frames=1, sampled_frames=1, faces_detected=1,
            quality_checks=checks,
            embedding=emb.tolist() if emb is not None else None,
            overall_quality=overall,
            reason_codes=reason_codes,
        )

    def extract_frame_with_bbox(self, video_path: str | Path, frame_idx: int = 0) -> tuple[np.ndarray | None, dict | None]:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None, None
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ret, frame = cap.read()
        cap.release()
        if not ret:
            return None, None
        faces = self._app.get(frame)
        if not faces:
            return frame, None
        face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
        bbox = [int(x) for x in face.bbox]
        kps = face.kps.tolist() if face.kps is not None else None
        return frame, {"bbox": bbox, "kps": kps}


_SHARED_MATCHER: FaceMatcher | None = None


def get_shared_matcher() -> FaceMatcher:
    global _SHARED_MATCHER
    if _SHARED_MATCHER is None:
        _SHARED_MATCHER = FaceMatcher()
    return _SHARED_MATCHER
