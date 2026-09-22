"""Face matcher 1:1 (Модуль A, P3).

Только техническая проверка. Не принимает решение о допуске.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np


MIN_SHORT_SIDE = 480        # короткая сторона видео (учитывает портрет)
FACE_PRESENCE_FAIL = 0.50   # ниже — fail (калибровка по реальным данным)
FACE_PRESENCE_WARN = 0.70   # ниже — warning (ТЗ п.5.4, стартовые 80% снижены)
BLUR_THRESHOLD = 60.0       # variance of Laplacian
SAMPLE_EVERY_N = 10


@dataclass
class QualityCheck:
    name: str
    value: float | None
    threshold: float | None
    unit: str
    status: str  # pass | warning | fail | not_evaluable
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
            "quality_checks": [c.to_dict() for c in self.quality_checks],
            "overall_quality": self.overall_quality,
            "reason_codes": self.reason_codes,
            "has_embedding": self.embedding is not None,
        }


class FaceMatcher:
    """1:1 face verification adapter. Использует InsightFace buffalo_l на GPU."""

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
        embeddings: list[np.ndarray] = []
        blurs: list[float] = []

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % SAMPLE_EVERY_N == 0:
                sampled += 1
                faces = self._app.get(frame)
                if len(faces) > 0:
                    faces_found += 1
                    face = max(
                        faces,
                        key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
                    )
                    if face.embedding is not None:
                        embeddings.append(face.embedding)
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    blurs.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
            frame_idx += 1

        cap.release()

        # --- quality checks ---
        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        # resolution: короткая сторона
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

        # face presence: двухуровневый порог
        if sampled > 0:
            presence = faces_found / sampled
            if presence >= FACE_PRESENCE_WARN:
                status = "pass"
            elif presence >= FACE_PRESENCE_FAIL:
                status = "warning"
                reason_codes.append("borderline_face_presence")
            else:
                status = "fail"
                reason_codes.append("insufficient_face_presence")
            checks.append(QualityCheck(
                name="face_presence",
                value=round(presence, 4),
                threshold=FACE_PRESENCE_WARN,
                unit="ratio",
                status=status,
            ))
        else:
            checks.append(QualityCheck(
                name="face_presence",
                value=None, threshold=FACE_PRESENCE_WARN,
                unit="ratio", status="not_evaluable",
            ))
            reason_codes.append("no_frames_sampled")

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

        # агрегированный embedding (median)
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
            quality_checks=checks,
            embedding=embedding,
            overall_quality=overall,
            reason_codes=reason_codes,
        )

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
        threshold: float = 0.62,
    ) -> dict[str, Any]:
        """1:1 сравнение. threshold — стартовая гипотеза (ТЗ п.5.6)."""
        score = self.cosine_similarity(video_embedding, reference_embedding)
        if score >= threshold:
            decision = "verification_pass"
        elif score >= threshold - 0.08:
            decision = "manual_review"
        else:
            decision = "fail"
        return {
            "match_score": round(score, 4),
            "threshold": threshold,
            "decision": decision,
            "algorithm_version": f"face_{self.model_name}_v1",
        }
