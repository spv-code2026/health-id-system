from datetime import datetime, timedelta, timezone

from app.security.retention import (
    RETENTION_HOURS, RetentionClass, RetentionStore,
)


def test_register_and_count():
    s = RetentionStore()
    s.register(RetentionClass.RAW_MEDIA)
    s.register(RetentionClass.REVIEW_BUFFER)
    assert s.count() == 2


def test_raw_media_deleted_immediately():
    s = RetentionStore()
    s.register(RetentionClass.RAW_MEDIA)
    assert s.delete_expired().deleted_count == 1


def test_review_buffer_not_deleted_within_24h():
    s = RetentionStore()
    s.register(RetentionClass.REVIEW_BUFFER)
    assert s.delete_expired().deleted_count == 0


def test_review_buffer_deleted_after_24h():
    s = RetentionStore()
    old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    s.register(RetentionClass.REVIEW_BUFFER, created_at=old)
    assert s.delete_expired().deleted_count == 1


def test_audit_log_never_deleted():
    s = RetentionStore()
    old = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat()
    s.register(RetentionClass.AUDIT_LOG, created_at=old)
    assert s.delete_expired().deleted_count == 0


def test_embedding_deleted_immediately():
    s = RetentionStore()
    s.register(RetentionClass.EMBEDDING)
    assert s.delete_expired().deleted_count == 1


def test_double_deletion_skipped():
    s = RetentionStore()
    s.register(RetentionClass.RAW_MEDIA)
    assert s.delete_expired().deleted_count == 1
    assert s.delete_expired().deleted_count == 0


def test_retention_hours_config():
    assert RETENTION_HOURS[RetentionClass.RAW_MEDIA] == 0
    assert RETENTION_HOURS[RetentionClass.REVIEW_BUFFER] == 24
    assert RETENTION_HOURS[RetentionClass.EMBEDDING] == 0
    assert RETENTION_HOURS[RetentionClass.AUDIT_LOG] < 0
