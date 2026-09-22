from datetime import datetime, timezone

from app.contours.research.baseline import calculate_baseline


def _row(event_id: str, ts: datetime, value: float, quality: str = "pass"):
    return {
        "event_id": event_id,
        "measured_at": ts,
        "value": value,
        "quality": quality,
    }


def test_insufficient_history_returns_unavailable() -> None:
    now = datetime(2026, 1, 15, tzinfo=timezone.utc)
    hist = [
        _row("e1", datetime(2026, 1, 14, tzinfo=timezone.utc), 70),
        _row("e2", datetime(2026, 1, 13, tzinfo=timezone.utc), 72),
    ]
    bl = calculate_baseline(hist, "heart_rate", now)
    assert bl.available is False
    assert bl.reason == "insufficient_history"


def test_baseline_uses_only_past_events() -> None:
    now = datetime(2026, 1, 15, tzinfo=timezone.utc)
    hist = [
        _row("e1", datetime(2026, 1, 14, tzinfo=timezone.utc), 70),
        _row("e2", datetime(2026, 1, 13, tzinfo=timezone.utc), 72),
        _row("e3", datetime(2026, 1, 12, tzinfo=timezone.utc), 71),
        _row("e4", datetime(2026, 1, 11, tzinfo=timezone.utc), 73),
        _row("e5", datetime(2026, 1, 10, tzinfo=timezone.utc), 69),
        # future — не должен попасть
        _row("future", datetime(2026, 1, 20, tzinfo=timezone.utc), 999),
    ]
    bl = calculate_baseline(hist, "heart_rate", now)
    assert bl.available is True
    assert "future" not in (bl.source_event_ids or [])
    assert bl.center == 71.0


def test_zero_mad_returns_unavailable() -> None:
    now = datetime(2026, 1, 15, tzinfo=timezone.utc)
    hist = [
        _row(f"e{i}", datetime(2026, 1, 14 - i, tzinfo=timezone.utc), 70)
        for i in range(5)
    ]
    bl = calculate_baseline(hist, "heart_rate", now)
    assert bl.available is False
    assert bl.reason == "zero_mad"
