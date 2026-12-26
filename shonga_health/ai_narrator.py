import json, datetime, urllib.request
from shonga_health.database import get_conn

DISCLAIMER = (
    "IMPORTANT NOTICE: This local AI wellness analysis is benchmarked against international "
    "clinical guidelines (WHO, ESC/ESH, AHA, AASM) to encourage healthy habits and personal "
    "progress tracking. It is NOT a medical diagnosis and does NOT replace formal medical consultation."
)

def _calc_age(dob_str: str) -> str:
    try:
        b = datetime.date.fromisoformat((dob_str or "1985-01-01")[:10])
        t = datetime.date.today()
        yrs = t.year - b.year - ((t.month, t.day) < (b.month, b.day))
        return f"{yrs} yrs"
    except Exception:
        return "N/A"

def compute_period_analytics(user: dict, days: int = 30) -> dict:
    today = datetime.date.today()
    cutoff = (today - datetime.timedelta(days=days)).isoformat()

    with get_conn() as c:
        inc_steps = c.execute("SELECT COALESCE(SUM(steps), 0) AS s FROM daily_activity").fetchone()["s"]
        first_dt_row = c.execute("SELECT MIN(date_str) AS d FROM daily_activity").fetchone()
        inception_date = first_dt_row["d"] if (first_dt_row and first_dt_row["d"]) else today.isoformat()

        act = c.execute("SELECT * FROM daily_activity WHERE date_str >= ? ORDER BY date_str ASC", (cutoff,)).fetchall()
        wrk = c.execute("SELECT * FROM workouts_log WHERE date_str >= ? ORDER BY date_str ASC, start_time ASC", (cutoff,)).fetchall()
        slp = c.execute("SELECT * FROM sleep_log WHERE date_str >= ? ORDER BY date_str ASC", (cutoff,)).fetchall()
        bp = c.execute("SELECT * FROM blood_pressure WHERE substr(timestamp,1,10) >= ? ORDER BY timestamp ASC", (cutoff,)).fetchall()
        vit = c.execute("SELECT * FROM vitals_log WHERE substr(timestamp,1,10) >= ? ORDER BY timestamp ASC", (cutoff,)).fetchall()
        meals = c.execute("SELECT * FROM meals_log WHERE substr(timestamp,1,10) >= ? ORDER BY timestamp ASC", (cutoff,)).fetchall()

    active_days = max(1, min(days, (today - datetime.date.fromisoformat(cutoff)).days or 1))
    weeks = max(1.0, active_days / 7.0)

    p_steps = sum(int(r["steps"]) for r in act)
    p_burned = sum(float(r["kcal_burned"]) for r in act)
    p_dist = sum(float(r["dist_km"]) for r in act)
    ex_hours = round(sum(float(r["duration_min"]) for r in wrk) / 60.0, 2)
    ex_kcal = round(sum(float(r["calories"]) for r in wrk), 1)
    food_kcal = round(sum(float(r["kcal"]) for r in meals), 1)

    slp_vals = [float(r["sleep_hrs"]) for r in slp if float(r["sleep_hrs"]) > 0]
    avg_sleep_d = round(sum(slp_vals) / len(slp_vals), 2) if slp_vals else 0.0

    wts = [r for r in vit if r["metric_type"] == "Weight"]
    wt_start = float(wts[0]["value"]) if wts else None
    wt_end = float(wts[-1]["value"]) if wts else None
    wt_delta = round(wt_end - wt_start, 2) if (wt_start is not None and wt_end is not None) else 0.0
    if len(wts) >= 2:
        d0 = datetime.date.fromisoformat(wts[0]["timestamp"][:10])
        d1 = datetime.date.fromisoformat(wts[-1]["timestamp"][:10])
        span_w = max(1.0, (d1 - d0).days / 7.0)
        wk_wt_rate = round(wt_delta / span_w, 2)
    else:
        net_wk = (food_kcal - p_burned) / weeks
        wk_wt_rate = round((net_wk - (float(user.get("calorie_goal") or 2000.0) * 7.0)) / 7700.0, 2) if food_kcal > 0 else 0.0
    mo_wt_rate = round(wk_wt_rate * 4.33, 2)
    proj_30d_wt = round((wt_end + mo_wt_rate), 1) if wt_end is not None else None
    proj_90d_wt = round((wt_end + (mo_wt_rate * 3.0)), 1) if wt_end is not None else None

    rest_bp = [r for r in bp if (r["context"] or "At Rest") == "At Rest"]
    ex_bp = [r for r in bp if r["context"] != "At Rest"]
    avg_rest_sys = round(sum(r["systolic"] for r in rest_bp) / len(rest_bp)) if rest_bp else 0
    avg_rest_dia = round(sum(r["diastolic"] for r in rest_bp) / len(rest_bp)) if rest_bp else 0
    avg_ex_sys = round(sum(r["systolic"] for r in ex_bp) / len(ex_bp)) if ex_bp else 0
    avg_ex_dia = round(sum(r["diastolic"] for r in ex_bp) / len(ex_bp)) if ex_bp else 0

    rhr = [float(r["value"]) for r in vit if r["metric_type"] in ("Resting HR", "HR", "Heart Rate")]
    spo2 = [float(r["value"]) for r in vit if r["metric_type"] == "SpO2"]
    avg_hr = round(sum(rhr) / len(rhr)) if rhr else 0
    avg_spo2 = round(sum(spo2) / len(spo2)) if spo2 else 0
    if len(rhr) >= 4:
        mid = len(rhr) // 2
        early_hr = sum(rhr[:mid]) / mid
        late_hr = sum(rhr[mid:]) / (len(rhr) - mid)
        hr_delta = round(late_hr - early_hr, 1)
    else:
        hr_delta = 0.0

    height_m = float(user.get("height_cm") or 175.0) / 100.0
    bmi = round(wt_end / (height_m ** 2), 1) if (wt_end and height_m > 0) else None
    daily_steps_avg = round(p_steps / active_days)
    weekly_ex_min = round((ex_hours * 60.0) / weeks, 1)
    daily_weekly_table = [
        ("Steps", f"{daily_steps_avg:,} / day", f"{round(p_steps / weeks):,} / wk"),
        ("Exercise Duration", f"{round((ex_hours * 60) / active_days, 1)} min / day", f"{weekly_ex_min} min / wk ({round(ex_hours / weeks, 2)} hrs)"),
        ("Total Active Burn", f"{round(p_burned / active_days, 1)} kcal / day", f"{round(p_burned / weeks, 1)} kcal / wk"),
        ("Food Intake", f"{round(food_kcal / active_days, 1)} kcal / day", f"{round(food_kcal / weeks, 1)} kcal / wk"),
        ("Sleep Recovery", f"{avg_sleep_d:.2f} hrs / night", f"{round(avg_sleep_d * 7.0, 1)} hrs / wk"),
        ("BP (At Rest Avg)", f"{avg_rest_sys}/{avg_rest_dia} mmHg" if avg_rest_sys else "N/A", f"{len(rest_bp)} readings"),
        ("BP (Exercise Avg)", f"{avg_ex_sys}/{avg_ex_dia} mmHg" if avg_ex_sys else "N/A", f"{len(ex_bp)} readings"),
        ("Heart Rate (Avg)", f"{avg_hr} bpm" if avg_hr else "N/A", f"Trend: {hr_delta:+.1f} bpm"),
        ("Oxygen (SpO2 Avg)", f"{avg_spo2}%" if avg_spo2 else "N/A", f"{len(spo2)} readings"),
        ("Body Weight & BMI", f"{wt_end:.1f} kg (BMI {bmi})" if wt_end else "N/A", f"{wk_wt_rate:+.2f} kg/wk | {mo_wt_rate:+.2f} kg/mo"),
    ]

    guideline_rows = [
        (
            "Aerobic Activity (WHO)",
            "150–300 min/wk moderate exercise & ≥7,500–10,000 steps/day",
            f"{weekly_ex_min} min/wk | {daily_steps_avg:,} steps/day",
            "Meets Target" if (weekly_ex_min >= 150 or daily_steps_avg >= 7500) else "Below Target"
        ),
        (
            "Blood Pressure (ESC/ESH & AHA)",
            "Optimal <120/80 mmHg; Normal <130/80 mmHg at rest",
            f"{avg_rest_sys}/{avg_rest_dia} mmHg" if avg_rest_sys else "No Rest BP",
            ("Optimal" if (avg_rest_sys < 120 and avg_rest_dia < 80) else ("Normal / Elevated" if (avg_rest_sys < 130 and avg_rest_dia < 85) else "Above Optimal")) if avg_rest_sys else "Unassessed"
        ),
        (
            "Sleep Duration (AASM / NSF)",
            "7.0–9.0 hours of restorative sleep per night for adults",
            f"{avg_sleep_d:.1f} hrs/night" if avg_sleep_d > 0 else "No Sleep Logs",
            ("Optimal" if 7.0 <= avg_sleep_d <= 9.0 else ("Insufficient (<7h)" if avg_sleep_d > 0 else "Unassessed"))
        ),
        (
            "Body Mass Index (WHO)",
            "Healthy range: 18.5 – 24.9 kg/m²",
            f"{bmi} kg/m² ({wt_end:.1f} kg)" if bmi else "No Weight Logs",
            ("Healthy Range" if 18.5 <= bmi <= 24.9 else ("Overweight (25–29.9)" if bmi < 30.0 else ("Obese (≥30)" if bmi >= 30.0 else "Underweight"))) if bmi else "Unassessed"
        ),
        (
            "Cardio & SpO2 (WHO / ACC)",
            "Resting HR 60–100 bpm (athletic <60); SpO2 ≥95%",
            f"HR {avg_hr or '--'} bpm | SpO2 {avg_spo2 or '--'}%",
            "Normal Range" if ((avg_hr == 0 or 50 <= avg_hr <= 100) and (avg_spo2 == 0 or avg_spo2 >= 95)) else "Review Needed"
        ),
    ]

    return {
        "full_name": user.get("full_name") or user.get("username", "User").title(),
        "dob": user.get("dob") or "1985-01-01",
        "age": _calc_age(user.get("dob")),
        "height_cm": float(user.get("height_cm") or 175.0),
        "days": days,
        "active_days": active_days,
        "weeks": weeks,
        "cutoff": cutoff,
        "inception_date": inception_date,
        "inception_steps": int(inc_steps),
        "period_steps": p_steps,
        "daily_steps_avg": daily_steps_avg,
        "period_dist_km": round(p_dist, 2),
        "period_burned_kcal": round(p_burned, 1),
        "exercise_hours": ex_hours,
        "weekly_ex_min": weekly_ex_min,
        "exercise_kcal": ex_kcal,
        "food_kcal": food_kcal,
        "wt_start": wt_start,
        "wt_end": wt_end,
        "bmi": bmi,
        "wt_delta": wt_delta,
        "wk_wt_rate": wk_wt_rate,
        "mo_wt_rate": mo_wt_rate,
        "proj_30d_wt": proj_30d_wt,
        "proj_90d_wt": proj_90d_wt,
        "avg_sleep_d": avg_sleep_d,
        "avg_rest_sys": avg_rest_sys,
        "avg_rest_dia": avg_rest_dia,
        "avg_hr": avg_hr,
        "hr_delta": hr_delta,
        "avg_spo2": avg_spo2,
        "daily_weekly_table": daily_weekly_table,
        "guideline_rows": guideline_rows,
        "raw_act": act,
        "raw_wrk": wrk,
        "raw_slp": slp,
        "raw_bp": bp,
        "raw_vit": vit,
        "raw_meals": meals,
    }

