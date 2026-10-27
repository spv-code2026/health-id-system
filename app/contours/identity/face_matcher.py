"""Face matcher + tracking + extended quality (UKZ-17, P2/P3).

Детекция, tracking главного лица, quality checks (resolution, face_presence,
multiple_faces, lost_track, blur, head_pose, lighting, occlusion),
1:1 matching. Только техническая проверка.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np


MIN_SHORT_SIDE = 480
FACE_PRESENCE_FAIL = 0.50
FACE_PRESENCE_WARN = 0.70
MULTIPLE_FACES_RATE_WARN = 0.50   # 50% кадров с 2+ лицами — warning
MULTIPLE_FACES_RATE_FAIL = 0.70   # 70% — fail
LOST_TRACK_RATE_FAIL = 0.30
BLUR_THRESHOLD = 60.0
HEAD_POSE_YAW_MAX = 25.0
HEAD_POSE_PITCH_MAX = 20.0
HEAD_POSE_ROLL_MAX = 15.0
LIGHTING_BRIGHTNESS_MIN = 40.0
LIGHTING_BRIGHTNESS_MAX = 220.0
OCCLUSION_MAX = 0.10
SAMPLE_EVERY_N = 10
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


def _head_pose_from_landmarks(face) -> tuple[float | None, float | None, float | None]:
    """Приблизительная оценка yaw/pitch/roll по 5 точкам kps.

    InsightFace buffalo_l даёт kps: left_eye, right_eye, nose, left_mouth, right_mouth.
    Точная 3D-оценка не делается — это quality proxy.
    """
    try:
        kps = getattr(face, "kps", None)
        if kps is None or len(kps) < 5:
            return None, None, None

        left_eye = kps[0]
        right_eye = kps[1]
        nose = kps[2]

        eye_center_x = (left_eye[0] + right_eye[0]) / 2
        eye_center_y = (left_eye[1] + right_eye[1]) / 2
        eye_dist = abs(right_eye[0] - left_eye[0]) + 1e-6

        yaw = (nose[0] - eye_center_x) / eye_dist * 45.0
        pitch = (nose[1] - eye_center_y) / eye_dist * 30.0
        roll = math.degrees(math.atan2(
            right_eye[1] - left_eye[1],
            right_eye[0] - left_eye[0],
        ))
        return float(yaw), float(pitch), float(roll)
    except Exception:
        return None, None, None


def _lighting_score(frame: np.ndarray) -> float | None:
    """Mean brightness кадра (0..255). Proxy для освещения."""
    try:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return float(gray.mean())
    except Exception:
        return None


def _occlusion_ratio(face) -> float | None:
    """Приблизительная оценка окклюзии по aspect ratio bbox.

    Норма лица ~0.75 (w/h). Отклонение — признак окклюзии
    (очки, маска, рука, головной убор).
    """
    try:
        bbox = face.bbox
        w = float(bbox[2] - bbox[0])
        h = float(bbox[3] - bbox[1])
        if w <= 0 or h <= 0:
            return None
        aspect = w / h
        if 0.65 <= aspect <= 0.90:
            return 0.0
        return min(0.30, abs(aspect - 0.775))
    except Exception:
        return None


class FaceMatcher:
    def __init__(
        self,
        model_root: str | Path = "/home/pavel/Стажировка/datasets/health_id/models",
        model_name: str = "buffalo_l",
        providers: list[str] | None = None,
        det_size: tuple[int, int] = (640, 640),
    ) -> None:
        from insightface.app import FaceAnalysis

        if providers is None:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]

        self.model_name = model_name
        self._app = FaceAnalysis(
            name=model_name, root=str(model_root), providers=providers
        )
        self._app.prepare(ctx_id=0, det_size=det_size)

    def analyze_video(self, video_path: str | Path) -> VideoAnalysis:
        path = Path(video_path)
        cap = cv2.VideoCapture(str(path))

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        sampled = 0
        faces_found = 0
        multiple_faces_frames = 0
        lost_track_frames = 0
        no_face_frames = 0

        embeddings: list[np.ndarray] = []
        blurs: list[float] = []
        poses: list[tuple[float, float, float]] = []
        lightings: list[float] = []
        occlusions: list[float] = []

        main_bbox: tuple | None = None

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % SAMPLE_EVERY_N == 0:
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

                if chosen is not None:
                    if chosen.embedding is not None:
                        embeddings.append(chosen.embedding)
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    blurs.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

                    y, p_, r = _head_pose_from_landmarks(chosen)
                    if y is not None:
                        poses.append((y, p_, r))

                    light = _lighting_score(frame)
                    if light is not None:
                        lightings.append(light)

                    occ = _occlusion_ratio(chosen)
                    if occ is not None:
                        occlusions.append(occ)

            frame_idx += 1

        cap.release()

        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        # resolution
        short_side = min(width, height)
        res_ok = short_side >= MIN_SHORT_SIDE
        checks.append(QualityCheck(
            name="resolution",
            value=float(short_side),
            threshold=float(MIN_SHORT_SIDE),
            unit="px_short_side",
            status="pass" if res_ok else "warning",
        ))
        if not res_ok:
            reason_codes.append("low_resolution")

        # face_presence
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

        # multiple_faces rate — двухуровневый порог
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
                threshold=MULTIPLE_FACES_RATE_WARN, unit="rate",
                status=mf_status,
            ))

        # lost_track rate
        if sampled > 0:
            lt_rate = lost_track_frames / sampled
            checks.append(QualityCheck(
                name="lost_track", value=round(lt_rate, 4),
                threshold=LOST_TRACK_RATE_FAIL, unit="rate",
                status="pass" if lt_rate <= LOST_TRACK_RATE_FAIL else "warning",
            ))
            if lt_rate > LOST_TRACK_RATE_FAIL:
                reason_codes.append("lost_track")

        # blur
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

        # head_pose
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

        # lighting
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

        # occlusion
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

        # overall
        if any(c.status == "fail" for c in checks):
            overall = "fail"
        elif any(c.status == "warning" for c in checks):
            overall = "pass_with_warnings"
        elif any(c.status == "not_evaluable" for c in checks):
            overall = "not_evaluable"
        else:
            overall = "pass"

        embedding = None
        if embeddings:
            arr = np.stack(embeddings, axis=0)
            median = np.median(arr, axis=0)
            norm = np.linalg.norm(median)
            if norm > 0:
                median = median / norm
            embedding = median.tolist()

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
        )

    @staticmethod
    def _pick_main_face(faces, prev_bbox):
        if prev_bbox is None:
            return max(faces, key=lambda f: (f.bbox[2]-f.bbox[0])*(f.bbox[3]-f.bbox[1]))
        return max(faces, key=lambda f: _iou(prev_bbox, tuple(f.bbox)))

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
        """Анализ одного изображения (reference photo).

        Находит лицо, извлекает embedding. Не применяет video-specific
        проверки (face_presence, multiple_faces rate, lost_track).
        """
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

        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        # resolution
        short_side = min(w, h)
        res_ok = short_side >= MIN_SHORT_SIDE
        checks.append(QualityCheck(
            name="resolution", value=float(short_side),
            threshold=float(MIN_SHORT_SIDE), unit="px_short_side",
            status="pass" if res_ok else "warning",
        ))
        if not res_ok:
            reason_codes.append("low_resolution")

        # face detection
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
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
        )

        checks.append(QualityCheck(
            name="face_presence", value=1.0, threshold=1.0,
            unit="ratio", status="pass",
        ))

        # blur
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

        # lighting
        light = float(gray.mean())
        light_ok = LIGHTING_BRIGHTNESS_MIN <= light <= LIGHTING_BRIGHTNESS_MAX
        checks.append(QualityCheck(
            name="lighting", value=round(light, 1),
            threshold=LIGHTING_BRIGHTNESS_MIN, unit="brightness_0_255",
            status="pass" if light_ok else "warning",
        ))
        if not light_ok:
            reason_codes.append("lighting_poor")

        # head pose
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

        # overall
        if any(c.status == "fail" for c in checks):
            overall = "fail"
        elif any(c.status == "warning" for c in checks):
            overall = "pass_with_warnings"
        else:
            overall = "pass"

        return VideoAnalysis(
            video_path=str(path),
            total_frames=1, sampled_frames=1, faces_detected=1,
            quality_checks=checks,
            embedding=face.embedding.tolist() if face.embedding is not None else None,
            overall_quality=overall,
            reason_codes=reason_codes,
        )

    def extract_frame_with_bbox(self, video_path: str | Path, frame_idx: int = 0) -> tuple[np.ndarray | None, dict | None]:
        """Извлекает кадр из видео с bbox+landmarks для preview.

        Возвращает (frame, info) или (None, None).
        """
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

        face = max(
            faces,
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
        )
        bbox = [int(x) for x in face.bbox]
        kps = face.kps.tolist() if face.kps is not None else None
        return frame, {"bbox": bbox, "kps": kps}
