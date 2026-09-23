"""Тесты whitelist для UKЗ-14."""
import pytest

from app.adapters.ukz14 import Ukz14Adapter, UKZ14_WHITELIST


def _session_result(**extra):
    base = {
        "verification_session_id": "00000000-0000-0000-0000-000000000001",
        "correlation_ref": "corr-1",
        "status": "verified",
        "decision_reason_codes": [],
        "algorithm_version": "ukz17_v0.1.0",
        "config_snapshot_hash": "sha256:abc",
        "created_at": "2026-01-01T00:00:00+00:00",
        "completed_at": "2026-01-01T00:01:00+00:00",
    }
    base.update(extra)
    return base


def test_build_payload_basic() -> None:
    a = Ukz14Adapter()
    payload = a.build_payload(_session_result())
    assert payload["status"] == "verified"
    assert payload["verification_session_id"].startswith("00000000")


def test_payload_has_only_whitelist_fields() -> None:
    a = Ukz14Adapter()
    payload = a.build_payload(_session_result())
    for k in payload.keys():
        assert k in UKZ14_WHITELIST, f"non-whitelist field: {k}"


def test_rejects_video_field() -> None:
    a = Ukz14Adapter()
    with pytest.raises(ValueError, match="forbidden field"):
        a.build_payload(_session_result(video=b"..."))


def test_rejects_embedding_field() -> None:
    a = Ukz14Adapter()
    with pytest.raises(ValueError, match="forbidden field"):
        a.build_payload(_session_result(embedding=[0.1, 0.2]))


def test_rejects_reference_image() -> None:
    a = Ukz14Adapter()
    with pytest.raises(ValueError, match="forbidden field"):
        a.build_payload(_session_result(reference_image=b"..."))


def test_rejects_medical_fields() -> None:
    a = Ukz14Adapter()
    with pytest.raises(ValueError, match="forbidden field"):
        a.build_payload(_session_result(heart_rate=72))


def test_rejects_nested_video() -> None:
    a = Ukz14Adapter()
    with pytest.raises(ValueError, match="forbidden field"):
        a.build_payload(_session_result(inner={"video": b"..."}))


def test_no_correlation_ok() -> None:
    a = Ukz14Adapter()
    payload = a.build_payload(_session_result(correlation_ref=None))
    assert payload["correlation_ref"] is None
