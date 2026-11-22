"""Retention endpoints (A17-12)."""
from fastapi import APIRouter, Depends, HTTPException
from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor
from app.security.retention import DeletionReport, retention_store

router = APIRouter(prefix="/api/v1/retention", tags=["retention"])


@router.post("/run-deletion")
async def run_deletion(actor: Actor = Depends(get_actor)) -> dict:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    report: DeletionReport = await retention_store.adelete_expired()
    await audit.arecord(AuditEvent(actor=actor.actor_id, action="retention.run_deletion", resource="retention_store", result="ok", detail={"deleted_count": report.deleted_count}))
    return report.to_dict()


@router.get("/status")
async def retention_status(actor: Actor = Depends(get_actor)) -> dict:
    if actor.role not in {"auditor", "admin"}:
        raise HTTPException(status_code=403, detail="auditor/admin role required")
    items = await retention_store.aall()
    by_class: dict[str, int] = {}
    for i in items:
        by_class[i.retention_class.value] = by_class.get(i.retention_class.value, 0) + 1
    return {"total": len(items), "by_class": by_class, "deleted": sum(1 for i in items if i.deleted_at is not None)}
