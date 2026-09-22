"""Проверка: в deidentified/events/ нет ПДн."""
import json
from pathlib import Path

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
DST = ROOT / "deidentified" / "events"

FORBIDDEN = [
    "Фамилия", "Имя", "Отчество", "Дата рождения",
    "Табельный номер", "Организация", "Медик", "Терминал",
    "page_url", "video_links_found", "Жалобы",
]

def main():
    bad = []
    total = 0
    for p in DST.glob("*.json"):
        total += 1
        text = p.read_text(encoding="utf-8")
        for f in FORBIDDEN:
            if f in text:
                bad.append((p.name, f))
    if bad:
        print(f"НАЙДЕНЫ ПДн в {len(bad)} файлах:")
        for name, f in bad[:10]:
            print(f"  {name}: {f}")
        return False
    print(f"OK: {total} файлов, ПДн не найдены")
    return True

if __name__ == "__main__":
    main()
