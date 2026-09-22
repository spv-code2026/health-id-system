from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from app.api.schemas.event import HealthEvent
from app.common.config_loader import load_yaml
from app.contours.research.baseline import Baseline, calculate_baseline
from app.contours.research.normalization import normalized_score


DEFAULT_PROFILE_PATH = Path("configs/algorithms/descriptive_v0.yaml")


@dataclass
class ResearchFlag:
    code: str
    active: bool
    feature: str | None = None
    value: float | None = None
    baseline_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = {"code": self.code, "active": self.active}
        if self.feature is not None:
            d["feature"] = self.feature
        if self.value is not None:
            d["value"] = self.value
        if self.baseline_ref is not None:
            d["baseline_ref"] = self.baseline_ref
        return d


@dataclass
class CalcResult:
    status: str
    research_profile: str
    algorithm_version: str
    health_id: float | None
    completeness: dict[str, Any]
    safety: dict[str, Any]
    research_flags: list[ResearchFlag] = field(default_factory=list)
    effective_weights: dict[str, float] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "research_profile": self.research_profile,
            "algorithm_version": self.algorithm_version,
            "health_id": self.health_id,
            "completeness": self.completeness,
            "safety": self.safety,
            "research_flags": [f.to_dict() for f in self.research_flags],
            "effective_weights": self.effective_weights,
            "evidence": self.evidence,
            "disclaimer": (
                "Исследовательский результат. "
                "Не является медицинским диагнозом."
            ),
        }


