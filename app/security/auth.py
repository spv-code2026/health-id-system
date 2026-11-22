"""Единый модуль безопасности: JWT-аутентификация + RBAC (ТЗ УКЗ-17 §8.4)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Header, HTTPException, status
from pydantic import BaseModel

from app.config import settings

VALID_ROLES = {"intake", "researcher", "identity_reviewer", "auditor", "admin"}


class Actor(BaseModel):
    actor_id: str
    role: str


def create_access_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.jwt_expire_minutes)
    )
    to_encode.update(
        {
            "iat": now,
            "exp": expire,
            "iss": settings.jwt_issuer,
        }
    )
    return jwt.encode(
        to_encode,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        issuer=settings.jwt_issuer,
    )


async def get_actor(
    authorization: str | None = Header(default=None),
    x_actor_role: str | None = Header(default=None),
    x_actor_id: str = Header(default="anonymous"),
) -> Actor:
    """Извлекает актора из Bearer JWT.

    В non-production окружении (`environment != 'production'`) допускает
    заголовки `X-Actor-Role` / `X-Actor-Id` для интеграционных тестов и MVP-клиентов.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise credentials_exception
        try:
            payload = decode_access_token(token)
        except jwt.PyJWTError as exc:
            raise credentials_exception from exc

        actor_id = payload.get("sub")
        role = payload.get("role")
        if not actor_id or role not in VALID_ROLES:
            raise credentials_exception
        return Actor(actor_id=str(actor_id), role=str(role))

    # В production header-fallback запрещён
    if settings.environment == "production":
        raise credentials_exception

    if x_actor_role is None:
        raise credentials_exception

    if x_actor_role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"unknown role: {x_actor_role}",
        )

    return Actor(actor_id=x_actor_id, role=x_actor_role)
