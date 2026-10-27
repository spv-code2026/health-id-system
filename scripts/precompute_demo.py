"""Предвычисление embeddings эталонов + preview кадров для демо."""
import base64
import json
from pathlib import Path

import cv2
import pandas as pd

from app.contours.identity.face_matcher import FaceMatcher

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
REFS_DIR = ROOT / "references"
VIDEOS_DIR = ROOT / "unpacked" / "videos" / "videos"
PARQUET = ROOT / "deidentified" / "embeddings.parquet"
OUT_REFS = ROOT / "references_embeddings.parquet"
OUT_PREVIEWS = ROOT / "video_previews"
OUT_PREVIEWS.mkdir(parents=True, exist_ok=True)


def main():
    m = FaceMatcher()

    # 1. Embeddings эталонов
    print("=== Embeddings эталонов ===")
    ref_rows = []
    for f in sorted(REFS_DIR.glob("*.jpg")):
        res = m.analyze_image(str(f))
        if res.embedding is None:
            print(f"  ❌ {f.stem[:8]} — нет лица")
            continue
        ref_rows.append({
            "subject_ref": f.stem,
            "embedding": res.embedding,
        })
        print(f"  ✅ {f.stem[:8]}")

    df_refs = pd.DataFrame(ref_rows)
    df_refs.to_parquet(OUT_REFS, index=False)
    print(f"\nСохранено: {OUT_REFS} ({len(df_refs)} эталонов)")

    # 2. Preview-кадры для всех видео
    print("\n=== Preview кадры (2-3 мин) ===")
    df_videos = pd.read_parquet(PARQUET)
    df_videos = df_videos[df_videos["embedding"].notna() & df_videos["subject_ref"].notna()]
    total = len(df_videos)
    print(f"Всего видео: {total}")

    saved = skipped = 0
    for i, (_, row) in enumerate(df_videos.iterrows(), 1):
        vid_id = row["video_id"]
        out_path = OUT_PREVIEWS / f"{vid_id}.jpg"

        if out_path.exists():
            skipped += 1
            if i % 200 == 0:
                print(f"[{i}/{total}] (уже есть: {skipped})")
            continue

        path = VIDEOS_DIR / vid_id
        if not path.exists():
            continue

        cap = cv2.VideoCapture(str(path))
        found = False
        for frame_no in range(100):
            ret, frame = cap.read()
            if not ret:
                break
            if frame_no % 5 != 0:
                continue
            faces = m._app.get(frame)
            if faces:
                f = max(faces, key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]))
                x1, y1, x2, y2 = [int(v) for v in f.bbox]
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 255), 3)
                if f.kps is not None:
                    for kp in f.kps:
                        cv2.circle(frame, (int(kp[0]), int(kp[1])), 5, (0, 255, 128), -1)
                cv2.imwrite(str(out_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                saved += 1
                found = True
                break
        cap.release()
        if not found:
            print(f"  ⚠ {vid_id} — нет лица")
        if i % 200 == 0:
            print(f"[{i}/{total}] saved={saved}, cached={skipped}")

    print(f"\nГотово: {saved} новых, {skipped} уже было")


if __name__ == "__main__":
    main()
