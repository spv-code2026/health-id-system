"""V1-калибровка: FAR/FRR на парах видео.

Genuine pairs: одно и то же subject_ref, разные video_id
Impostor pairs: разные subject_ref
Строим ROC, выбираем threshold при заданном FAR.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
PARQUET = ROOT / "deidentified" / "embeddings.parquet"
OUT_JSON = ROOT / "deidentified" / "v1_calibration.json"

SEED = 42
MAX_PAIRS_PER_SUBJECT = 3000

random.seed(SEED)
np.random.seed(SEED)


def cosine(a, b) -> float:
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    na = np.linalg.norm(va)
    nb = np.linalg.norm(vb)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


def main():
    df = pd.read_parquet(PARQUET)
    print(f"Загружено видео: {len(df)}")

    df = df[df["embedding"].notna() & df["subject_ref"].notna()].copy()
    print(f"С embedding и subject_ref: {len(df)}")

    groups = {}
    for _, row in df.iterrows():
        s = row["subject_ref"]
        groups.setdefault(s, []).append(row["embedding"])

    subject_ids = sorted(groups.keys())
    print(f"Субъектов: {len(subject_ids)}")
    sizes = [len(v) for v in groups.values()]
    print(f"Видео на субъекта: min={min(sizes)}, max={max(sizes)}, median={int(np.median(sizes))}")

    # genuine pairs
    genuine_scores = []
    for s in subject_ids:
        embs = groups[s]
        if len(embs) < 2:
            continue
        n_pairs = min(len(embs) * (len(embs) - 1) // 2, MAX_PAIRS_PER_SUBJECT)
        seen = set()
        attempts = 0
        max_attempts = n_pairs * 3 + 100
        while len(seen) < n_pairs and attempts < max_attempts:
            i, j = random.sample(range(len(embs)), 2)
            key = (min(i, j), max(i, j))
            attempts += 1
            if key in seen:
                continue
            seen.add(key)
            genuine_scores.append(cosine(embs[i], embs[j]))

    # impostor pairs
    impostor_scores = []
    n_impostor = min(50000, len(genuine_scores) * 2)
    if len(subject_ids) >= 2:
        for _ in range(n_impostor):
            s1, s2 = random.sample(subject_ids, 2)
            e1 = random.choice(groups[s1])
            e2 = random.choice(groups[s2])
            impostor_scores.append(cosine(e1, e2))

    print(f"\nGenuine pairs:  {len(genuine_scores)}")
    print(f"Impostor pairs: {len(impostor_scores)}")

    g = np.array(genuine_scores)
    i = np.array(impostor_scores)

    print(f"\nGenuine scores:  mean={g.mean():.4f}  std={g.std():.4f}  min={g.min():.4f}  max={g.max():.4f}")
    if len(i):
        print(f"Impostor scores: mean={i.mean():.4f}  std={i.std():.4f}  min={i.min():.4f}  max={i.max():.4f}")

    # ROC
    thresholds = np.arange(0.20, 0.95, 0.01)
    results = []
    for thr in thresholds:
        frr = float((g < thr).mean())
        far = float((i >= thr).mean()) if len(i) else 0.0
        tar = 1.0 - frr
        results.append({
            "threshold": round(float(thr), 4),
            "far": round(far, 6),
            "frr": round(frr, 6),
            "tar": round(tar, 6),
        })

    def thr_at_far(target_far):
        best = None
        for r in results:
            if r["far"] <= target_far:
                if best is None or r["threshold"] < best["threshold"]:
                    best = r
        return best

    print("\n=== Пороги по FAR ===")
    for target in (1e-1, 1e-2, 1e-3, 1e-4):
        b = thr_at_far(target)
        if b:
            print(f"FAR<={target}: threshold={b['threshold']} FAR={b['far']} FRR={b['frr']} TAR={b['tar']}")

    eer = None
    min_diff = 1.0
    for r in results:
        diff = abs(r["far"] - r["frr"])
        if diff < min_diff:
            min_diff = diff
            eer = r

    if eer:
        print(f"\nEER threshold: {eer['threshold']}  FAR={eer['far']}  FRR={eer['frr']}")

    payload = {
        "n_genuine_pairs": len(genuine_scores),
        "n_impostor_pairs": len(impostor_scores),
        "n_subjects": len(subject_ids),
        "n_videos": len(df),
        "genuine": {
            "mean": float(g.mean()), "std": float(g.std()),
            "min": float(g.min()), "max": float(g.max()),
        },
        "impostor": {
            "mean": float(i.mean()) if len(i) else None,
            "std": float(i.std()) if len(i) else None,
            "min": float(i.min()) if len(i) else None,
            "max": float(i.max()) if len(i) else None,
        },
        "roc": results,
        "eer": eer,
        "thresholds": {
            f"far_{t}": thr_at_far(t) for t in (1e-1, 1e-2, 1e-3, 1e-4)
        },
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"\nСохранено: {OUT_JSON}")


if __name__ == "__main__":
    main()
