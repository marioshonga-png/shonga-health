import os, re, csv, json, datetime, threading, urllib.request
from docx import Document
from shonga_health.database import get_conn

def _read_source_text(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".docx":
        doc = Document(file_path)
        chunks = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                vals = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(vals):
                    chunks.append(" | ".join(vals))
        return "\n".join(chunks)
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

def _num(s: str) -> float:
    m = re.search(r"-?\d+(?:\.\d+)?", str(s or "").replace(",", ""))
    return float(m.group(0)) if m else 0.0

def _norm_date(s: str) -> str:
    s = (s or "").strip()
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        return f"{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}"
    m_dmy = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m_dmy:
        return f"{m_dmy.group(3)}-{int(m_dmy.group(2)):02d}-{int(m_dmy.group(1)):02d}"
    return ""

def _norm_time(s: str) -> str:
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?", (s or "").strip())
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}:{m.group(3) or '00'}"
    return "08:00:00"

def _parse_structured_tables(file_path: str, raw_text: str) -> dict:
    out = {"activity": [], "sleep": [], "blood_pressure": [], "vitals": [], "workouts": [], "meals": []}
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".csv":
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                low = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                d_str = _norm_date(low.get("date") or low.get("timestamp") or "")
                if not d_str:
                    continue
                tm = _norm_time(low.get("time") or (low.get("timestamp", "")[11:] if len(low.get("timestamp", "")) >= 16 else ""))
                ts = f"{d_str} {tm}"
                if low.get("steps"):
                    out["activity"].append({"date": d_str, "steps": int(_num(low["steps"])), "kcal_burned": _num(low.get("calories") or low.get("kcal_burned")), "dist_km": _num(low.get("distance") or low.get("dist_km"))})
                if low.get("sleep") or low.get("sleep_hrs"):
                    out["sleep"].append({"date": d_str, "sleep_hrs": _num(low.get("sleep") or low.get("sleep_hrs")), "bed_time": "22:30", "wake_time": "06:30", "quality": "Good"})
                if low.get("systolic") and low.get("diastolic"):
                    out["blood_pressure"].append({"timestamp": ts, "systolic": int(_num(low["systolic"])), "diastolic": int(_num(low["diastolic"])), "pulse": int(_num(low.get("pulse"))) or None, "context": low.get("context") or "At Rest"})
                if low.get("weight"):
                    out["vitals"].append({"timestamp": ts, "metric_type": "Weight", "value": _num(low["weight"])})
                if low.get("hr") or low.get("heart_rate"):
                    out["vitals"].append({"timestamp": ts, "metric_type": "Heart Rate", "value": _num(low.get("hr") or low.get("heart_rate"))})
                if low.get("spo2"):
                    out["vitals"].append({"timestamp": ts, "metric_type": "SpO2", "value": _num(low["spo2"])})
        return out

    # Parse structured tables directly from .docx (handles both DD/MM/YYYY and YYYY-MM-DD formats)
    if ext == ".docx":
        doc = Document(file_path)
        for tbl in doc.tables:
            if len(tbl.rows) < 2:
                continue
            headers = [c.text.strip().lower() for c in tbl.rows[0].cells]
            h_join = " | ".join(headers)
            for row in tbl.rows[1:]:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if not any(cells) or "no records" in cells[0].lower():
                    continue
                d_str = _norm_date(cells[0])
                if not d_str:
                    continue

                # Case A: Date | Time | ... (Fedora Health Tracker / Clinical & Vitals Report format)
                if len(headers) >= 3 and "date" in headers[0] and "time" in headers[1]:
                    tm = _norm_time(cells[1])
                    ts = f"{d_str} {tm}"
                    if "steps" in h_join and len(cells) >= 3:
                        st = int(_num(cells[2]))
                        kc = _num(cells[3]) if len(cells) > 3 and cells[3] != "-" else 0.0
                        dk = _num(cells[4]) if len(cells) > 4 and cells[4] != "-" else round(st * 0.00076, 2)
                        if st > 0:
                            out["activity"].append({"date": d_str, "steps": st, "kcal_burned": kc, "dist_km": dk})
                    elif "systolic" in h_join and "diastolic" in h_join and len(cells) >= 4:
                        sv, dv = int(_num(cells[2])), int(_num(cells[3]))
                        pv = int(_num(cells[4])) if len(cells) > 4 and _num(cells[4]) > 0 else None
                        if sv > 40 and dv > 20:
                            out["blood_pressure"].append({"timestamp": ts, "systolic": sv, "diastolic": dv, "pulse": pv, "context": "At Rest"})
                    elif "weight" in h_join and len(cells) >= 3:
                        wv = _num(cells[2])
                        if wv > 20:
                            out["vitals"].append({"timestamp": ts, "metric_type": "Weight", "value": wv})
                    elif ("metric" in h_join or "reading" in h_join) and len(cells) >= 4:
                        m_raw = cells[2].strip()
                        val = _num(cells[3])
                        if val > 0:
                            if "heart" in m_raw.lower() or m_raw.lower() in ("hr", "resting hr"):
                                out["vitals"].append({"timestamp": ts, "metric_type": "Heart Rate", "value": val})
                            elif "spo2" in m_raw.lower() or "oxygen" in m_raw.lower():
                                out["vitals"].append({"timestamp": ts, "metric_type": "SpO2", "value": val})
                    elif "sleep" in h_join and len(cells) >= 3:
                        hrs = _num(cells[2])
                        if hrs > 0:
                            out["sleep"].append({"date": d_str, "sleep_hrs": hrs, "bed_time": "22:30", "wake_time": "06:30", "quality": cells[3] if len(cells) > 3 else "Good"})
                # Case B: Shonga Health Exported Report tables (Date/Time combined in col 0)
                else:
                    tm_m = re.search(r"(\d{2}:\d{2}(?::\d{2})?)", cells[0])
                    tm = _norm_time(tm_m.group(1)) if tm_m else "08:00:00"
                    ts = f"{d_str} {tm}"
                    if "steps" in h_join and "dist" in h_join and len(cells) >= 4:
                        out["activity"].append({"date": d_str, "steps": int(_num(cells[1])), "dist_km": _num(cells[2]), "kcal_burned": _num(cells[3])})
                    elif "exercise" in h_join and len(cells) >= 4:
                        out["workouts"].append({"date": d_str, "exercise_type": cells[1], "start_time": "07:00", "end_time": "07:30", "duration_min": _num(cells[2]), "calories": _num(cells[3]), "steps": int(_num(cells[4])) if len(cells) > 4 else 0, "distance_km": 0.0})
                    elif "bed" in h_join and len(cells) >= 4:
                        b_sp = [x.strip() for x in cells[1].split("-")]
                        out["sleep"].append({"date": d_str, "bed_time": b_sp[0] if b_sp else "22:30", "wake_time": b_sp[1] if len(b_sp) > 1 else "06:30", "sleep_hrs": _num(cells[2]), "quality": cells[3] or "Good"})
                    elif "bp" in h_join and "/" in cells[1]:
                        bp_sp = cells[1].split("/")
                        sv, dv = int(_num(bp_sp[0])), int(_num(bp_sp[1]))
                        pv = int(_num(cells[2])) if len(cells) > 2 and _num(cells[2]) > 0 else None
                        ctx = cells[3] if len(cells) > 3 else "At Rest"
                        if sv > 40 and dv > 20:
                            out["blood_pressure"].append({"timestamp": ts, "systolic": sv, "diastolic": dv, "pulse": pv, "context": ctx})
                    elif "metric" in h_join and len(cells) >= 3:
                        mt = "Heart Rate" if "hr" in cells[1].lower() or "heart" in cells[1].lower() else cells[1]
                        out["vitals"].append({"timestamp": ts, "metric_type": mt, "value": _num(cells[2])})
                    elif "weight" in h_join and len(cells) >= 2:
                        out["vitals"].append({"timestamp": ts, "metric_type": "Weight", "value": _num(cells[1])})
                    elif "food" in h_join and len(cells) >= 4:
                        out["meals"].append({"timestamp": ts, "food_name": cells[1], "grams": _num(cells[2]), "kcal": _num(cells[3]), "protein": 0.0, "carbs": 0.0, "fat": 0.0})

    return out

