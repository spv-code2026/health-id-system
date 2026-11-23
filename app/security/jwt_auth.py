"""Единый helper пользователей и токенов для UI и API (delegates to auth.py)."""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

import jwt

from app.security.auth import (
    create_access_token,
    decode_access_token,
)

DEMO_USERS: dict[str, dict[str, Any]] = {
    "pavel": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "admin", "actor_id": "u-pavel"},
    "reviewer": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "identity_reviewer", "actor_id": "u-reviewer"},
    "auditor": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "auditor", "actor_id": "u-auditor"},
    "operator": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "intake", "actor_id": "u-operator"},
    "researcher": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "researcher", "actor_id": "u-researcher"},
}


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    user = DEMO_USERS.get((username or "").strip().lower())
    if user is None:
        return None
    cand_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(user["password_hash"], cand_hash):
        return None
    return {"actor_id": user["actor_id"], "role": user["role"]}


def create_token(actor_id: str, role: str) -> str:
    return create_access_token({"sub": actor_id, "role": role})


def verify_token(token: str) -> dict[str, Any] | None:
    try:
        return decode_access_token(token)
    except jwt.PyJWTError:
        return None
