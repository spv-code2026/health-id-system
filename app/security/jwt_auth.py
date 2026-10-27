"""JWT-based auth для demo UI.

Mock users (для demo) + JWT token. В production — OIDC.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt  # PyJWT

# В demo — фиксированный секрет. В production — из Vault/KMS.
DEMO_SECRET = "demo-secret-change-in-production-please-1234567890"
ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 86400

# Demo users (в production — из БД / OIDC)
DEMO_USERS: dict[str, dict[str, Any]] = {
    "pavel": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "admin", "actor_id": "u-pavel"},
    "reviewer": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "identity_reviewer", "actor_id": "u-reviewer"},
    "auditor": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "auditor", "actor_id": "u-auditor"},
    "operator": {"password_hash": hashlib.sha256(b"demo123").hexdigest(), "role": "intake", "actor_id": "u-operator"},
}


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    user = DEMO_USERS.get(username)
    if user is None:
        return None
    if user["password_hash"] != hashlib.sha256(password.encode()).hexdigest():
        return None
    return {"actor_id": user["actor_id"], "role": user["role"]}


def create_token(actor_id: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": actor_id,
        "role": role,
        "iat": now,
        "exp": now + timedelta(seconds=TOKEN_TTL_SECONDS),
        "iss": "ukz17-demo",
    }
    return jwt.encode(payload, DEMO_SECRET, algorithm=ALGORITHM)


def verify_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(
            token, DEMO_SECRET, algorithms=[ALGORITHM],
            issuer="ukz17-demo",
        )
    except jwt.PyJWTError:
        return None
