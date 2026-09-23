"""Адаптер передачи в УКЗ-14.

Whitelist полей по ТЗ УКЗ-17 раздел 2.3.
НЕ передаются: видео, кадры, reference image, face embedding,
biometric template, медицинские показатели, медицинское решение.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

UKZ14_WHITELIST: set[str] = {
    "verification_session_id",
    "correlation_ref",
    "status",
    "decision_reason_codes",
    "algorithm_version",
    "config_snapshot_hash",
    "created_at",
    "completed_at",
    "audit_ref",
}

FORBIDDEN_KEYS: set[str] = {
    "video", "video_bytes", "raw_video", "frames",
    "reference_image", "reference_image_bytes", "reference_image_ref",
    "embedding", "face_embedding", "biometric_template",
    "consent_or_legal_basis_ref",
    "blood_pressure", "heart_rate", "temperature", "spo2",
    "medical_admission", "admitted", "diagnosis",
    "password", "token", "secret",
}


@dataclass
class Ukz14Payload:
    verification_session_id: str
    correlation_ref: str | None
    status: str
    decision_reason_codes: list[str] = field(default_factory=list)
    algorithm_version: str = "ukz17_v0.1.0"
    config_snapshot_hash: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str | None = None
    audit_ref: str = field(default_factory=lambda: str(uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "verification_session_id": self.verification_session_id,
            "correlation_ref": self.correlation_ref,
            "status": self.status,
            "decision_reason_codes": self.decision_reason_codes,
            "algorithm_version": self.algorithm_version,
            "config_snapshot_hash": self.config_snapshot_hash,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "audit_ref": self.audit_ref,
        }


class Ukz14Adapter:
    def build_payload(self, session_result: dict[str, Any]) -> dict[str, Any]:
        self._reject_forbidden(session_result)

        payload = Ukz14Payload(
            verification_session_id=session_result["verification_session_id"],
            correlation_ref=session_result.get("correlation_ref"),
            status=session_result["status"],
            decision_reason_codes=list(session_result.get("decision_reason_codes", [])),
            algorithm_version=session_result.get("algorithm_version", "ukz17_v0.1.0"),
            config_snapshot_hash=session_result.get("config_snapshot_hash", ""),
            created_at=session_result.get("created_at")
                or datetime.now(timezone.utc).isoformat(),
            completed_at=session_result.get("completed_at"),
        )

        out = payload.to_dict()
        for k in out.keys():
            if k not in UKZ14_WHITELIST:
                raise ValueError(f"field '{k}' is not in UKZ-14 whitelist")
        return out

    def _reject_forbidden(self, obj: Any, path: str = "") -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in FORBIDDEN_KEYS:
                    raise ValueError(
                        f"forbidden field '{path}{k}' cannot be sent to UKZ-14"
                    )
                self._reject_forbidden(v, path + k + ".")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                self._reject_forbidden(v, f"{path}[{i}].")


adapter = Ukz14Adapter()
