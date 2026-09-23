"""V3 Operational validation на реальных видео (UKZ-17).

Собирает слайсы: device_class, resolution, overall_quality, reason_codes,
latency, not_evaluable rate, retry candidates.
"""
from __future__ import annotations

import json
import statistics
import time
from collections import Counter
from pathlib import Path

import pandas as pd

from app.contours.identity.face_matcher import FaceMatcher

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
VIDEOS = ROOT / "unpacked" / "videos" / "videos"
OUT = ROOT / "deidentified" / "v3_operational.json"

SAMPLE_SIZE = 30


def main():
    files = sorted(VIDEOS.glob("*.mp4"))[:SAMPLE_SIZE]
    print(f"Анализируем {len(files)} видео...")

    m = FaceMatcher()
    rows = []
    t_start = time.time()

    for i, p in enumerate(files, 1):
        t0 = time.time()
        try:
            r = m.analyze_video(p)
        except Exception as e:
            print(f"[{i}/{len(files)}] ERR {p.name}: {type(e).__name__}")
            continue
        elapsed = time.time() - t0

        # Извлекаем метрики
        checks = {c.name: c for c in r.quality_checks}
        rows.append({
            "video_id": p.name,
            "duration_s": round(elapsed, 2),
            "overall_quality": r.overall_quality,
            "reason_codes": ",".join(r.reason_codes),
            "total_frames": r.total_frames,
            "sampled_frames": r.sampled_frames,
            "faces_detected": r.faces_detected,
            "multiple_faces_frames": r.multiple_faces_frames,
            "lost_track_frames": r.lost_track_frames,
            "resolution": checks.get("resolution").value if checks.get("resolution") else None,
            "face_presence": checks.get("face_presence").value if checks.get("face_presence") else None,
            "head_pose": checks.get("head_pose").value if checks.get("head_pose") else None,
            "lighting": checks.get("lighting").value if checks.get("lighting") else None,
            "occlusion": checks.get("occlusion").value if checks.get("occlusion") else None,
            "blur": checks.get("blur").value if checks.get("blur") else None,
            "multiple_faces_rate": checks.get("multiple_faces").value if checks.get("multiple_faces") else None,
            "lost_track_rate": checks.get("lost_track").value if checks.get("lost_track") else None,
            "has_embedding": r.embedding is not None,
        })

        if i % 20 == 0:
            print(f"[{i}/{len(files)}] elapsed {time.time()-t_start:.0f}s")

    df = pd.DataFrame(rows)

    # --- Аналитика ---
    def _to_py(o):
        """Рекурсивно конвертирует numpy-типы в python-типы."""
        import numpy as np
        if isinstance(o, dict):
            return {k: _to_py(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_to_py(v) for v in o]
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return o

    summary = {
        "sample_size": len(df),
        "total_time_s": round(time.time() - t_start, 2),
        "quality_distribution": {k: int(v) for k, v in df["overall_quality"].value_counts().items()},
        "reason_codes_distribution": {
            k: int(v) for k, v in Counter(
                ",".join(df["reason_codes"].fillna("").tolist()).split(",")
            ).most_common()
        },
        "latency_s": {
            "p50": round(float(df["duration_s"].median()), 2),
            "p95": round(float(df["duration_s"].quantile(0.95)), 2),
            "p99": round(float(df["duration_s"].quantile(0.99)), 2),
            "mean": round(float(df["duration_s"].mean()), 2),
        },
        "face_presence": {
            "mean": round(float(df["face_presence"].mean()), 4),
            "median": round(float(df["face_presence"].median()), 4),
            "min": round(float(df["face_presence"].min()), 4),
        },
        "head_pose": {
            "mean": round(float(df["head_pose"].mean()), 2),
            "p95": round(float(df["head_pose"].quantile(0.95)), 2),
        },
        "lighting": {
            "mean": round(float(df["lighting"].mean()), 1),
            "min": round(float(df["lighting"].min()), 1),
            "max": round(float(df["lighting"].max()), 1),
        },
        "multiple_faces_rate": {
            "mean": round(float(df["multiple_faces_rate"].mean()), 4),
            "p95": round(float(df["multiple_faces_rate"].quantile(0.95)), 4),
        },
        "not_evaluable_rate": round(
            float((df["overall_quality"] == "not_evaluable").mean()), 4
        ),
        "pass_rate": round(
            float((df["overall_quality"] == "pass").mean()), 4
        ),
        "pass_with_warnings_rate": round(
            float((df["overall_quality"] == "pass_with_warnings").mean()), 4
        ),
        "fail_rate": round(
            float((df["overall_quality"] == "fail").mean()), 4
        ),
        "embedding_rate": round(float(df["has_embedding"].mean()), 4),
    }

    summary = _to_py(summary)
    print("\n=== V3 Summary ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    df.to_parquet(OUT.parent / "v3_raw.parquet", index=False)

    print(f"\nSaved: {OUT}")
    print(f"Raw:   {OUT.parent / 'v3_raw.parquet'}")


if __name__ == "__main__":
    main()
