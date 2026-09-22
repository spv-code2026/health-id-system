from app.security.audit import AuditEvent, AuditLog


def test_audit_append_only_and_chain_ok() -> None:
    log = AuditLog()
    log.record(AuditEvent(
        actor="u1", action="intake.accept",
        resource="event:e1", result="accepted",
    ))
    log.record(AuditEvent(
        actor="u1", action="research.calculate",
        resource="event:e1", result="calculated",
    ))
    assert len(log.all()) == 2
    assert log.verify_chain() is True


def test_audit_event_has_required_fields() -> None:
    e = AuditEvent(
        actor="u1", action="a", resource="r", result="ok",
    )
    d = e.to_dict()
    for k in ("actor", "action", "resource", "result",
              "timestamp", "trace_id"):
        assert k in d
