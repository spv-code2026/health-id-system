from typing import Any


class InMemoryStore:
    def __init__(self) -> None:
        self._events_by_id: dict[str, dict[str, Any]] = {}
        self._idempotency_index: dict[str, str] = {}

    def get_event(self, event_id: str) -> dict[str, Any] | None:
        return self._events_by_id.get(event_id)

    def get_by_idempotency(self, key: str) -> str | None:
        return self._idempotency_index.get(key)

    def save_event(
        self, event_id: str, payload: dict[str, Any], idempotency_key: str
    ) -> None:
        self._events_by_id[event_id] = payload
        self._idempotency_index[idempotency_key] = event_id

    def count(self) -> int:
        return len(self._events_by_id)


store = InMemoryStore()
