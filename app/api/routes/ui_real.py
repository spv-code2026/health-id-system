"""Real data endpoints для UI — сотрудники + осмотры."""
from __future__ import annotations
import base64
import json
from pathlib import Path
import pandas as pd
import numpy as np
from fastapi import APIRouter, Depends, Header, HTTPException

from app.contours.identity.face_matcher import FaceMatcher
from app.contours.identity.router import DecisionRouter, RouterInput
from app.security.jwt_auth import verify_token

router = APIRouter(prefix="/api/v1/ui/real", tags=["ui-real"])

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
REFS_DIR = ROOT / "references"
EMPLOYEES = ROOT / "employees_index.json"
EXAMS = ROOT / "examinations.parquet"
VIDEOS = ROOT / "unpacked" / "videos" / "videos"

_matcher = None

def get_matcher():
    global _matcher
    if _matcher is None: _matcher = FaceMatcher()
    return _matcher

def _require_auth(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing token")
    p = verify_token(authorization.removeprefix("Bearer ").strip())
    if p is None: raise HTTPException(401, "invalid token")
    return p

def _b64(path: Path) -> str | None:
    if not path.exists(): return None
    return base64.b64encode(path.read_bytes()).decode()

def _load_employees():
    if not EMPLOYEES.exists(): return []
    return json.loads(EMPLOYEES.read_text(encoding="utf-8"))["employees"]

@router.get("/employees")
async def list_employees(_: dict = Depends(_require_auth)):
    """Список сотрудников с ФИО и эталоном."""
    emps = _load_employees()
    out = []
    for e in emps:
        preview = _b64(REFS_DIR / f"{e['subject_ref']}.jpg")
        out.append({
            "subject_ref": e["subject_ref"],
            "full_name": e["full_name"],
            "tabelny": e["tabelny"],
            "gender": e["gender"],
            "birth_date": e["birth_date"],
            "organization": e["organization"],
            "examinations_count": e["examinations_count"],
            "preview": preview,
        })
    return {"employees": out, "total": len(out)}

@router.get("/employees/{subject_ref}/exams")
async def list_exams(subject_ref: str, _: dict = Depends(_require_auth)):
    """Список осмотров конкретного сотрудника."""
    if not EXAMS.exists(): return {"exams": []}
    df = pd.read_parquet(EXAMS)
    df = df[df["subject_ref"] == subject_ref].sort_values("exam_date", ascending=False)
    out = []
    for _, r in df.iterrows():
        out.append({
            "object_id": r["object_id"],
            "exam_date_ru": r["exam_date_ru"] or "",
            "exam_time_ru": r["exam_time_ru"] or "",
            "exam_date": r["exam_date"],
            "video_id": r["video_id"] if pd.notna(r["video_id"]) else None,
            "health_id": float(r["health_id"]) if pd.notna(r["health_id"]) else None,
            "health_status": r["health_status"],
            "safety": r["safety"],
            "heart_rate": float(r["heart_rate"]) if pd.notna(r["heart_rate"]) else None,
            "bp_sys": float(r["blood_pressure_systolic"]) if pd.notna(r["blood_pressure_systolic"]) else None,
            "bp_dia": float(r["blood_pressure_diastolic"]) if pd.notna(r["blood_pressure_diastolic"]) else None,
            "temperature": float(r["temperature"]) if pd.notna(r["temperature"]) else None,
            "alcohol": r["alcohol"] if pd.notna(r["alcohol"]) else None,
        })
    return {"subject_ref": subject_ref, "exams": out, "total": len(out)}

@router.post("/verify")
async def verify_from_archive(body: dict, _: dict = Depends(_require_auth)):
    """Проверка: эталон сотрудника vs видео осмотра."""
    subject_ref = body.get("subject_ref")
    video_id = body.get("video_id")
    if not subject_ref or not video_id:
        raise HTTPException(422, "subject_ref and video_id required")

    ref_path = REFS_DIR / f"{subject_ref}.jpg"
    vid_path = VIDEOS / video_id
    if not ref_path.exists(): raise HTTPException(404, "reference not found")
    if not vid_path.exists(): raise HTTPException(404, "video not found")

    m = get_matcher()
    ref_res = m.analyze_image(ref_path)
    if ref_res.embedding is None: raise HTTPException(422, "no face in reference")

    vid_res = m.analyze_video(vid_path)

    import cv2
    import numpy as np

    # Preview видео
    cap = cv2.VideoCapture(str(vid_path))
    preview_frame = None
    for _ in range(60):
        ret, frame = cap.read()
        if not ret: break
        faces = m._app.get(frame)
        if faces:
            f = max(faces, key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]))
            x1,y1,x2,y2 = [int(v) for v in f.bbox]
            cv2.rectangle(frame,(x1,y1),(x2,y2),(0,200,255),3)
            if f.kps is not None:
                for kp in f.kps:
                    cv2.circle(frame,(int(kp[0]),int(kp[1])),5,(0,255,128),-1)
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY,85])
            if ok: preview_frame = base64.b64encode(buf.tobytes()).decode()
            break
    cap.release()

    if vid_res.embedding is None:
        return {
            "status": "not_evaluable",
            "reason_codes": ["no_face"],
            "match_score": None,
            "reference_preview": _b64(ref_path),
            "video_preview": preview_frame,
            "quality_checks": [c.to_dict() for c in vid_res.quality_checks],
        }

    score = m.cosine_similarity(vid_res.embedding, ref_res.embedding)
    routed = DecisionRouter().route(RouterInput(
        quality_checks=[c.to_dict() for c in vid_res.quality_checks],
        match_score=score, pad_status="not_evaluable",
    ))

    # ФИО сотрудника
    emps = _load_employees()
    emp = next((e for e in emps if e["subject_ref"] == subject_ref), None)

    return {
        "status": routed.status,
        "reason_codes": routed.reason_codes,
        "match_score": round(score, 4),
        "threshold": 0.31,
        "decision": (
            "verification_pass" if score >= 0.31
            else "manual_review" if score >= 0.20 else "fail"
        ),
        "reference_preview": _b64(ref_path),
        "video_preview": preview_frame,
        "quality_checks": [c.to_dict() for c in vid_res.quality_checks],
        "employee": emp,
        "algorithm_version": f"face_{m.model_name}_v1",
    }


