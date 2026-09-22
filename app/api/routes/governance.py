from fastapi import APIRouter, Depends, HTTPException, status

from app.security.audit import audit
from app.security.auth import Actor, get_actor

router = APIRouter(prefix="/api/v1", tags=["governance"])


@router.get("/audit-events")
async def list_audit(actor: Actor = Depends(get_actor)) -> dict:
    if actor.role not in {"auditor", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="audit access requires auditor or admin role",
        )
    return {"events": audit.all(), "chain_ok": audit.verify_chain()}
