"""Upload-based + demo verify endpoints для UI."""
from __future__ import annotations

import base64
import random
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile

from app.contours.identity.face_matcher import FaceMatcher
from app.contours.identity.router import DecisionRouter, RouterInput
from app.security.jwt_auth import verify_token

router = APIRouter(prefix="/api/v1/ui/verify", tags=["ui-verify"])

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
VIDEOS = ROOT / "unpacked" / "videos" / "videos"
PARQUET = ROOT / "deidentified" / "embeddings.parquet"
REFS_DIR = ROOT / "references"
REFS_MANIFEST = REFS_DIR / "manifest.json"


def _require_auth(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    payload = verify_token(authorization.removeprefix("Bearer ").strip())
    if payload is None:
        raise HTTPException(status_code=401, detail="invalid token")
    return payload


_matcher: FaceMatcher | None = None


def get_matcher() -> FaceMatcher:
    global _matcher
    if _matcher is None:
        _matcher = FaceMatcher()
    return _matcher


def _encode_jpeg(frame: np.ndarray) -> str:
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        return ""
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _read_image_base64(path: Path) -> str | None:
    if not path.exists():
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def _extract_frame_base64(video_path: Path) -> str | None:
    m = get_matcher()
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    for _ in range(60):
        ret, frame = cap.read()
        if not ret:
            break
        faces = m._app.get(frame)
        if faces:
            cap.release()
            return _encode_jpeg(frame)
    cap.release()
    return None


# =================== УЖЕ СУЩЕСТВУЮЩИЕ ===================

@router.post("/upload")
async def verify_upload(
    reference: UploadFile = File(...),
    video: UploadFile = File(...),
    _: dict = Depends(_require_auth),
):
    ref_suffix = Path(reference.filename or "ref.jpg").suffix or ".jpg"
    vid_suffix = Path(video.filename or "vid.mp4").suffix or ".mp4"

    with tempfile.NamedTemporaryFile(suffix=ref_suffix, delete=False) as f_ref:
        f_ref.write(await reference.read())
        ref_path = f_ref.name
    with tempfile.NamedTemporaryFile(suffix=vid_suffix, delete=False) as f_vid:
        f_vid.write(await video.read())
        vid_path = f_vid.name

    try:
        m = get_matcher()
        ref_res = m.analyze_image(ref_path)
        if ref_res.embedding is None:
            raise HTTPException(422, f"Reference не пригоден: {ref_res.reason_codes}")

        vid_res = m.analyze_video(vid_path)

        if vid_res.embedding is None:
            router_ = DecisionRouter()
            routed = router_.route(RouterInput(
                quality_checks=[c.to_dict() for c in vid_res.quality_checks],
                match_score=None, pad_status="not_evaluable", no_face=True,
            ))
            return {
                "status": routed.status,
                "reason_codes": routed.reason_codes,
                "match_score": None,
                "quality_checks": [c.to_dict() for c in vid_res.quality_checks],
                "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
                "reference_preview": None,
                "video_preview": None,
                "algorithm_version": f"face_{m.model_name}_v1",
            }

        score = m.cosine_similarity(vid_res.embedding, ref_res.embedding)
        routed = DecisionRouter().route(RouterInput(
            quality_checks=[c.to_dict() for c in vid_res.quality_checks],
            match_score=score, pad_status="not_evaluable",
        ))

        return {
            "status": routed.status,
            "reason_codes": routed.reason_codes,
            "match_score": round(score, 4),
            "threshold": 0.31,
            "decision": (
                "verification_pass" if score >= 0.31
                else "manual_review" if score >= 0.20 else "fail"
            ),
            "quality_checks": [c.to_dict() for c in vid_res.quality_checks],
            "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
            "reference_preview": _read_image_base64(Path(ref_path)) or "",
            "video_preview": _extract_frame_base64(Path(vid_path)) or "",
            "algorithm_version": f"face_{m.model_name}_v1",
        }
    finally:
        Path(ref_path).unlink(missing_ok=True)
        Path(vid_path).unlink(missing_ok=True)


# =================== АРХИВ ЭТАЛОНОВ ===================

@router.get("/references")
async def list_references(_: dict = Depends(_require_auth)):
    """Список эталонных фото (кадры из видео по субъектам)."""
    if not REFS_MANIFEST.exists():
        return {"items": [], "note": "Сначала запустите generate_references.py"}

    manifest = pd.read_json(REFS_MANIFEST, typ="series").to_dict()  # type: ignore
    import json as _json
    manifest = _json.loads(REFS_MANIFEST.read_text())

    items = []
    for sid, info in manifest.items():
        img_path = REFS_DIR / info["filename"]
        img_b64 = _read_image_base64(img_path)
        if img_b64:
            items.append({
                "subject_ref": sid,
                "video_id": info["video_id"],
                "preview": img_b64,
            })

    return {"items": items, "total": len(items)}


# =================== АРХИВ ВИДЕО ===================

@router.get("/videos")
async def list_videos(_: dict = Depends(_require_auth)):
    """Список видео, сгруппированных по субъектам (без preview)."""
    if not PARQUET.exists():
        return {"items": []}

    df = pd.read_parquet(PARQUET)
    df = df[df["embedding"].notna() & df["subject_ref"].notna()]

    # Возьмём до 50 видео на субъекта для UI (не всё 2199)
    items = []
    for sid, group in df.groupby("subject_ref"):
        vids = group["video_id"].tolist()[:20]  # ограничим
        for v in vids:
            items.append({
                "subject_ref": sid,
                "video_id": v,
                "exists": (VIDEOS / v).exists(),
            })

    items.sort(key=lambda x: x["subject_ref"])
    return {"items": items, "total": len(items)}


# =================== СРАВНЕНИЕ ИЗ АРХИВА ===================

@router.post("/compare-archive")
async def compare_archive(body: dict, _: dict = Depends(_require_auth)):
    """Сравнение эталона из архива с видео из архива.

    body: {subject_ref: str, video_id: str}
    """
    if not PARQUET.exists():
        raise HTTPException(404, "dataset not found")

    subject_ref = body["subject_ref"]
    video_id = body["video_id"]

    # Эталон
    ref_path = REFS_DIR / f"{subject_ref}.jpg"
    if not ref_path.exists():
        raise HTTPException(404, f"reference {subject_ref} not found")

    # Видео
    vid_path = VIDEOS / video_id
    if not vid_path.exists():
        raise HTTPException(404, f"video {video_id} not found")

    m = get_matcher()
    ref_res = m.analyze_image(str(ref_path))
    if ref_res.embedding is None:
        raise HTTPException(422, "reference has no face")

    vid_res = m.analyze_video(str(vid_path))

    if vid_res.embedding is None:
        return {
            "status": "not_evaluable",
            "reason_codes": ["no_face"],
            "match_score": None,
            "reference_preview": _read_image_base64(ref_path),
            "video_preview": _extract_frame_base64(vid_path),
            "quality_checks": [c.to_dict() for c in vid_res.quality_checks],
            "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
        }

    score = m.cosine_similarity(vid_res.embedding, ref_res.embedding)
    routed = DecisionRouter().route(RouterInput(
        quality_checks=[c.to_dict() for c in vid_res.quality_checks],
        match_score=score, pad_status="not_evaluable",
    ))

    # Ground truth: если video_id из того же subject → genuine
    df = pd.read_parquet(PARQUET)
    row = df[df["video_id"] == video_id]
    is_same = bool(not row.empty and row.iloc[0]["subject_ref"] == subject_ref)

    return {
        "status": routed.status,
        "reason_codes": routed.reason_codes,
        "match_score": round(score, 4),
        "threshold": 0.31,
        "decision": (
            "verification_pass" if score >= 0.31
            else "manual_review" if score >= 0.20 else "fail"
        ),
        "quality_checks": [c.to_dict() for c in vid_res.quality_checks],
        "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
        "reference_preview": _read_image_base64(ref_path),
        "video_preview": _extract_frame_base64(vid_path),
        "ground_truth": "genuine" if is_same else "impostor",
        "correct": (
            (is_same and score >= 0.31) or (not is_same and score < 0.31)
        ),
        "algorithm_version": f"face_{m.model_name}_v1",
    }