@router.post("/identify")
async def identify_from_video(body: dict, _: dict = Depends(_require_auth)):
    """Быстрое определение сотрудника по видео (из кэша)."""
    video_id = body.get("video_id")
    if not video_id:
        raise HTTPException(422, "video_id required")

    # 1. Загрузка video embedding
    df_vid = pd.read_parquet(ROOT / "deidentified" / "embeddings.parquet")
    row = df_vid[df_vid["video_id"] == video_id]
    if row.empty or row.iloc[0]["embedding"] is None:
        raise HTTPException(404, "video not found or no embedding")

    vid_emb = np.array(row.iloc[0]["embedding"], dtype=np.float32)
    vid_subj = row.iloc[0]["subject_ref"]

    # 2. Загрузка ref embeddings
    df_refs = pd.read_parquet(ROOT / "references_embeddings.parquet")

    # 3. Cosine similarity
    candidates = []
    for _, r in df_refs.iterrows():
        ref_emb = np.array(r["embedding"], dtype=np.float32)
        score = float(np.dot(vid_emb, ref_emb) / (
            np.linalg.norm(vid_emb) * np.linalg.norm(ref_emb) + 1e-8
        ))
        candidates.append({
            "subject_ref": r["subject_ref"],
            "score": round(score, 4),
        })

    candidates.sort(key=lambda x: -x["score"])
    top3 = candidates[:3]

    # 4. Данные лучшего
    best = top3[0] if top3 else None
    employee = None
    if best:
        emps = _load_employees()
        emp = next((e for e in emps if e["subject_ref"] == best["subject_ref"]), None)
        if emp:
            preview = _b64(REFS_DIR / f"{best['subject_ref']}.jpg")
            employee = {**emp, "preview": preview}

    # 5. Preview видео (из кэша)
    preview_path = ROOT / "video_previews" / f"{video_id}.jpg"
    video_preview = _b64(preview_path)

    # 6. Статус
    best_score = best["score"] if best else 0
    if best_score >= 0.31:
        status = "identified"
    elif best_score >= 0.20:
        status = "manual_review"
    else:
        status = "not_identified"

    # 7. Данные осмотра (по video_id)
    exam_data = None
    if (ROOT / "examinations.parquet").exists():
        df_exams = pd.read_parquet(ROOT / "examinations.parquet")
        ex_row = df_exams[df_exams["video_id"] == video_id]
        if not ex_row.empty:
            ex = ex_row.iloc[0]
            exam_data = {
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

    # 8. Ground truth для проверки
    ground_truth_correct = (best and best["subject_ref"] == vid_subj)

    return {
        "status": status,
        "exam_data": exam_data,
        "best_score": best_score,
        "threshold": 0.31,
        "video_preview": video_preview,
        "candidates": top3,
        "employee": employee,
        "quality_checks": [],
        "video_id": video_id,
        "ground_truth_correct": ground_truth_correct,
    }

@router.get("/videos")
async def list_videos_fast(_: dict = Depends(_require_auth)):
    """Быстрый список видео (из embeddings.parquet)."""
    if not (ROOT / "deidentified" / "embeddings.parquet").exists():
        return {"items": [], "total": 0}
    df = pd.read_parquet(ROOT / "deidentified" / "embeddings.parquet")
    df = df[df["embedding"].notna() & df["subject_ref"].notna()]
    items = [
        {"video_id": row["video_id"], "subject_ref": row["subject_ref"]}
        for _, row in df.iterrows()
    ]
    return {"items": items, "total": len(items)}

