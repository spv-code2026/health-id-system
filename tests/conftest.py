import pytest

from app.contours.identity.session_store import store
from app.security.audit import audit
from app.security.retention import retention_store


@pytest.fixture(autouse=True)
def _isolated_memory_stores():
    store.set_memory_mode(True)
    audit.set_memory_mode(True)
    retention_store.set_memory_mode(True)
    store.clear()
    audit.clear()
    retention_store.clear()
    yield
    store.clear()
    audit.clear()
    retention_store.clear()
