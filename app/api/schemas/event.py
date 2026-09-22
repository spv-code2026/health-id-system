from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Unit(str, Enum):
    BPM = "bpm"
    MMHG = "mmHg"
    CELSIUS = "celsius"
    PERCENT = "percent"
    SCORE = "score"


ALLOWED_UNITS: dict[str, set[str]] = {
    "heart_rate": {"bpm"},
    "blood_pressure_systolic": {"mmHg"},
    "blood_pressure_diastolic": {"mmHg"},
    "temperature": {"celsius"},
    "spo2": {"percent"},
    "adequacy_score": {"score"},
    "speech_coherence": {"score"},
    "pupil_reaction": {"score"},
}


class Quality(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confidence: float = Field(ge=0.0, le=1.0)
    artifact_ratio: float = Field(ge=0.0, le=1.0)


class Measurement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=64)
    value: float
    unit: Unit
    device_ref: str | None = Field(default=None, max_length=128)
    protocol_version: str = Field(min_length=1, max_length=64)
    measured_at: datetime
    quality: Quality

    @field_validator("unit")
    @classmethod
    def _unit_matches_name(cls, v: Unit, info: Any) -> Unit:
        name = info.data.get("name")
        if name and name in ALLOWED_UNITS:
            allowed = ALLOWED_UNITS[name]
            if v.value not in allowed:
                raise ValueError(
                    f"unit '{v.value}' not allowed for '{name}'; "
                    f"allowed: {sorted(allowed)}"
                )
        return v


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    system: str = Field(min_length=1, max_length=64)
    transmission_id: UUID
    schema_version: str = Field(min_length=1, max_length=32)


class HealthEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    event_type: str = Field(min_length=1, max_length=64)
    subject_ref: str = Field(min_length=1, max_length=128)
    event_timestamp: datetime
    source: Source
    measurements: list[Measurement] = Field(min_length=1)


class IntakeAccepted(BaseModel):
    event_id: UUID
    status: str = "accepted"
    duplicate: bool = False
