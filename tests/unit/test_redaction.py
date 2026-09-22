from app.security.redaction import redact


def test_redact_sensitive_keys() -> None:
    payload = {
        "reference_image_ref": "img-123",
        "consent_or_legal_basis_ref": "consent-1",
        "safe_field": "ok",
    }
    out = redact(payload)
    assert out["reference_image_ref"] == "***"
    assert out["consent_or_legal_basis_ref"] == "***"
    assert out["safe_field"] == "ok"


def test_redact_nested() -> None:
    payload = {"a": {"token": "abc", "x": 1}}
    out = redact(payload)
    assert out["a"]["token"] == "***"
    assert out["a"]["x"] == 1
