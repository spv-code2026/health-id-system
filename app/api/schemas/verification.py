"""Схемы для 1:1 verification session (УКЗ-17)."""
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    MANUAL_REVIEW = "manual_review"
    NOT_VERIFIED = "not_verified"
    NOT_EVALUABLE = "not_evaluable"


class ReasonCode(str, Enum):
    QUALITY_LOW = "quality_low"
    NO_FACE = "no_face"
    MULTIPLE_FACES = "multiple_faces"
    LOST_TRACK = "lost_track"
    MATCH_BELOW_THRESHOLD = "match_below_threshold"
    MATCH_BORDERLINE = "match_borderline"
    LIVENESS_FAILED = "liveness_failed"
    REFERENCE_UNAVAILABLE = "reference_unavailable"
    MODEL_ERROR = "model_error"
    MEDIA_INVALID = "media_invalid"
    PAD_NOT_EVALUABLE = "pad_not_evaluable"


class ClientContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_class: str | None = None
    client_version: str | None = None
    camera_id: str | None = None


class SessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = Field(default="1.0", max_length=16)
    reference_image_ref: str = Field(min_length=1, max_length=256)
    consent_or_legal_basis_ref: str = Field(min_length=1, max_length=256)
    client_context: ClientContext | None = None
    correlation_ref: str | None = Field(default=None, max_length=128)


class SessionCreated(BaseModel):
    verification_session_id: UUID
    status: str = "created"
    duplicate: bool = False


class QualityCheckOut(BaseModel):
    name: str
    value: float | None = None
    threshold: float | None = None
    unit: str
    status: str
    calibration_ref: str = "identity_v0"


class MatchResult(BaseModel):
    score: float | None = None
    threshold_profile: str = "identity_v1_0_31"
    status: str = "not_evaluable"


class LivenessResult(BaseModel):
    score: float | None = None
    status: str = "not_evaluable"
    method: str = "passive_pad_v0"


class SessionResult(BaseModel):
    verification_session_id: UUID
    status: VerificationStatus
    decision_reason_codes: list[str] = Field(default_factory=list)
    match: MatchResult | None = None
    liveness: LivenessResult | None = None
    quality_checks: list[QualityCheckOut] = Field(default_factory=list)
    algorithm_version: str = "ukz17_v0.1.0"
    model_versions: dict[str, str] = Field(default_factory=dict)
    config_snapshot_hash: str = "sha256:pending"
    review_required: bool = False
    review_id: str | None = None
    evidence_policy: str = "temporary_review_buffer_max_24h"
    created_at: datetime | None = None
    completed_at: datetime | None = None
    trace_id: str | None = None
    audit_ref: str | None = None


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(confirmed_same|confirmed_different|retry_required|unable_to_decide)$")
    comment: str | None = Field(default=None, max_length=1024)
