"""Генерирует эталоны — полный кадр с лицом."""
import json
from pathlib import Path
import cv2
import pandas as pd
from app.contours.identity.face_matcher import FaceMatcher

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
PARQUET = ROOT / "deidentified" / "embeddings.parquet"
VIDEOS = ROOT / "unpacked" / "videos" / "videos"
OUT = ROOT / "references"

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.jpg"):
        f.unlink()

    df = pd.read_parquet(PARQUET)
    df = df[df["embedding"].notna() & df["subject_ref"].notna()]
    by_subject = df.groupby("subject_ref").first().reset_index()
    print(f"Субъектов: {len(by_subject)}")

    m = FaceMatcher()
    manifest = {}

    for i, row in by_subject.iterrows():
        sid = row["subject_ref"]
        vid_id = row["video_id"]
        path = VIDEOS / vid_id
        if not path.exists():
            print(f"[{i+1}] SKIP {sid[:8]}")
            continue

        cap = cv2.VideoCapture(str(path))
        saved = False
        for frame_no in range(500):
            ret, frame = cap.read()
            if not ret:
                break
            if frame_no % 5 != 0:
                continue
            faces = m._app.get(frame)
            if faces:
                face = max(faces, key=lambda f: (f.bbox[2]-f.bbox[0])*(f.bbox[3]-f.bbox[1]))
                bw = face.bbox[2] - face.bbox[0]
                bh = face.bbox[3] - face.bbox[1]
                if bw < 80 or bh < 80:
                    continue
                out_path = OUT / f"{sid}.jpg"
                cv2.imwrite(str(out_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
                manifest[sid] = {
                    "subject_ref": sid, "video_id": vid_id,
                    "filename": f"{sid}.jpg",
                    "bbox_size": f"{int(bw)}x{int(bh)}",
                    "frame_no": frame_no,
                }
                saved = True
                break
        cap.release()
        status = f"OK ({manifest[sid]['bbox_size']})" if saved else "no face"
        print(f"[{i+1}/{len(by_subject)}] {sid[:8]}: {status}")

    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"\nСгенерировано: {len(manifest)}")

if __name__ == "__main__":
    main()