def _query_ollama(prompt: str) -> str:
    for model in ("gemma3:1b", "llama3.2", "llama3.1", "gemma2", "mistral", "phi3"):
        try:
            payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
            req = urllib.request.Request(
                "http://127.0.0",
                data=payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=22) as resp:
                txt = (json.loads(resp.read().decode("utf-8")).get("response") or "").strip()
            if txt:
                return txt
        except Exception:
            continue
    return ""

def generate_ai_narratives(stats: dict) -> dict:
    improvements = []
    if stats["weekly_ex_min"] < 150 and stats["daily_steps_avg"] < 7500:
        improvements.append(
            f"1. Aerobic Activity (WHO Guideline: ≥150 min/week moderate exercise or 7,500–10,000 steps/day): "
            f"Currently averaging {stats['weekly_ex_min']} min/week and {stats['daily_steps_avg']:,} steps/day. "
            f"Target adding two 30-minute brisk walks or cycling sessions weekly to reach the WHO protective threshold."
        )
    else:
        improvements.append(
            f"1. Aerobic Activity (WHO Guideline Met): Averaging {stats['weekly_ex_min']} min/week and {stats['daily_steps_avg']:,} steps/day. "
            f"Progress toward 250–300 min/week or incorporate 2 resistance-training sessions/week for optimal cardiometabolic longevity."
        )

    if stats["avg_rest_sys"] >= 130 or stats["avg_rest_dia"] >= 80:
        improvements.append(
            f"2. Blood Pressure Optimization (ESC/ESH & AHA Target: <120/80 mmHg optimal, <130/80 mmHg normal): "
            f"Resting average is {stats['avg_rest_sys']}/{stats['avg_rest_dia']} mmHg. Focus on DASH-style potassium-rich nutrition, "
            f"limiting dietary sodium to <2,000 mg/day, and consistent Zone 2 aerobic training."
        )
    elif stats["avg_rest_sys"] > 0:
        improvements.append(
            f"2. Blood Pressure Optimization (ESC/ESH & AHA Optimal/Normal): Resting average of {stats['avg_rest_sys']}/{stats['avg_rest_dia']} mmHg "
            f"is well controlled. Continue 3x weekly seated morning readings to monitor long-term vascular stability."
        )
    else:
        improvements.append(
            "2. Blood Pressure Monitoring (ESC/ESH & AHA): Log at least 3 resting morning blood pressure readings per week to establish a reliable baseline."
        )

    if 0 < stats["avg_sleep_d"] < 7.0:
        improvements.append(
            f"3. Sleep Architecture (AASM / NSF Target: 7.0–9.0 hrs/night): Averaging {stats['avg_sleep_d']:.1f} hrs/night. "
            f"Advancing bedtime by 30–45 minutes and keeping a fixed wake time improves insulin sensitivity, blood pressure dipping, and recovery."
        )
    elif stats["avg_sleep_d"] >= 7.0:
        improvements.append(
            f"3. Sleep Architecture (AASM / NSF Target Met): Averaging {stats['avg_sleep_d']:.1f} hrs/night, supporting strong autonomic recovery."
        )
    else:
        improvements.append(
            "3. Sleep Architecture (AASM / NSF): Start logging sleep duration and bedtime consistency to correlate sleep debt with resting heart rate and BP."
        )

    if stats["bmi"] and stats["bmi"] >= 25.0:
        improvements.append(
            f"4. Body Composition & Energy Balance (WHO BMI Healthy Range: 18.5–24.9 kg/m²): Current BMI is {stats['bmi']} kg/m² ({stats['wt_end']:.1f} kg). "
            f"Sustaining a moderate 350–500 kcal/day energy deficit with ≥1.6 g/kg protein preserves lean mass while targeting 0.35–0.5 kg/week fat loss."
        )
    else:
        improvements.append(
            "4. Nutrition & Metabolic Balance (WHO Dietary Guidance): Prioritize whole unprocessed foods, ≥25–30 g daily dietary fiber, and consistent meal logging."
        )

    elem_notes = {
        "steps": (
            f"Period Total: {stats['period_steps']:,} steps ({stats['period_dist_km']:.2f} km) | Daily Avg: {stats['daily_steps_avg']:,} steps/day "
            f"(WHO target: 7,500–10,000/day). Inception cumulative: {stats['inception_steps']:,} steps."
        ),
        "exercise": (
            f"Logged {len(stats['raw_wrk'])} structured workout(s) totaling {stats['exercise_hours']:.2f} hrs ({stats['weekly_ex_min']} min/wk vs. "
            f"WHO ≥150 min/wk recommendation) and {stats['exercise_kcal']:.0f} kcal burned."
        ),
        "sleep": (
            f"Logged {len(stats['raw_slp'])} night(s) averaging {stats['avg_sleep_d']:.2f} hrs/night "
            f"(AASM/NSF adult guideline: 7.0–9.0 hrs/night)."
        ),
        "bp": (
            f"At-Rest Average: {stats['avg_rest_sys']}/{stats['avg_rest_dia']} mmHg across {len(stats['raw_bp'])} readings "
            f"(ESC/ESH & AHA optimal threshold: <120/80 mmHg)."
        ),
        "cardio": (
            f"Mean Heart Rate: {stats['avg_hr']} bpm (shift: {stats['hr_delta']:+.1f} bpm) | Mean SpO2: {stats['avg_spo2']}% "
            f"(Normal resting HR: 60–100 bpm; normal SpO2: ≥95%)."
        ),
        "weight": (
            f"Latest Weight: {stats['wt_end']} kg (BMI: {stats['bmi']} kg/m² vs. WHO 18.5–24.9) | Net Change: {stats['wt_delta']:+.2f} kg "
            f"({stats['wk_wt_rate']:+.2f} kg/wk; 30-day projection: {stats['proj_30d_wt']} kg)."
            if stats["wt_end"] is not None else
            "Log regular morning weights to track BMI against WHO healthy ranges (18.5–24.9 kg/m²)."
        ),
        "nutrition": (
            f"Logged {stats['food_kcal']:.0f} kcal across {len(stats['raw_meals'])} meals vs. {stats['period_burned_kcal']:.0f} kcal active energy burn."
        ),
    }

    summary_text = "\n\n".join(improvements)

    ai_prompt = (
        "You are a senior clinical preventive medicine physician writing the final assessment of a patient's health report. "
        "Evaluate the metrics below explicitly against international clinical guidelines: WHO Physical Activity (150-300 min/wk, 7500-10000 steps/day), "
        "ESC/ESH & AHA Blood Pressure (<120/80 optimal, <130/80 normal), AASM Sleep (7-9 hrs/night), and WHO BMI (18.5-24.9 kg/m2). "
        "Write 3 concise, structured paragraphs: (1) Overall Guideline Compliance Status, (2) Clinical Risk & Trend Interpretation, and "
        "(3) Specific, Actionable Improvement Targets for the Next 30 Days.\n"
        f"Patient: Age {stats['age']}, Height {stats['height_cm']}cm, Weight {stats['wt_end']}kg (BMI {stats['bmi']}), "
        f"DailyStepsAvg={stats['daily_steps_avg']}, WeeklyExerciseMin={stats['weekly_ex_min']}, SleepAvg={stats['avg_sleep_d']}h, "
        f"RestBP={stats['avg_rest_sys']}/{stats['avg_rest_dia']}mmHg, AvgHR={stats['avg_hr']}bpm (delta {stats['hr_delta']}), "
        f"SpO2={stats['avg_spo2']}%, FoodKcal={stats['food_kcal']}, ActiveBurn={stats['period_burned_kcal']}."
    )
    ollama_reply = _query_ollama(ai_prompt)
    if ollama_reply:
        summary_text = ollama_reply

    return {"summary": summary_text, "elements": elem_notes, "disclaimer": DISCLAIMER}

