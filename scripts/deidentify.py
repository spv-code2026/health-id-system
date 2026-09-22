"""Деперсонализация выгрузки Медсервис ПМО.

1. Читает JSON из unpacked/objects/
2. Табельный номер -> HMAC-SHA256 (keyed) -> subject_ref
3. Оставляет только medical + timestamps
4. Убирает ФИО, дату рождения, организацию, медика, page_url
5. Пишет в deidentified/events/{object_id}.json

Ключ HMAC в .hmac_key (chmod 600), маппинг в mapping.csv (chmod 600).
Логи: только счётчики. Никаких ПДн.
"""
import hmac
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
SRC = ROOT / "unpacked" / "objects" / "objects_json"
DST = ROOT / "deidentified" / "events"
KEY_FILE = ROOT / ".hmac_key"
MAPPING_FILE = ROOT / "mapping.csv"

FIELD_MAP = {
    "Артериальное систолическое давление": ("blood_pressure_systolic", "mmHg"),
    "Артериальное диастолическое давление": ("blood_pressure_diastolic", "mmHg"),
    "Пульс": ("heart_rate", "bpm"),
    "Температура": ("temperature", "celsius"),
}

def get_or_create_key() -> bytes:
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes()
    key = os.urandom(32)
    KEY_FILE.write_bytes(key)
    os.chmod(KEY_FILE, 0o600)
    return key

def pseudonymize(key: bytes, value: str) -> str:
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()[:32]

import re

# Маркеры "нет данных", которые встречаются в медсистемах
SENTINEL_VALUES = {
    -2147483648,   # INT32_MIN
    -2147483647,
    -2147483649,
    -9223372036854775808,  # INT64_MIN
    -999,
    -9999,
    -1,            # часто "нет данных" для физиологических показателей
    0,             # не бывает для пульса/давления/температуры
}

def parse_float(s):
    """Достаёт первое число из строки вида '82 (, норма: 54 - 96)'.

    Отсеивает сентинельные значения (INT32_MIN и др.) как отсутствие данных.
    """
    if s is None:
        return None
    s = str(s).strip()
    if not s or s.lower() in ("-", "—", "нет", "n/a"):
        return None
    # Первое число (целое или десятичное)
    m = re.search(r"-?\d+(?:[.,]\d+)?", s)
    if not m:
        return None
    try:
        value = float(m.group(0).replace(",", "."))
    except ValueError:
        return None
    if value in SENTINEL_VALUES:
        return None
    return value

RU_MONTHS = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4,
    "мая": 5, "июня": 6, "июля": 7, "августа": 8,
    "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
    "январь": 1, "февраль": 2, "март": 3, "апрель": 4,
    "май": 5, "июнь": 6, "июль": 7, "август": 8,
    "сентябрь": 9, "октябрь": 10, "ноябрь": 11, "декабрь": 12,
}

def parse_dt(date_s, time_s):
    """Парсит '25 марта 2025' + '09:25:22' -> ISO-8601 UTC."""
    if not date_s:
        return None
    date_s = str(date_s).strip()

    # Формат 1: 25.03.2025
    d = None
    try:
        d = datetime.strptime(date_s, "%d.%m.%Y")
    except ValueError:
        pass

    # Формат 2: 25 марта 2025
    if d is None:
        m = re.match(r"(\d{1,2})\s+([А-Яа-яЁё]+)\s+(\d{4})", date_s)
        if m:
            day = int(m.group(1))
            month = RU_MONTHS.get(m.group(2).lower())
            year = int(m.group(3))
            if month:
                d = datetime(year, month, day)

    if d is None:
        return None

    if time_s:
        try:
            t = datetime.strptime(str(time_s).strip(), "%H:%M:%S").time()
            d = d.replace(hour=t.hour, minute=t.minute, second=t.second)
        except ValueError:
            pass

    return d.replace(tzinfo=timezone.utc).isoformat()

def process_one(path: Path, key: bytes, mapping_writer):
    with path.open(encoding="utf-8") as f:
        raw = json.load(f)

    meta = raw.get("metadata") or {}
    object_id = raw.get("object_id")
    if not object_id or not meta:
        return None

    tabelny = meta.get("Табельный номер")
    if not tabelny:
        return None

    subject_ref = pseudonymize(key, str(tabelny))
    mapping_writer(subject_ref, str(tabelny))

    event_ts = parse_dt(meta.get("Дата осмотра", ""), meta.get("Время начала осмотра", ""))
    if event_ts is None:
        return None

    measurements = []
    for ru_name, (en_name, unit) in FIELD_MAP.items():
        val = parse_float(meta.get(ru_name))
        if val is None:
            continue
        measurements.append({
            "name": en_name,
            "value": val,
            "unit": unit,
            "protocol_version": "medservice_pmo_v1",
            "measured_at": event_ts,
            "quality": {"confidence": 0.9, "artifact_ratio": 0.05},
        })

    if not measurements:
        return None

    # Детерминированный UUID из object_id
    NS = uuid.UUID("6f4b9d2e-8b1a-4d3c-9e5f-2a1b8c7d6e5f")
    event_id = str(uuid.uuid5(NS, f"event:{object_id}"))
    transmission_id = str(uuid.uuid5(NS, f"transmission:{object_id}"))

    return object_id, {
        "event_id": event_id,
        "event_type": "periodic_medical_examination",
        "subject_ref": subject_ref,
        "event_timestamp": event_ts,
        "source": {
            "system": "Медсервис ПМО",
            "transmission_id": transmission_id,
            "schema_version": "1.0",
        },
        "measurements": measurements,
    }

def main():
    key = get_or_create_key()
    DST.mkdir(parents=True, exist_ok=True)

    mode = "a" if MAPPING_FILE.exists() else "w"
    processed = skipped = 0

    with MAPPING_FILE.open(mode, encoding="utf-8") as mf:
        if mode == "w":
            mf.write("subject_ref,tabelny_nomer\n")

        def writer(sr, tb):
            mf.write(f"{sr},{tb}\n")

        for p in sorted(SRC.glob("*.json")):
            try:
                result = process_one(p, key, writer)
            except Exception:
                skipped += 1
                continue
            if result is None:
                skipped += 1
                continue
            object_id, event = result
            out = DST / f"{object_id}.json"
            out.write_text(json.dumps(event, ensure_ascii=False, indent=2), encoding="utf-8")
            processed += 1

    os.chmod(MAPPING_FILE, 0o600)
    print(f"processed: {processed}")
    print(f"skipped:   {skipped}")
    print(f"mapping:   {MAPPING_FILE}")

if __name__ == "__main__":
    main()
