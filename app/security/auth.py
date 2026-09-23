"""Упрощённый RBAC для MVP.

Роль передаётся через заголовок X-Actor-Role и X-Actor-Id.
В production заменить на OIDC + JWT (раздел 8.2 ТЗ).
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header, HTTPException, status


ALLOWED_ROLES = {
    "researcher",
    "clinical_reviewer",
    "identity_reviewer",
    "auditor",
    "intake",
    "admin",
}


@dataclass
class Actor:
    actor_id: str
    role: str


async def get_actor(
    x_actor_id: str = Header(default="anonymous"),
    x_actor_role: str = Header(default="researcher"),
) -> Actor:
    if x_actor_role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"unknown role: {x_actor_role}",
        )
    return Actor(actor_id=x_actor_id, role=x_actor_role)


def require_roles(*roles: str):
    async def _checker(actor: Actor = None) -> Actor:  # placeholder
        return actor

    return _checker
