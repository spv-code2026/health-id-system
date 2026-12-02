"""Строго 1:1 UI endpoints по архивным эталонам (без 1:N и без медданных по ТЗ УКЗ-17)."""
from __future__ import annotations

import json

import pandas as pd
from fastapi import Request, APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool

from app.api.routes.ui_verify import _persist_ui_result
from app.config import settings
from app.contours.identity.pipeline import execute_1to1_pipeline, read_image_b64
from app.security.auth import Actor, get_actor
from app.security.hardening import get_client_ip, ml_guard, verify_rate_limiter, safe_resolve_under

from fastapi.responses import FileResponse

router = APIRouter(prefix="/api/v1/ui/real", tags=["ui-real"])

ROOT = settings.datasets_dir
REFS_DIR = ROOT / "references"
EMPLOYEES = ROOT / "employees_index.json"
VIDEOS = ROOT / "unpacked" / "videos" / "videos"
PARQUET = ROOT / "deidentified" / "embeddings.parquet"



def _load_exam_data(video_id: str) -> dict | None:
    exams_path = ROOT / "examinations.parquet"
    if not exams_path.exists():
        return None
    df_exams = pd.read_parquet(exams_path)
    ex_row = df_exams[df_exams["video_id"] == video_id]
    if ex_row.empty:
        return None
    ex = ex_row.iloc[0]
    return {
        "object_id": str(ex["object_id"]),
        "exam_date_ru": ex["exam_date_ru"] or "",
        "exam_time_ru": ex["exam_time_ru"] or "",
        "heart_rate": float(ex["heart_rate"]) if pd.notna(ex["heart_rate"]) else None,
        "blood_pressure_systolic": float(ex["blood_pressure_systolic"]) if pd.notna(ex["blood_pressure_systolic"]) else None,
        "blood_pressure_diastolic": float(ex["blood_pressure_diastolic"]) if pd.notna(ex["blood_pressure_diastolic"]) else None,
        "temperature": float(ex["temperature"]) if pd.notna(ex["temperature"]) else None,
        "alcohol": ex["alcohol"] if pd.notna(ex["alcohol"]) else None,
        "health_id": float(ex["health_id"]) if pd.notna(ex["health_id"]) else None,
        "health_status": ex["health_status"],
        "safety": ex["safety"],
        "result_auto": ex["result_auto"] or "",
        "result_medic": ex["result_medic"] or "",
        "exam_type": ex["exam_type"] or "",
    }

def _load_employees() -> list[dict]:
    if not EMPLOYEES.exists():
        return []
    return json.loads(EMPLOYEES.read_text(encoding="utf-8"))["employees"]


@router.get("/employees")
async def list_employees(_: Actor = Depends(get_actor)):
    """Список субъектов с эталонным фото для 1:1 выбора."""
    out = []
    for e in _load_employees():
        out.append({
            "subject_ref": e["subject_ref"],
            "full_name": e["full_name"],
            "tabelny": e["tabelny"],
            "organization": e["organization"],
            "preview": read_image_b64(REFS_DIR / f"{e['subject_ref']}.jpg"),
        })
    return {"employees": out, "total": len(out)}


@router.get("/videos")
async def list_videos_fast(_: Actor = Depends(get_actor)):
    if not PARQUET.exists():
        return {"items": [], "total": 0}
    df = pd.read_parquet(PARQUET)
    df = df[df["embedding"].notna() & df["subject_ref"].notna()]
    items = [{"video_id": row["video_id"], "subject_ref": row["subject_ref"]} for _, row in df.iterrows()]
    return {"items": items, "total": len(items)}


@router.get("/video/{video_id}")
async def get_archive_video(video_id: str, _: Actor = Depends(get_actor)):
    """Безопасная выдача видео из архива для предпросмотра в UI."""
    vid_path = safe_resolve_under(VIDEOS, str(video_id))
    if not vid_path.exists():
        raise HTTPException(404, "video not found")
    return FileResponse(vid_path, media_type="video/mp4", filename=vid_path.name)


@router.post("/verify")
async def verify_from_archive(request: Request, body: dict, actor: Actor = Depends(get_actor)):
    """Строго 1:1 проверка: эталон subject_ref vs выбранное video_id с записью в PostgreSQL."""
    if actor.role not in {"intake", "admin", "researcher"}:
        raise HTTPException(403, "role not allowed")

    subject_ref = body.get("subject_ref")
    video_id = body.get("video_id")
    if not subject_ref or not video_id:
        raise HTTPException(422, "subject_ref and video_id required")

    ref_path = safe_resolve_under(REFS_DIR, f"{subject_ref}.jpg")
    vid_path = safe_resolve_under(VIDEOS, str(video_id))
    if not ref_path.exists():
        raise HTTPException(404, "reference not found")
    if not vid_path.exists():
        raise HTTPException(404, "video not found")

    verify_rate_limiter.check(f"verify:{get_client_ip(request)}")
    async with ml_guard.acquire():
        out = await run_in_threadpool(execute_1to1_pipeline, vid_path, ref_path)
    sid = await _persist_ui_result(actor, str(subject_ref), out, source="archive")

    emp = next((e for e in _load_employees() if e["subject_ref"] == subject_ref), None)
    employee_safe = (
        {
            "subject_ref": emp["subject_ref"],
            "full_name": emp["full_name"],
            "tabelny": emp["tabelny"],
            "organization": emp["organization"],
            "examinations_count": emp.get("examinations_count", 0),
        }
        if emp
        else None
    )
    return {
        **out,
        "verification_session_id": sid,
        "subject_ref": subject_ref,
        "video_id": video_id,
        "employee": employee_safe,
        "exam_data": _load_exam_data(str(video_id)),
    }


@router.post("/identify")
async def identify_disabled(_: Actor = Depends(get_actor)):
    """1:N поиск запрещён в MVP по ТЗ УКЗ-17 §1.3."""
    raise HTTPException(
        status_code=410,
        detail="1:N идентификация отключена согласно ТЗ УКЗ-17 §1.3 — используйте строгую 1:1 верификацию (/api/v1/ui/real/verify).",
    )
