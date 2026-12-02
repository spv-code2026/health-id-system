"""Биометрический бенчмарк по реальному датасету (FAR / FRR / EER / Stage 1 / PAD / latency)."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import settings
from app.contours.identity.pipeline import execute_1to1_pipeline


def _compute_eer(genuine_scores: list[float], impostor_scores: list[float]) -> dict[str, float | None]:
    if not genuine_scores or not impostor_scores:
        return {"eer": None, "eer_threshold": None}
    best_diff = 1e9
    best_eer = 1.0
    best_th = 0.31
    for th in np.linspace(0.0, 0.9, 181):
        far = sum(1 for s in impostor_scores if s >= th) / len(impostor_scores)
        frr = sum(1 for s in genuine_scores if s < th) / len(genuine_scores)
        diff = abs(far - frr)
        if diff < best_diff:
            best_diff = diff
            best_eer = 0.5 * (far + frr)
            best_th = float(th)
    return {"eer": round(float(best_eer), 4), "eer_threshold": round(best_th, 3)}


def _make_static_spoof_video(src_video: Path, out_mp4: Path, frames: int = 24) -> bool:
    cap = cv2.VideoCapture(str(src_video))
    if not cap.isOpened():
        return False
    n_fr = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 30
    cap.set(cv2.CAP_PROP_POS_FRAMES, n_fr // 2)
    ok, frame = cap.read()
    if not ok or frame is None:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        return False
    h, w = frame.shape[:2]
    writer = cv2.VideoWriter(str(out_mp4), cv2.VideoWriter_fourcc(*"mp4v"), 15.0, (w, h))
    if not writer.isOpened():
        return False
    try:
        for _ in range(frames):
            writer.write(frame)
    finally:
        writer.release()
    return out_mp4.exists()


def main() -> None:
    parser = argparse.ArgumentParser(description="Dataset biometric benchmark")
    parser.add_argument("--dataset", type=Path, default=settings.datasets_dir)
    parser.add_argument("--limit", type=int, default=0, help="Max subjects (0 = all)")
    parser.add_argument("--spoof-samples", type=int, default=3, help="Static photo spoof checks")
    parser.add_argument("--out", type=Path, default=Path("reports/benchmark_latest.json"))
    args = parser.parse_args()

    manifest_path = args.dataset / "references" / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    refs_by_name = {
        p.name: p
        for p in (args.dataset / "references").rglob("*")
        if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    }
    vids_by_name = {p.name: p for p in (args.dataset / "unpacked").rglob("*.mp4")}
    pairs = [
        (sid, refs_by_name[info["filename"]], vids_by_name[info["video_id"]])
        for sid, info in manifest.items()
        if info.get("filename") in refs_by_name and info.get("video_id") in vids_by_name
    ]
    pairs.sort(key=lambda x: x[0])
    if args.limit > 0:
        pairs = pairs[: args.limit]
    if len(pairs) < 2:
        raise SystemExit("Need at least 2 valid pairs for genuine + impostor benchmark")

    genuine_scores: list[float] = []
    impostor_scores: list[float] = []
    latencies: list[float] = []
    genuine_verified = 0
    genuine_s1_pass = 0
    genuine_pad_pass = 0
    impostor_false_accept = 0
    impostor_s1_fail = 0
    details: list[dict] = []

    print(f"Running benchmark on {len(pairs)} genuine + {len(pairs)} impostor pairs...")
    t_all = time.perf_counter()

    for idx, (sid, ref_p, vid_p) in enumerate(pairs):
        res = execute_1to1_pipeline(vid_p, ref_p)
        sc = float(res["match_score"] or 0.0)
        genuine_scores.append(sc)
        latencies.append(float(res["latency_s"]))
        if res["status"] == "verified":
            genuine_verified += 1
        gm_st = (res.get("geometry_match") or {}).get("status")
        if gm_st == "pass":
            genuine_s1_pass += 1
        if (res.get("liveness") or {}).get("status") == "pass":
            genuine_pad_pass += 1

        imp_sid, _, imp_vid = pairs[(idx + 1) % len(pairs)]
        imp = execute_1to1_pipeline(imp_vid, ref_p)
        isc = float(imp["match_score"] or 0.0)
        impostor_scores.append(isc)
        latencies.append(float(imp["latency_s"]))
        if imp["status"] == "verified":
            impostor_false_accept += 1
        if (imp.get("geometry_match") or {}).get("status") == "fail":
            impostor_s1_fail += 1

        details.append({
            "subject_ref": sid,
            "genuine_status": res["status"],
            "genuine_score": sc,
            "genuine_stage1": gm_st,
            "impostor_video_subject": imp_sid,
            "impostor_status": imp["status"],
            "impostor_score": isc,
            "impostor_stage1": (imp.get("geometry_match") or {}).get("status"),
        })

    spoof_tested = 0
    spoof_blocked = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        for idx in range(min(args.spoof_samples, len(pairs))):
            sid, ref_p, vid_p = pairs[idx]
            spoof_mp4 = Path(tmpdir) / f"spoof_{idx}.mp4"
            if _make_static_spoof_video(vid_p, spoof_mp4):
                spoof_tested += 1
                s_res = execute_1to1_pipeline(spoof_mp4, ref_p)
                if s_res["status"] != "verified" and (s_res.get("liveness") or {}).get("status") == "fail":
                    spoof_blocked += 1

    eer_info = _compute_eer(genuine_scores, impostor_scores)
    n = len(pairs)
    report = {
        "subjects_tested": n,
        "tar": round(genuine_verified / n, 4),
        "frr": round(1.0 - (genuine_verified / n), 4),
        "far": round(impostor_false_accept / n, 4),
        "eer": eer_info["eer"],
        "eer_threshold": eer_info["eer_threshold"],
        "stage1_genuine_pass_rate": round(genuine_s1_pass / n, 4),
        "stage1_impostor_fail_rate": round(impostor_s1_fail / n, 4),
        "pad_genuine_pass_rate": round(genuine_pad_pass / n, 4),
        "spoof_static_photo_tested": spoof_tested,
        "spoof_static_photo_blocked": spoof_blocked,
        "latency_p50_s": round(float(np.percentile(latencies, 50)), 3),
        "latency_p95_s": round(float(np.percentile(latencies, 95)), 3),
        "elapsed_total_s": round(time.perf_counter() - t_all, 2),
        "details": details,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k: v for k, v in report.items() if k != "details"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
