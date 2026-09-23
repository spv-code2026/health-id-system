"""Retention endpoints (A17-12)."""
from fastapi import APIRouter, Depends, HTTPException

from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor
from app.security.retention import retention_store, DeletionReport

router = APIRouter(prefix="/api/v1/retention", tags=["retention"])


@router.post("/run-deletion")
async def run_deletion(actor: Actor = Depends(get_actor)) -> dict:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    report: DeletionReport = retention_store.delete_expired()
    audit.record(AuditEvent(
        actor=actor.actor_id,
        action="retention.run_deletion",
        resource="retention_store",
        result="ok",
        detail={"deleted_count": report.deleted_count},
    ))
    return report.to_dict()


@router.get("/status")
async def retention_status(actor: Actor = Depends(get_actor)) -> dict:
    if actor.role not in {"auditor", "admin"}:
        raise HTTPException(status_code=403, detail="auditor/admin role required")
    items = retention_store.all()
    by_class: dict[str, int] = {}
    for i in items:
        k = i.retention_class.value
        by_class[k] = by_class.get(k, 0) + 1
    return {
        "total": len(items),
        "by_class": by_class,
        "deleted": sum(1 for i in items if i.deleted_at is not None),
    }
