"""Face matcher + tracking для UKZ-17 (P3).

Детекция, tracking главного лица, quality checks, 1:1 matching.
Только техническая проверка. Не принимает решение о допуске.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np


MIN_SHORT_SIDE = 480
FACE_PRESENCE_FAIL = 0.50
FACE_PRESENCE_WARN = 0.70
MULTIPLE_FACES_RATE_FAIL = 0.20   # >20% кадров с 2+ лицами -> not_evaluable
LOST_TRACK_RATE_FAIL = 0.30        # >30% кадров без главного лица -> lost_track
BLUR_THRESHOLD = 60.0
SAMPLE_EVERY_N = 10
IOU_TRACK_THRESHOLD = 0.30         # если bbox пересекается с главным <30% — считаем новым


@dataclass
class QualityCheck:
    name: str
    value: float | None
    threshold: float | None
    unit: str
    status: str
    calibration_ref: str = "identity_v0"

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

    # --- public API ---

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

        # tracking главного лица
        main_bbox: tuple | None = None

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % SAMPLE_EVERY_N == 0:
                sampled += 1
                faces = self._app.get(frame)

                if len(faces) == 0:
                    no_face_frames += 1
                    lost_track_frames += 1
                elif len(faces) > 1:
                    multiple_faces_frames += 1
                    # выбираем лицо, ближайшее к главному (или самое большое)
                    faces_found += 1
                    chosen = self._pick_main_face(faces, main_bbox)
                    main_bbox = tuple(chosen.bbox)
                    if chosen.embedding is not None:
                        embeddings.append(chosen.embedding)
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    blurs.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
                else:
                    face = faces[0]
                    bbox = tuple(face.bbox)
                    # продолжение трека?
                    if main_bbox is not None and _iou(main_bbox, bbox) < IOU_TRACK_THRESHOLD:
                        # скачок — считаем потерю трека
                        lost_track_frames += 1
                    main_bbox = bbox
                    faces_found += 1
                    if face.embedding is not None:
                        embeddings.append(face.embedding)
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    blurs.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

            frame_idx += 1

        cap.release()

        # --- checks ---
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

        # face presence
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
                name="face_presence",
                value=round(presence, 4),
                threshold=FACE_PRESENCE_WARN,
                unit="ratio",
                status=st,
            ))
        else:
            checks.append(QualityCheck(
                name="face_presence", value=None, threshold=FACE_PRESENCE_WARN,
                unit="ratio", status="not_evaluable",
            ))
            reason_codes.append("no_face")

        # multiple faces rate
        if sampled > 0:
            mf_rate = multiple_faces_frames / sampled
            mf_ok = mf_rate <= MULTIPLE_FACES_RATE_FAIL
            checks.append(QualityCheck(
                name="multiple_faces",
                value=round(mf_rate, 4),
                threshold=MULTIPLE_FACES_RATE_FAIL,
                unit="rate",
                status="pass" if mf_ok else "fail",
            ))
            if not mf_ok:
                reason_codes.append("multiple_faces")

        # lost track rate
        if sampled > 0:
            lt_rate = lost_track_frames / sampled
            lt_ok = lt_rate <= LOST_TRACK_RATE_FAIL
            checks.append(QualityCheck(
                name="lost_track",
                value=round(lt_rate, 4),
                threshold=LOST_TRACK_RATE_FAIL,
                unit="rate",
                status="pass" if lt_ok else "warning",
            ))
            if not lt_ok:
                reason_codes.append("lost_track")

        # blur
        if blurs:
            median_blur = float(np.median(blurs))
            blur_ok = median_blur >= BLUR_THRESHOLD
            checks.append(QualityCheck(
                name="blur",
                value=round(median_blur, 2),
                threshold=BLUR_THRESHOLD,
                unit="laplacian_var",
                status="pass" if blur_ok else "warning",
            ))
            if not blur_ok:
                reason_codes.append("high_blur")
        else:
            checks.append(QualityCheck(
                name="blur", value=None, threshold=BLUR_THRESHOLD,
                unit="laplacian_var", status="not_evaluable",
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

        # aggregated embedding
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
        """Выбирает главное лицо: ближайшее к предыдущему (или самое крупное)."""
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
