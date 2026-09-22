from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median


def _to_dt(value) -> datetime:
    """Приводит measured_at к timezone-aware datetime.

    Принимает datetime или ISO-8601 строку. Naive datetime трактуется как UTC.
    """
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        s = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
    else:
        raise TypeError(f"unsupported measured_at type: {type(value)}")

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass
class Baseline:
    available: bool
    center: float | None = None
    mad: float | None = None
    reason: str | None = None
    source_event_ids: list[str] | None = None
    window_days: int = 90
    min_points: int = 5


def calculate_baseline(
    history: list[dict],
    feature: str,
    current_event_timestamp: datetime,
    window_days: int = 90,
    min_points: int = 5,
) -> Baseline:
    """Baseline по ТЗ п.6.8.

    history: список dict с ключами event_id, measured_at, value, quality.
    Только события строго до current_event_timestamp и в окне window_days.
    measured_at может быть datetime или ISO-8601 строкой.
    """
    current_dt = _to_dt(current_event_timestamp)
    cutoff = current_dt - timedelta(days=window_days)

    filtered = []
    for row in history:
        dt = _to_dt(row["measured_at"])
        if (
            dt < current_dt
            and dt >= cutoff
            and row.get("quality") == "pass"
            and row.get("value") is not None
        ):
            filtered.append({**row, "measured_at": dt})

    if len(filtered) < min_points:
        return Baseline(
            available=False,
            reason="insufficient_history",
            window_days=window_days,
            min_points=min_points,
        )

    values = [row["value"] for row in filtered]
    center = median(values)
    mad = median([abs(v - center) for v in values])

    if mad == 0:
        return Baseline(
            available=False,
            reason="zero_mad",
            center=center,
            mad=0.0,
            source_event_ids=[row["event_id"] for row in filtered],
            window_days=window_days,
            min_points=min_points,
        )

    return Baseline(
        available=True,
        center=center,
        mad=mad,
        source_event_ids=[row["event_id"] for row in filtered],
        window_days=window_days,
        min_points=min_points,
    )
