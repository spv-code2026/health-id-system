"""Build employee index."""
import json, re
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
JSON_DIR = ROOT / "unpacked" / "objects" / "objects_json"
VIDEOS_DIR = ROOT / "unpacked" / "videos" / "videos"
REFS_DIR = ROOT / "references"
MAPPING = ROOT / "mapping.csv"

RU_MONTHS = {"января":1,"февраля":2,"марта":3,"апреля":4,"мая":5,"июня":6,"июля":7,"августа":8,"сентября":9,"октября":10,"ноября":11,"декабря":12,"январь":1,"февраль":2,"март":3,"апрель":4,"май":5,"июнь":6,"июль":7,"август":8,"сентябрь":9,"октябрь":10,"ноябрь":11,"декабрь":12}
SENTINEL = {-2147483648,-2147483647,-999,-9999,-1,0}

def parse_float(s):
    if s is None: return None
    s = str(s).strip()
    if not s or s.lower() in ("-","—","нет","n/a"): return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", s)
    if not m: return None
    try: v = float(m.group(0).replace(",","."))
    except: return None
    return None if v in SENTINEL else v

def parse_date(ds, ts=""):
    if not ds: return None
    ds = str(ds).strip()
    d = None
    try: d = datetime.strptime(ds, "%d.%m.%Y")
    except: pass
    if d is None:
        m = re.match(r"(\d{1,2})\s+([А-Яа-яЁё]+)\s+(\d{4})", ds)
        if m:
            day=int(m.group(1)); mon=RU_MONTHS.get(m.group(2).lower()); yr=int(m.group(3))
            if mon: d = datetime(yr,mon,day)
    if d is None: return None
    if ts:
        try:
            t = datetime.strptime(str(ts).strip(),"%H:%M:%S").time()
            d = d.replace(hour=t.hour,minute=t.minute,second=t.second)
        except: pass
    return d.replace(tzinfo=timezone.utc).isoformat()

def main():
    tabel_to_subj = {}
    if MAPPING.exists():
        with MAPPING.open() as f:
            next(f,None)
            for line in f:
                p = line.strip().split(",")
                if len(p)>=2: tabel_to_subj[p[1]] = p[0]
    print(f"Mapping: {len(tabel_to_subj)}")

    from app.api.schemas.event import HealthEvent
    from app.contours.research.engine import HealthIdEngine
    he = HealthIdEngine()

    vid_by_oid = {}
    for v in VIDEOS_DIR.glob("*.mp4"):
        m = re.match(r"^(\d+)_", v.name)
        if m: vid_by_oid.setdefault(m.group(1),[]).append(v.name)

    employees = {}
    exams = []
    files = sorted(JSON_DIR.glob("*.json"))
    print(f"JSON: {len(files)}")

    for p in files:
        try: d = json.loads(p.read_text(encoding="utf-8"))
        except: continue
        meta = d.get("metadata") or {}
        oid = d.get("object_id"); tabel = meta.get("Табельный номер")
        if not oid or not tabel: continue
        subj = tabel_to_subj.get(tabel)
        if not subj: continue

        if subj not in employees:
            ln=meta.get("Фамилия","").strip(); fn=meta.get("Имя","").strip(); mn=meta.get("Отчество","").strip()
            employees[subj] = {
                "subject_ref": subj, "tabelny": tabel,
                "full_name": " ".join(x for x in (ln,fn,mn) if x),
                "last_name": ln, "first_name": fn, "middle_name": mn,
                "gender": meta.get("Пол",""), "birth_date": meta.get("Дата рождения",""),
                "organization": meta.get("Организация",""),
                "reference_exists": (REFS_DIR / f"{subj}.jpg").exists(),
                "examinations_count": 0,
            }

        ed = parse_date(meta.get("Дата осмотра",""), meta.get("Время начала осмотра",""))
        if not ed: continue

        vids = vid_by_oid.get(str(oid),[]); vid = vids[0] if vids else None
        ms = {
            "heart_rate": parse_float(meta.get("Пульс")),
            "blood_pressure_systolic": parse_float(meta.get("Артериальное систолическое давление")),
            "blood_pressure_diastolic": parse_float(meta.get("Артериальное диастолическое давление")),
            "temperature": parse_float(meta.get("Температура")),
            "alcohol": (meta.get("Алкоголь","") or "").strip() or None,
        }
        hid=None; hst="not_evaluable"; sf="no_critical_signal"
        try:
            msr=[]
            for n,v in ms.items():
                if v is None or n=="alcohol": continue
                u={"heart_rate":"bpm","blood_pressure_systolic":"mmHg","blood_pressure_diastolic":"mmHg","temperature":"celsius"}[n]
                msr.append({"name":n,"value":v,"unit":u,"protocol_version":"medservice_pmo_v1","measured_at":ed,"quality":{"confidence":0.9,"artifact_ratio":0.05}})
            if msr:
                eid=f"00000000-0000-0000-0000-{str(oid).zfill(12)[-12:]}"
                ev = HealthEvent.model_validate({"event_id":eid,"event_type":"periodic_medical_examination","subject_ref":subj,"event_timestamp":ed,"source":{"system":"Медсервис ПМО","transmission_id":eid,"schema_version":"1.0"},"measurements":msr})
                r = he.calculate(ev); hid=r.health_id; hst=r.status; sf=r.safety["status"]
        except: pass

        exams.append({"object_id":str(oid),"subject_ref":subj,"exam_date":ed,"exam_date_ru":meta.get("Дата осмотра",""),"exam_time_ru":meta.get("Время начала осмотра",""),"video_id":vid,"video_exists":bool(vid),"heart_rate":ms["heart_rate"],"blood_pressure_systolic":ms["blood_pressure_systolic"],"blood_pressure_diastolic":ms["blood_pressure_diastolic"],"temperature":ms["temperature"],"alcohol":ms["alcohol"],"health_id":hid,"health_status":hst,"safety":sf,"result_auto":meta.get("Результат (автоматический)",""),"result_medic":meta.get("Результат (медик)",""),"exam_type":meta.get("Тип осмотра","")})
        employees[subj]["examinations_count"] += 1

    emp_list = sorted(employees.values(), key=lambda e: e["full_name"])
    (ROOT / "employees_index.json").write_text(json.dumps({"employees":emp_list,"total":len(emp_list)},ensure_ascii=False,indent=2),encoding="utf-8")
    pd.DataFrame(exams).sort_values("exam_date",ascending=False).to_parquet(ROOT / "examinations.parquet",index=False)
    print(f"Сотрудников: {len(emp_list)}")
    print(f"Осмотров: {len(exams)}")
    print(f"С видео: {sum(1 for e in exams if e['video_id'])}")
    print(f"С HEALTH ID: {sum(1 for e in exams if e['health_id'] is not None)}")

if __name__ == "__main__": main()
