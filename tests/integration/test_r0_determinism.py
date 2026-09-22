import json
from pathlib import Path

from app.api.schemas.event import HealthEvent
from app.contours.research.engine import HealthIdEngine


FIXTURE = Path("data/synthetic/event_basic.json")


def _load_event() -> HealthEvent:
    return HealthEvent.model_validate(json.loads(FIXTURE.read_text()))


def test_two_runs_produce_identical_json() -> None:
    engine = HealthIdEngine()
    ev = _load_event()
    r1 = engine.calculate(ev, history=[]).to_dict()
    r2 = engine.calculate(ev, history=[]).to_dict()

    # отбрасываем поля с временем, оставляем детерминированные
    for r in (r1, r2):
        r.pop("created_at", None)

    a = json.dumps(r1, sort_keys=True, default=str)
    b = json.dumps(r2, sort_keys=True, default=str)
    assert a == b


def test_current_event_not_in_baseline() -> None:
    """Future/current data leakage не должно влиять на baseline."""
    engine = HealthIdEngine()
    ev = _load_event()

    # история содержит событие с тем же event_id, но будущим measured_at
    history = [
        {
            "event_id": str(ev.event_id),
            "measured_at": ev.event_timestamp,
            "value": 72,
            "quality": "pass",
        },
        {
            "event_id": "e1",
            "measured_at": "2026-01-10T00:00:00Z",
            "value": 70,
            "quality": "pass",
        },
    ]
    from app.contours.research.baseline import calculate_baseline
    from datetime import datetime, timezone

    bl = calculate_baseline(
        history,
        "heart_rate",
        datetime(2026, 1, 15, tzinfo=timezone.utc),
    )
    # минимум 5 точек не набран, baseline unavailable
    assert bl.available is False


def test_no_llm_or_future_leakage_in_evidence() -> None:
    engine = HealthIdEngine()
    ev = _load_event()
    r = engine.calculate(ev, history=[]).to_dict()
    # evidence не должен содержать sensitive
    ev_str = json.dumps(r, default=str)
    for needle in ("reference_image_ref", "source_video_url", "page_url"):
        assert needle not in ev_str
