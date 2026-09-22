"""Пакетное извлечение face embeddings из всех видео.

Работает с object_id (первое число в имени файла), не логирует ПДн.
Инкрементально: пропускает уже обработанные video_id.
TEST_LIMIT=N — обработать только N видео (для теста).
"""
import json
import os
import re
import time
from pathlib import Path

import pandas as pd

from app.contours.identity.face_matcher import FaceMatcher

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
VIDEOS = ROOT / "unpacked" / "videos" / "videos"
DEID = ROOT / "deidentified" / "events"
OUT = ROOT / "deidentified" / "embeddings.parquet"
INDEX = ROOT / "deidentified" / "video_index.json"

FILENAME_RE = re.compile(r"^(\d+)_")
SAVE_EVERY = 20
TEST_LIMIT = int(os.environ.get("TEST_LIMIT", "0"))


def build_video_index() -> dict:
    oid_to_subj = {}
    for p in DEID.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            oid_to_subj[p.stem] = d["subject_ref"]
        except Exception:
            continue

    index = {}
    for p in VIDEOS.glob("*.mp4"):
        m = FILENAME_RE.match(p.name)
        if not m:
            continue
        oid = m.group(1)
        index[p.name] = {"object_id": oid, "subject_ref": oid_to_subj.get(oid)}
    return index


def main():
    print("Строим индекс видео...")
    index = build_video_index()
    print(f"Видео в индексе: {len(index)}")
    indexed_subj = sum(1 for v in index.values() if v["subject_ref"])
    print(f"Видео с известным subject_ref: {indexed_subj}")

    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")

    done = set()
    if OUT.exists():
        df_old = pd.read_parquet(OUT)
        done = set(df_old["video_id"].tolist())
        print(f"Уже обработано: {len(done)}")

    todo = [name for name in sorted(index.keys()) if name not in done]
    if TEST_LIMIT > 0:
        todo = todo[:TEST_LIMIT]
        print(f"TEST_LIMIT={TEST_LIMIT} — обрабатываем {len(todo)} видео")
    else:
        print(f"К обработке: {len(todo)}")

    if not todo:
        print("Нечего делать.")
        return

    print("\nЗагрузка FaceMatcher...")
    matcher = FaceMatcher()

    rows = []
    t_start = time.time()

    for i, name in enumerate(todo, 1):
        info = index[name]
        path = VIDEOS / name
        try:
            res = matcher.analyze_video(path)
        except Exception as e:
            print(f"[{i}/{len(todo)}] ERR {name}: {type(e).__name__}")
            continue

        rows.append({
            "video_id": name,
            "object_id": info["object_id"],
            "subject_ref": info["subject_ref"],
            "total_frames": res.total_frames,
            "sampled_frames": res.sampled_frames,
            "faces_detected": res.faces_detected,
            "overall_quality": res.overall_quality,
            "reason_codes": ",".join(res.reason_codes),
            "embedding": res.embedding,
        })

        if i % SAVE_EVERY == 0 or i == len(todo):
            elapsed = time.time() - t_start
            eta = elapsed / i * (len(todo) - i)
            print(f"[{i}/{len(todo)}] {elapsed:.0f}s прошло, ETA {eta:.0f}s")
            df_new = pd.DataFrame(rows)
            if OUT.exists():
                df_old = pd.read_parquet(OUT)
                df_all = pd.concat([df_old, df_new], ignore_index=True)
                df_all = df_all.drop_duplicates(subset=["video_id"], keep="last")
            else:
                df_all = df_new
            df_all.to_parquet(OUT, index=False)

    print(f"\nГотово. Обработано в сессии: {len(rows)}")
    print(f"Сохранено в: {OUT}")


if __name__ == "__main__":
    main()
