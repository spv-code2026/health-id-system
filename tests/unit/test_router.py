from app.contours.identity.router import DecisionRouter, RouterInput


def _q(**kw):
    """Базовый набор quality checks (pass)."""
    return [
        {"name": "face_presence", "value": 0.9, "threshold": 0.7, "unit": "ratio", "status": "pass", "calibration_ref": "v0"},
        {"name": "resolution", "value": 1080, "threshold": 480, "unit": "px", "status": "pass", "calibration_ref": "v0"},
    ]


def test_verified_route():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.85,
        pad_status="pass",
    ))
    assert r.status == "verified"
    assert not r.reason_codes


def test_not_verified_low_match():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.10,
        pad_status="pass",
    ))
    assert r.status == "not_verified"
    assert "match_below_threshold" in r.reason_codes


def test_manual_review_borderline():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.25,
        pad_status="pass",
    ))
    assert r.status == "manual_review"
    assert "match_borderline" in r.reason_codes
    assert r.review_required


def test_not_evaluable_no_face():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.85,
        pad_status="pass",
        no_face=True,
    ))
    assert r.status == "not_evaluable"
    assert "no_face" in r.reason_codes


def test_not_evaluable_multiple_faces():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.85,
        pad_status="pass",
        multiple_faces=True,
    ))
    assert r.status == "not_evaluable"
    assert "multiple_faces" in r.reason_codes


def test_not_evaluable_reference_unavailable():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.85,
        reference_available=False,
    ))
    assert r.status == "not_evaluable"
    assert "reference_unavailable" in r.reason_codes


def test_pad_not_evaluable_goes_manual():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.85,
        pad_status="not_evaluable",
    ))
    assert r.status == "manual_review"


def test_pad_fail_not_verified():
    r = DecisionRouter().route(RouterInput(
        quality_checks=_q(),
        match_score=0.85,
        pad_status="fail",
    ))
    assert r.status == "not_verified"
    assert "liveness_failed" in r.reason_codes


def test_low_face_presence_not_evaluable():
    r = DecisionRouter().route(RouterInput(
        quality_checks=[
            {"name": "face_presence", "value": 0.30, "threshold": 0.7, "unit": "ratio", "status": "fail", "calibration_ref": "v0"},
        ],
        match_score=0.85,
        pad_status="pass",
    ))
    assert r.status == "not_evaluable"
    assert "quality_low" in r.reason_codes
