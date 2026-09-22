"""Quality engine для research-контура (Модуль B).

Каждая проверка возвращает dict с полями:
  name, value, threshold, unit, status, calibration_ref, detail (optional)

Возможные status: pass | warning | fail | not_evaluable
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.api.schemas.event import HealthEvent
from app.common.config_loader import load_yaml


DEFAULT_PROFILE_PATH = Path("configs/quality_profiles/v1.yaml")


@dataclass
class QualityCheck:
    name: str
    value: float | None
    threshold: float | None
    unit: str
    status: str
    calibration_ref: str
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = {
            "name": self.name,
            "value": self.value,
            "threshold": self.threshold,
            "unit": self.unit,
            "status": self.status,
            "calibration_ref": self.calibration_ref,
        }
        if self.detail:
            d["detail"] = self.detail
        return d


@dataclass
class QualityReport:
    overall: str
    checks: list[QualityCheck] = field(default_factory=list)
    actionable_flags: list[str] = field(default_factory=list)
    exclusion_flags: list[str] = field(default_factory=list)
    profile_version: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall,
            "checks": [c.to_dict() for c in self.checks],
            "actionable_flags": self.actionable_flags,
            "exclusion_flags": self.exclusion_flags,
            "profile_version": self.profile_version,
        }


class QualityEngine:
    def __init__(self, profile_path: Path = DEFAULT_PROFILE_PATH) -> None:
        self.profile = load_yaml(profile_path)
        self.profile_version = self.profile.get("profile_version", "unknown")
        self.calibration_ref = self.profile.get("calibration_ref", "unknown")

    def evaluate(self, event: HealthEvent) -> QualityReport:
        checks: list[QualityCheck] = []

        checks.append(self._check_units(event))
        checks.append(self._check_timestamp_order(event))
        checks.append(self._check_confidence(event))
        checks.append(self._check_artifact_ratio(event))
        checks.append(self._check_value_ranges(event))
        checks.append(self._check_completeness(event))

        actionable_flags: list[str] = []
        exclusion_flags: list[str] = []

        for c in checks:
            if c.status == "fail":
                exclusion_flags.append(f"{c.name}_fail")
            elif c.status == "warning":
                actionable_flags.append(f"{c.name}_warning")

        overall = self._overall(checks)

        return QualityReport(
            overall=overall,
            checks=checks,
            actionable_flags=actionable_flags,
            exclusion_flags=exclusion_flags,
            profile_version=self.profile_version,
        )

    # --- отдельные проверки ---

    def _check_units(self, event: HealthEvent) -> QualityCheck:
        # Валидатор схемы уже проверил units, здесь просто фиксируем pass.
        return QualityCheck(
            name="units",
            value=1.0,
            threshold=None,
            unit="bool",
            status="pass",
            calibration_ref=self.calibration_ref,
            detail="all units valid per schema",
        )

    def _check_timestamp_order(self, event: HealthEvent) -> QualityCheck:
        bad = [
            m.name for m in event.measurements
            if m.measured_at > event.event_timestamp
        ]
        if bad:
            return QualityCheck(
                name="timestamp_order",
                value=float(len(bad)),
                threshold=0.0,
                unit="count",
                status="fail",
                calibration_ref=self.calibration_ref,
                detail=f"measured_at > event_timestamp for: {bad}",
            )
        return QualityCheck(
            name="timestamp_order",
            value=0.0,
            threshold=0.0,
            unit="count",
            status="pass",
            calibration_ref=self.calibration_ref,
        )

    def _check_confidence(self, event: HealthEvent) -> QualityCheck:
        cfg = self.profile["checks"]["confidence"]
        thr = cfg["threshold"]
        low = [m.name for m in event.measurements if m.quality.confidence < thr]
        value = min((m.quality.confidence for m in event.measurements), default=None)
        status = "pass" if not low else "warning"
        return QualityCheck(
            name="confidence",
            value=value,
            threshold=thr,
            unit=cfg["unit"],
            status=status,
            calibration_ref=self.calibration_ref,
            detail=f"low confidence: {low}" if low else None,
        )

    def _check_artifact_ratio(self, event: HealthEvent) -> QualityCheck:
        cfg = self.profile["checks"]["artifact_ratio"]
        thr = cfg["threshold"]
        high = [
            m.name for m in event.measurements
            if m.quality.artifact_ratio > thr
        ]
        value = max(
            (m.quality.artifact_ratio for m in event.measurements), default=None
        )
        status = "pass" if not high else "warning"
        return QualityCheck(
            name="artifact_ratio",
            value=value,
            threshold=thr,
            unit=cfg["unit"],
            status=status,
            calibration_ref=self.calibration_ref,
            detail=f"high artifact: {high}" if high else None,
        )

    def _check_value_ranges(self, event: HealthEvent) -> QualityCheck:
        ranges = self.profile["value_ranges"]
        out: list[str] = []
        for m in event.measurements:
            cfg = ranges.get(m.name)
            if not cfg:
                continue
            if not (cfg["valid_min"] <= m.value <= cfg["valid_max"]):
                out.append(
                    f"{m.name}={m.value} outside [{cfg['valid_min']}, {cfg['valid_max']}]"
                )
        status = "pass" if not out else "fail"
        return QualityCheck(
            name="value_range",
            value=float(len(out)),
            threshold=0.0,
            unit="count",
            status=status,
            calibration_ref=self.calibration_ref,
            detail="; ".join(out) if out else None,
        )

    def _check_completeness(self, event: HealthEvent) -> QualityCheck:
        cfg = self.profile["checks"]["completeness"]
        thr = cfg["threshold"]
        expected = set(self.profile["expected_features"])
        got = {m.name for m in event.measurements}
        ratio = len(expected & got) / len(expected) if expected else 1.0
        status = "pass" if ratio >= thr else "warning"
        return QualityCheck(
            name="completeness",
            value=round(ratio, 4),
            threshold=thr,
            unit=cfg["unit"],
            status=status,
            calibration_ref=self.calibration_ref,
            detail=f"missing: {sorted(expected - got)}" if expected - got else None,
        )

    def _overall(self, checks: list[QualityCheck]) -> str:
        if any(c.status == "fail" for c in checks):
            return "fail"
        if any(c.status == "warning" for c in checks):
            return "pass_with_warnings"
        return "pass"
