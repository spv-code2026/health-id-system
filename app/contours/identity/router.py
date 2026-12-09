"""Decision Router для УКЗ-17.

Принимает quality (Этап 1) + match (Этап 2) + PAD/liveness (Этап 3) + reference.
Возвращает один из 4 статусов: verified | manual_review | not_verified | not_evaluable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


MATCH_THRESHOLD = 0.45
MATCH_BORDERLINE_LOW = 0.35
MATCH_BORDERLINE_HIGH = 0.45

QUALITY_CRITICAL_CHECKS = {"face_presence", "resolution", "multiple_faces", "landmark_geometry"}
FACE_PRESENCE_CRITICAL = 0.50
FACE_PRESENCE_WARN = 0.70


@dataclass
class RouterInput:
    quality_checks: list[dict[str, Any]] = field(default_factory=list)
    match_score: float | None = None
    match_status: str = "not_evaluable"
    pad_status: str = "not_evaluable"
    pad_score: float | None = None
    reference_available: bool = True
    media_valid: bool = True
    no_face: bool = False
    multiple_faces: bool = False
    lost_track: bool = False
    require_pad: bool = True


@dataclass
class RouterOutput:
    status: str
    reason_codes: list[str] = field(default_factory=list)
    review_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason_codes": self.reason_codes,
            "review_required": self.review_required,
        }


class DecisionRouter:
    def route(self, inp: RouterInput) -> RouterOutput:
        reasons: list[str] = []

        # 1. not_evaluable — невозможность оценки (файл / эталон / лицо)
        if not inp.media_valid:
            return RouterOutput("not_evaluable", ["media_invalid"], False)
        if not inp.reference_available:
            return RouterOutput("not_evaluable", ["reference_unavailable"], False)
        if inp.no_face:
            return RouterOutput("not_evaluable", ["no_face"], False)
        if inp.multiple_faces:
            return RouterOutput("not_evaluable", ["multiple_faces"], False)
        if inp.lost_track:
            return RouterOutput("not_evaluable", ["lost_track"], False)

        # 2. Этап 1: критические проверки присутствия и геометрии (глаза/нос/рот/IPD)
        qmap = {c["name"]: c for c in inp.quality_checks}
        face_presence = qmap.get("face_presence", {})
        fp_value = face_presence.get("value")
        if fp_value is not None and fp_value < FACE_PRESENCE_CRITICAL:
            return RouterOutput("not_evaluable", ["quality_low"], False)

        if qmap.get("landmark_geometry", {}).get("status") == "fail":
            return RouterOutput("not_evaluable", ["landmark_geometry_failed"], False)
        if qmap.get("interpupillary_distance", {}).get("status") == "fail":
            return RouterOutput("not_evaluable", ["ipd_too_small"], False)

        # 3. Этап 3: Антиспуфинг (Fail-Closed — подмена фото/экраном блокируется сразу)
        if inp.pad_status == "fail":
            return RouterOutput("not_verified", ["liveness_failed"], False)

        # 4. Этап 2: 1:1 сходство лица
        if inp.match_score is None:
            return RouterOutput("not_evaluable", ["model_error"], False)

        if inp.match_score < MATCH_BORDERLINE_LOW:
            return RouterOutput("not_verified", ["match_below_threshold"], False)

        if inp.pad_status == "not_evaluable" and inp.require_pad:
            reasons.append("pad_not_evaluable")
            return RouterOutput("manual_review", reasons, True)

        if inp.match_score >= MATCH_BORDERLINE_HIGH:
            warnings = [c["name"] for c in inp.quality_checks if c.get("status") == "warning"]
            if warnings and inp.match_score < 0.49:
                reasons.append("quality_low")
                return RouterOutput("manual_review", reasons, True)
            return RouterOutput("verified", [], False)

        return RouterOutput("manual_review", ["match_borderline"], True)