class HealthIdEngine:
    def __init__(self, profile_path: Path = DEFAULT_PROFILE_PATH) -> None:
        self.cfg = load_yaml(profile_path)
        self.algorithm_version = self.cfg["algorithm_version"]
        self.profile = self.cfg["profile"]
        self.features_cfg = self.cfg["features"]
        self.weights = self.cfg["weights"]
        self.completeness_thr = self.cfg["completeness"]["threshold"]
        self.baseline_cfg = self.cfg["baseline"]

    def calculate(
        self,
        event: HealthEvent,
        history: list[dict] | None = None,
    ) -> CalcResult:
        history = history or []

        # 1. Нормализованные значения по признакам из конфига
        per_feature: dict[str, float | None] = {}
        per_group: dict[str, list[float]] = {}

        for m in event.measurements:
            cfg = self.features_cfg.get(m.name)
            if not cfg:
                continue
            score = normalized_score(
                x=m.value,
                low=cfg["low"],
                high=cfg["high"],
                lower_scale=cfg["lower_scale"],
                upper_scale=cfg["upper_scale"],
                valid_min=cfg["valid_min"],
                valid_max=cfg["valid_max"],
            )
            per_feature[m.name] = score
            if score is not None:
                per_group.setdefault(cfg["group"], []).append(score)

        # 2. Completeness
        expected = len(self.features_cfg)
        got = sum(1 for v in per_feature.values() if v is not None)
        completeness_value = round(got / expected, 4) if expected else 0.0
        missing = [k for k, v in per_feature.items() if v is None]

        # 3. Safety flags (критические)
        critical_flags = self._critical_safety_flags(event)

        # 4. Research flags (acute_deviation)
        research_flags: list[ResearchFlag] = []
        for m in event.measurements:
            cfg = self.features_cfg.get(m.name)
            if not cfg:
                continue
            bl = calculate_baseline(
                history=history,
                feature=m.name,
                current_event_timestamp=event.event_timestamp,
                window_days=self.baseline_cfg["window_days"],
                min_points=self.baseline_cfg["min_points"],
            )
            if not bl.available:
                research_flags.append(
                    ResearchFlag(
                        code="baseline_unavailable",
                        active=True,
                        feature=m.name,
                        value=m.value,
                    )
                )
                continue
            if self._acute_deviation(m.value, bl):
                research_flags.append(
                    ResearchFlag(
                        code="acute_deviation",
                        active=True,
                        feature=m.name,
                        value=m.value,
                        baseline_ref=f"baseline_{m.name}",
                    )
                )

        # 5. Effective weights только по группам с данными
        effective_weights = {}
        for g, weight in self.weights.items():
            if g in per_group:
                effective_weights[g] = weight

        # 6. Status
        if completeness_value < self.completeness_thr:
            status = "not_evaluable"
            health_id: float | None = None
        else:
            health_id = self._aggregate(per_group)
            status = "calculated"

        # 7. Safety override
        if critical_flags:
            safety_status = "critical"
            operational_status = "not_allowed_for_automation"
        else:
            safety_status = "no_critical_signal"
            operational_status = "research_only"

        # 8. Result
        return CalcResult(
            status=status,
            research_profile=self.profile,
            algorithm_version=self.algorithm_version,
            health_id=health_id,
            completeness={
                "value": completeness_value,
                "missing_features": missing,
                "partial": bool(missing),
            },
            safety={
                "status": safety_status,
                "operational_status": operational_status,
                "flags": critical_flags,
            },
            research_flags=research_flags,
            effective_weights=effective_weights,
            evidence={
                "input_event_ids": [str(event.event_id)],
                "baseline_refs": [
                    f.baseline_ref for f in research_flags
                    if f.code == "acute_deviation" and f.baseline_ref
                ],
                "formula_trace_ref": f"{self.algorithm_version}:default",
            },
        )

    # --- helpers ---

    def _aggregate(self, per_group: dict[str, list[float]]) -> float | None:
        if not per_group:
            return None
        weighted_sum = 0.0
        weight_total = 0.0
        for g, values in per_group.items():
            w = self.weights.get(g)
            if w is None:
                continue
            group_score = sum(values) / len(values)
            weighted_sum += w * group_score
            weight_total += w
        if weight_total == 0:
            return None
        return round(weighted_sum / weight_total, 4)

    def _critical_safety_flags(self, event: HealthEvent) -> list[str]:
        """Критические safety-сигналы по research-порогам.

        ВНИМАНИЕ: это research-пороги, не диагноз.
        Пороги в config: safety.critical_thresholds.
        """
        flags: list[str] = []
        by_name = {m.name: m.value for m in event.measurements}
        thr = self.cfg.get("safety", {}).get("critical_thresholds", {})

        t = by_name.get("temperature")
        if t is not None and "temperature" in thr:
            if t > thr["temperature"]["high"]:
                flags.append("temperature_above_38_5")
            elif t < thr["temperature"]["low"]:
                flags.append("temperature_below_35_5")

        spo2 = by_name.get("spo2")
        if spo2 is not None and "spo2" in thr:
            if spo2 < thr["spo2"]["low"]:
                flags.append("spo2_below_90")

        hr = by_name.get("heart_rate")
        if hr is not None and "heart_rate" in thr:
            if hr > thr["heart_rate"]["high"]:
                flags.append("heart_rate_above_150")
            elif hr < thr["heart_rate"]["low"]:
                flags.append("heart_rate_below_40")

        bps = by_name.get("blood_pressure_systolic")
        if bps is not None and "blood_pressure_systolic" in thr:
            if bps > thr["blood_pressure_systolic"]["high"]:
                flags.append("bp_systolic_above_180")
            elif bps < thr["blood_pressure_systolic"]["low"]:
                flags.append("bp_systolic_below_80")

        bpd = by_name.get("blood_pressure_diastolic")
        if bpd is not None and "blood_pressure_diastolic" in thr:
            if bpd > thr["blood_pressure_diastolic"]["high"]:
                flags.append("bp_diastolic_above_120")
            elif bpd < thr["blood_pressure_diastolic"]["low"]:
                flags.append("bp_diastolic_below_40")

        return flags

    def _acute_deviation(self, value: float, bl: Baseline) -> bool:
        if not bl.available or bl.center is None or bl.mad is None:
            return False
        # Порог: |x - median| > 3 * MAD (исследовательское правило).
        return abs(value - bl.center) > 3 * bl.mad
