"""Строго 1:1 upload/archive verification endpoints для UI с сохранением в PostgreSQL."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.contours.identity.pipeline import execute_1to1_pipeline
from app.contours.identity.session_store import store
from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor
from app.security.hardening import get_client_ip, ml_guard, read_upload_limited, safe_resolve_under, validate_media_magic, verify_rate_limiter
from app.security.retention import RetentionClass, retention_store

router = APIRouter(prefix="/api/v1/ui/verify", tags=["ui-verify"])

ROOT = settings.datasets_dir
VIDEOS = ROOT / "unpacked" / "videos" / "videos"
PARQUET = ROOT / "deidentified" / "embeddings.parquet"
REFS_DIR = ROOT / "references"
REFS_MANIFEST = REFS_DIR / "manifest.json"


async def _persist_ui_result(actor: Actor, ref_label: str, out: dict, source: str) -> str:
    session, _ = await store.create(
        reference_image_ref=ref_label,
        consent_or_legal_basis_ref="ui-manual-1to1",
        correlation_ref=f"ui-{source}",
        client_context={"device_class": "web-console", "source": source},
        idempotency_key=f"ui-{uuid4()}",
    )
    sid = session.verification_session_id
    await retention_store.asave_evidence(sid, out.get("reference_preview"), out.get("video_preview"))
    await store.complete(sid, {
        "verification_session_id": sid,
        "status": out["status"],
        "decision_reason_codes": out["reason_codes"],
        "match": {"score": out["match_score"], "threshold_profile": "identity_v1_0_31", "status": "pass" if out["match_score"] is not None and out["match_score"] >= out["threshold"] else "not_evaluable" if out["match_score"] is None else "fail"},
        "liveness": out["liveness"],
        "quality_checks": out["quality_checks"],
        "algorithm_version": out["algorithm_version"],
        "model_versions": out["model_versions"],
        "config_snapshot_hash": out["config_snapshot_hash"],
        "review_required": out["review_required"],
        "latency_s": out["latency_s"],
        "trace_id": session.trace_id,
        "audit_ref": session.trace_id,
    })
    await audit.arecord(AuditEvent(actor=actor.actor_id, action="ui.verify_1to1", resource=f"session:{sid}", result=out["status"], trace_id=session.trace_id, detail={"source": source}))
    return sid


@router.post("/upload")
async def verify_upload(
    request: Request,
    video: UploadFile | None = File(default=None),
    video_id: str | None = Form(default=None),
    reference: UploadFile | None = File(default=None),
    subject_ref: str | None = Form(default=None),
    actor: Actor = Depends(get_actor),
):
    if actor.role not in {"intake", "admin", "researcher"}:
        raise HTTPException(403, "role not allowed")
    verify_rate_limiter.check(f"verify:{get_client_ip(request)}")
    if video is None and not video_id:
        raise HTTPException(422, "Требуется видео: загрузите файл, запишите с камеры или выберите видео из датасета")
    if reference is None and not subject_ref:
        raise HTTPException(422, "Требуется эталон: загрузите фото (reference) или выберите субъекта (subject_ref)")

    ref_tmp: str | None = None
    vid_tmp: str | None = None
    try:
        if video is not None:
            vid_bytes = await read_upload_limited(video)
            validate_media_magic(vid_bytes, "video")
            with tempfile.NamedTemporaryFile(suffix=Path(video.filename or "vid.mp4").suffix or ".mp4", delete=False) as fv:
                fv.write(vid_bytes)
                vid_tmp = fv.name
            vid_path = Path(vid_tmp)
            source = "upload"
        else:
            vid_path = safe_resolve_under(VIDEOS, str(video_id))
            if not vid_path.exists():
                raise HTTPException(404, f"Видео {video_id} не найдено")
            source = "dataset"

        if reference is not None:
            ref_bytes = await read_upload_limited(reference, max_bytes=20 * 1024 * 1024)
            validate_media_magic(ref_bytes, "image")
            with tempfile.NamedTemporaryFile(suffix=Path(reference.filename or "ref.jpg").suffix or ".jpg", delete=False) as fr:
                fr.write(ref_bytes)
                ref_tmp = fr.name
            ref_path = Path(ref_tmp)
            ref_label = f"upload:{Path(reference.filename or 'ref.jpg').name}"
        else:
            ref_path = safe_resolve_under(REFS_DIR, f"{subject_ref}.jpg")
            if not ref_path.exists():
                raise HTTPException(404, f"Эталон {subject_ref} не найден")
            ref_label = str(subject_ref)

        async with ml_guard.acquire():
            out = await run_in_threadpool(execute_1to1_pipeline, vid_path, ref_path)
    finally:
        if ref_tmp:
            Path(ref_tmp).unlink(missing_ok=True)
        if vid_tmp:
            Path(vid_tmp).unlink(missing_ok=True)
        if vid_tmp or ref_tmp:
            await retention_store.aregister(RetentionClass.RAW_MEDIA, immediate_deleted=True)

    sid = await _persist_ui_result(actor, ref_label, out, source=source)
    return {**out, "verification_session_id": sid, "subject_ref": subject_ref, "video_id": video_id}


@router.get("/references")
async def list_references(actor: Actor = Depends(get_actor)):
    if not REFS_MANIFEST.exists():
        return {"items": [], "note": "Сначала запустите generate_references.py"}
    manifest = json.loads(REFS_MANIFEST.read_text(encoding="utf-8"))
    from app.contours.identity.pipeline import read_image_b64
    items = []
    for sid, info in manifest.items():
        img_b64 = read_image_b64(REFS_DIR / info["filename"])
        if img_b64:
            items.append({"subject_ref": sid, "video_id": info["video_id"], "preview": img_b64})
    return {"items": items, "total": len(items)}


@router.get("/videos")
async def list_videos(actor: Actor = Depends(get_actor)):
    if not PARQUET.exists():
        return {"items": []}
    df = pd.read_parquet(PARQUET)
    df = df[df["embedding"].notna() & df["subject_ref"].notna()]
    items = [{"subject_ref": sid, "video_id": v, "exists": (VIDEOS / v).exists()} for sid, group in df.groupby("subject_ref") for v in group["video_id"].tolist()[:20]]
    items.sort(key=lambda x: x["subject_ref"])
    return {"items": items, "total": len(items)}
