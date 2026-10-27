"""Schemas для UI."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SessionListItem(BaseModel):
    verification_session_id: str
    status: str
    reason_codes: list[str] = Field(default_factory=list)
    match_score: float | None = None
    algorithm_version: str = "ukz17_v0.1.0"
    created_at: str
    completed_at: str | None = None


class SessionListResponse(BaseModel):
    total: int
    items: list[SessionListItem]
    page: int = 1
    page_size: int = 50


class DashboardStats(BaseModel):
    total_sessions: int
    by_status: dict[str, int]
    pass_rate: float
    manual_review_rate: float
    not_evaluable_rate: float
    avg_latency_s: float | None = None
    p50_latency_s: float | None = None
    p95_latency_s: float | None = None
    top_reason_codes: list[dict[str, Any]] = Field(default_factory=list)
    last_24h_sessions: int = 0


class AuditEventOut(BaseModel):
    actor: str
    action: str
    resource: str
    result: str
    timestamp: str
    trace_id: str


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    actor_id: str
    expires_in: int = 3600


class ConfigSnapshot(BaseModel):
    algorithm_version: str
    quality_profile: str
    match_threshold: float
    face_presence_warn: float
    face_presence_fail: float
    multiple_faces_warn: float
    multiple_faces_fail: float
    head_pose_yaw_max: float
    head_pose_pitch_max: float
    head_pose_roll_max: float
    blur_threshold: float
    lighting_min: float
    lighting_max: float
    occlusion_max: float