def _extract_with_ollama(raw_text: str) -> dict | None:
    prompt = (
        "Extract all personal health records from the text below into strict JSON with keys: "
        '"activity" (list of {"date":"YYYY-MM-DD","steps":int,"kcal_burned":float,"dist_km":float}), '
        '"sleep" (list of {"date":"YYYY-MM-DD","sleep_hrs":float,"bed_time":"HH:MM","wake_time":"HH:MM","quality":"Good"}), '
        '"blood_pressure" (list of {"timestamp":"YYYY-MM-DD HH:MM:SS","systolic":int,"diastolic":int,"pulse":int,"context":"At Rest"}), '
        '"vitals" (list of {"timestamp":"YYYY-MM-DD HH:MM:SS","metric_type":"Weight|Heart Rate|SpO2","value":float}), '
        '"workouts" (list of {"date":"YYYY-MM-DD","exercise_type":str,"start_time":"HH:MM","end_time":"HH:MM","duration_min":float,"calories":float,"steps":int,"distance_km":float}), '
        '"meals" (list of {"timestamp":"YYYY-MM-DD HH:MM:SS","food_name":str,"grams":float,"kcal":float}). '
        "Convert DD/MM/YYYY dates to YYYY-MM-DD. Return ONLY valid JSON.\n\nDATA:\n" + raw_text[:9000]
    )
    for model in ("gemma3:1b", "llama3.2", "llama3.1", "gemma2", "mistral", "phi3"):
        try:
            payload = json.dumps({"model": model, "prompt": prompt, "format": "json", "stream": False}).encode("utf-8")
            req = urllib.request.Request("http://127.0.0", data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                txt = (json.loads(resp.read().decode("utf-8")).get("response") or "").strip()
            if txt:
                return json.loads(txt)
        except Exception:
            continue
    return None

def import_health_file_async(file_path: str, on_done):
    def _w():
        try:
            raw = _read_source_text(file_path)
            parsed = _parse_structured_tables(file_path, raw)
            total_found = sum(len(v) for v in parsed.values())
            used_ai = False
            if total_found == 0:
                ai_parsed = _extract_with_ollama(raw)
                if ai_parsed:
                    parsed = ai_parsed
                    used_ai = True

            now_s = datetime.datetime.now().isoformat(timespec="seconds")
            counts = {"activity": 0, "sleep": 0, "bp": 0, "vitals": 0, "workouts": 0, "meals": 0}
            with get_conn() as c:
                for it in parsed.get("activity", []):
                    dk = _norm_date(str(it.get("date", "")))
                    st = int(it.get("steps") or 0)
                    if dk and st > 0:
                        c.execute(
                            "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                            "ON CONFLICT(date_str) DO UPDATE SET steps=MAX(daily_activity.steps, excluded.steps), "
                            "kcal_burned=MAX(daily_activity.kcal_burned, excluded.kcal_burned), "
                            "dist_km=MAX(daily_activity.dist_km, excluded.dist_km), updated_at=excluded.updated_at",
                            (dk, st, float(it.get("kcal_burned") or 0), float(it.get("dist_km") or 0), now_s)
                        )
                        counts["activity"] += 1
                for it in parsed.get("sleep", []):
                    dk = _norm_date(str(it.get("date", "")))
                    hrs = float(it.get("sleep_hrs") or 0)
                    if dk and hrs > 0:
                        c.execute(
                            "INSERT INTO sleep_log (date_str, sleep_hrs, bed_time, wake_time, quality, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                            "ON CONFLICT(date_str) DO UPDATE SET sleep_hrs=excluded.sleep_hrs, quality=excluded.quality, updated_at=excluded.updated_at",
                            (dk, hrs, it.get("bed_time") or "22:30", it.get("wake_time") or "06:30", it.get("quality") or "Good", now_s)
                        )
                        counts["sleep"] += 1
                for it in parsed.get("blood_pressure", []):
                    ts = str(it.get("timestamp", "")).replace("T", " ")
                    sv, dv = int(it.get("systolic") or 0), int(it.get("diastolic") or 0)
                    if len(ts) >= 10 and sv > 40 and dv > 20:
                        if not c.execute("SELECT 1 FROM blood_pressure WHERE substr(timestamp,1,16)=? AND systolic=? AND diastolic=?", (ts[:16], sv, dv)).fetchone():
                            c.execute(
                                "INSERT INTO blood_pressure (timestamp, systolic, diastolic, pulse, context, source) VALUES (?, ?, ?, ?, ?, 'Report Import')",
                                (ts, sv, dv, it.get("pulse"), it.get("context") or "At Rest")
                            )
                            counts["bp"] += 1
                for it in parsed.get("vitals", []):
                    ts = str(it.get("timestamp", "")).replace("T", " ")
                    mt = str(it.get("metric_type", ""))
                    if mt in ("HR", "Resting HR"):
                        mt = "Heart Rate"
                    val = float(it.get("value") or 0)
                    if len(ts) >= 10 and mt in ("Weight", "Heart Rate", "SpO2") and val > 0:
                        if not c.execute("SELECT 1 FROM vitals_log WHERE substr(timestamp,1,16)=? AND metric_type=? AND value=?", (ts[:16], mt, val)).fetchone():
                            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, ?, ?, 'Report Import')", (ts, mt, val))
                            counts["vitals"] += 1
                for it in parsed.get("workouts", []):
                    dk = _norm_date(str(it.get("date", "")))
                    ex = str(it.get("exercise_type", ""))
                    st_t = str(it.get("start_time", "07:00"))
                    if dk and ex:
                        if not c.execute("SELECT 1 FROM workouts_log WHERE date_str=? AND exercise_type=? AND start_time=?", (dk, ex, st_t)).fetchone():
                            c.execute(
                                "INSERT INTO workouts_log (date_str, exercise_type, start_time, end_time, duration_min, calories, steps, distance_km) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (dk, ex, st_t, str(it.get("end_time", "07:30")), float(it.get("duration_min") or 30), float(it.get("calories") or 0), int(it.get("steps") or 0), float(it.get("distance_km") or 0))
                            )
                            counts["workouts"] += 1
                for it in parsed.get("meals", []):
                    ts = str(it.get("timestamp", "")).replace("T", " ")
                    fn = str(it.get("food_name", ""))
                    kc = float(it.get("kcal") or 0)
                    if len(ts) >= 10 and fn and kc > 0:
                        if not c.execute("SELECT 1 FROM meals_log WHERE substr(timestamp,1,16)=? AND food_name=?", (ts[:16], fn)).fetchone():
                            c.execute(
                                "INSERT INTO meals_log (timestamp, food_name, grams, kcal, protein, carbs, fat) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (ts, fn, float(it.get("grams") or 100), kc, float(it.get("protein") or 0), float(it.get("carbs") or 0), float(it.get("fat") or 0))
                            )
                            counts["meals"] += 1

            total = sum(counts.values())
            mode = "Local AI" if used_ai else "Smart Table Importer"
            on_done(f"{mode} imported {total} record(s): {counts['activity']} activity, {counts['workouts']} workouts, {counts['sleep']} sleep, {counts['bp']} BP, {counts['vitals']} vitals, {counts['meals']} meals.")
        except Exception as e:
            on_done(f"Import error: {e}")
    threading.Thread(target=_w, daemon=True).start()
