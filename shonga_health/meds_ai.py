import json, datetime, threading, urllib.request, urllib.parse
from shonga_health.database import get_conn

# Offline Antihypertensive & Cardiovascular Medication Catalog:
# "Generic / Brand (Company)": ("Common Dosages", "Drug Class")
LOCAL_MEDS = {
    "Amlodipine — Norvasc (Pfizer)": ("5 mg, 10 mg", "Calcium Channel Blocker"),
    "Amlodipine — Adco-Amlodipine (Adcock Ingram)": ("5 mg, 10 mg", "Calcium Channel Blocker"),
    "Amlodipine — Ciplavasc (Cipla)": ("5 mg, 10 mg", "Calcium Channel Blocker"),
    "Perindopril — Coversyl (Servier)": ("4 mg, 5 mg, 8 mg, 10 mg", "ACE Inhibitor"),
    "Perindopril — Ciplasyl (Cipla)": ("4 mg, 8 mg", "ACE Inhibitor"),
    "Perindopril / Indapamide — Coversyl Plus (Servier)": ("4/1.25 mg, 5/1.25 mg, 10/2.5 mg", "ACEi + Diuretic"),
    "Perindopril / Amlodipine — Coveram (Servier)": ("5/5 mg, 10/5 mg, 5/10 mg, 10/10 mg", "ACEi + CCB"),
    "Enalapril — Renitec (Organon / MSD)": ("5 mg, 10 mg, 20 mg", "ACE Inhibitor"),
    "Enalapril — Adco-Enalapril (Adcock Ingram)": ("5 mg, 10 mg, 20 mg", "ACE Inhibitor"),
    "Lisinopril — Zestril (AstraZeneca)": ("5 mg, 10 mg, 20 mg", "ACE Inhibitor"),
    "Ramipril — Tritace (Sanofi)": ("2.5 mg, 5 mg, 10 mg", "ACE Inhibitor"),
    "Losartan — Cozaar (Organon)": ("25 mg, 50 mg, 100 mg", "ARB"),
    "Losartan — Ciplazar (Cipla)": ("50 mg, 100 mg", "ARB"),
    "Losartan / HCTZ — Cozaar Comp (Organon)": ("50/12.5 mg, 100/25 mg", "ARB + Diuretic"),
    "Valsartan — Diovan (Novartis)": ("80 mg, 160 mg, 320 mg", "ARB"),
    "Valsartan / Amlodipine — Exforge (Novartis)": ("5/80 mg, 5/160 mg, 10/160 mg", "ARB + CCB"),
    "Telmisartan — Micardis (Boehringer Ingelheim)": ("40 mg, 80 mg", "ARB"),
    "Telmisartan / Amlodipine — Twynsta (Boehringer Ingelheim)": ("40/5 mg, 80/5 mg, 80/10 mg", "ARB + CCB"),
    "Irbesartan — Aprovel (Sanofi)": ("150 mg, 300 mg", "ARB"),
    "Candesartan — Atacand (AstraZeneca)": ("8 mg, 16 mg, 32 mg", "ARB"),
    "Bisoprolol — Concor (Merck)": ("2.5 mg, 5 mg, 10 mg", "Beta Blocker"),
    "Bisoprolol — Adco-Bisocor (Adcock Ingram)": ("5 mg, 10 mg", "Beta Blocker"),
    "Atenolol — Tenormin (AstraZeneca)": ("25 mg, 50 mg, 100 mg", "Beta Blocker"),
    "Carvedilol — Dilatrend (Roche)": ("6.25 mg, 12.5 mg, 25 mg", "Alpha/Beta Blocker"),
    "Nebivolol — Nebilet (Menarini)": ("5 mg", "Beta Blocker"),
    "Metoprolol — Betaloc (AstraZeneca)": ("50 mg, 100 mg", "Beta Blocker"),
    "Hydrochlorothiazide — Ridaq (Aspen)": ("12.5 mg, 25 mg", "Thiazide Diuretic"),
    "Indapamide — Natrilix SR (Servier)": ("1.5 mg, 2.5 mg", "Thiazide-like Diuretic"),
    "Furosemide — Lasix (Sanofi)": ("20 mg, 40 mg, 80 mg", "Loop Diuretic"),
    "Spironolactone — Aldactone (Pfizer)": ("25 mg, 50 mg, 100 mg", "Potassium-Sparing Diuretic"),
    "Nifedipine — Adalat XL (Bayer)": ("30 mg, 60 mg", "Calcium Channel Blocker"),
    "Methyldopa — Aldomet (Aspen)": ("250 mg, 500 mg", "Central Alpha-2 Agonist"),
    "Doxazosin — Cardura XL (Pfizer)": ("4 mg, 8 mg", "Alpha-1 Blocker"),
    "Aspirin Low Dose — Ecotrin / Disprin CV (Bayer)": ("81 mg, 100 mg", "Antiplatelet"),
    "Atorvastatin — Lipitor (Pfizer)": ("10 mg, 20 mg, 40 mg, 80 mg", "Statin"),
    "Rosuvastatin — Crestor (AstraZeneca)": ("5 mg, 10 mg, 20 mg, 40 mg", "Statin"),
}
def ensure_meds_tables():
    with get_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS meds_catalog (
            med_name TEXT PRIMARY KEY,
            common_doses TEXT DEFAULT '5 mg, 10 mg',
            drug_class TEXT DEFAULT 'Antihypertensive',
            source TEXT DEFAULT 'Offline',
            added_at TEXT
        );
        CREATE TABLE IF NOT EXISTS bp_meds_regimen (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            med_name TEXT NOT NULL,
            dose TEXT NOT NULL,
            time_str TEXT NOT NULL,
            active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS bp_meds_overrides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_str TEXT NOT NULL,
            med_name TEXT NOT NULL,
            dose TEXT NOT NULL,
            time_str TEXT NOT NULL,
            taken INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS bp_meds_date_mode (
            date_str TEXT PRIMARY KEY,
            use_override INTEGER DEFAULT 0
        );
        """)
        cnt = c.execute("SELECT COUNT(*) AS n FROM meds_catalog").fetchone()["n"]
        if cnt < len(LOCAL_MEDS):
            now_s = datetime.datetime.now().isoformat(timespec="seconds")
            for mname, (doses, dclass) in LOCAL_MEDS.items():
                c.execute(
                    "INSERT OR IGNORE INTO meds_catalog (med_name, common_doses, drug_class, source, added_at) VALUES (?, ?, ?, 'Offline', ?)",
                    (mname, doses, dclass, now_s)
                )

def search_local_meds(query: str = "") -> list[str]:
    ensure_meds_tables()
    q = (query or "").strip().lower()
    with get_conn() as c:
        if q:
            rows = c.execute(
                "SELECT med_name FROM meds_catalog WHERE LOWER(med_name) LIKE ? OR LOWER(drug_class) LIKE ? ORDER BY med_name ASC",
                (f"%{q}%", f"%{q}%")
            ).fetchall()
        else:
            rows = c.execute("SELECT med_name FROM meds_catalog ORDER BY med_name ASC").fetchall()
    return [r["med_name"] for r in rows]

def get_med_common_doses(med_name: str) -> list[str]:
    ensure_meds_tables()
    with get_conn() as c:
        row = c.execute("SELECT common_doses FROM meds_catalog WHERE med_name=?", (med_name,)).fetchone()
    raw = row["common_doses"] if (row and row["common_doses"]) else "5 mg, 10 mg, 25 mg, 50 mg"
    return [d.strip() for d in raw.split(",") if d.strip()]

def save_meds_to_local_db(items: dict, source: str = "OpenFDA"):
    if not items:
        return
    ensure_meds_tables()
    now_s = datetime.datetime.now().isoformat(timespec="seconds")
    with get_conn() as c:
        for mname, (doses, dclass) in items.items():
            c.execute(
                "INSERT OR REPLACE INTO meds_catalog (med_name, common_doses, drug_class, source, added_at) VALUES (?, ?, ?, ?, ?)",
                (mname, doses, dclass, source, now_s)
            )
            LOCAL_MEDS[mname] = (doses, dclass)

def search_online_meds_async(query: str, on_done):
    def _w():
        q = (query or "").strip()
        if not q:
            on_done({}, "Type a medication or company name first.")
            return
        try:
            enc = urllib.parse.quote(q)
            url = f"https://fda.gov:{enc}+generic_name:{enc}+labeler_name:{enc}&limit=15"
            req = urllib.request.Request(url, headers={"User-Agent": "ShongaHealthTracker/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            found = {}
            for item in data.get("results", []):
                brand = (item.get("brand_name") or "").strip().title()
                gen = (item.get("generic_name") or "").strip().title()
                company = (item.get("labeler_name") or "").strip().title()
                ings = item.get("active_ingredients") or []
                doses_list = [x.get("strength", "").strip() for x in ings if x.get("strength")]
                dose_str = ", ".join(dict.fromkeys(doses_list)) or "5 mg, 10 mg"
                pclass = (item.get("pharm_class") or ["Cardiovascular / Rx"])[0]
                if brand or gen:
                    base = f"{gen[:28]} — {brand[:24]}" if (gen and brand and gen.lower() != brand.lower()) else (brand or gen)[:44]
                    label = f"{base} ({company[:22]})" if company else base
                    found[label] = (dose_str, pclass[:35])
            if found:
                save_meds_to_local_db(found, source="OpenFDA")
                on_done(found, "")
            else:
                on_done({}, f"No online matches for '{q}'.")
        except Exception as e:
            on_done({}, f"Online drug lookup note: {e}")
    threading.Thread(target=_w, daemon=True).start()

def is_date_override_enabled(date_str: str) -> bool:
    ensure_meds_tables()
    with get_conn() as c:
        row = c.execute("SELECT use_override FROM bp_meds_date_mode WHERE date_str=?", (date_str,)).fetchone()
    return bool(row and row["use_override"] == 1)

def set_date_override_enabled(date_str: str, enabled: bool):
    ensure_meds_tables()
    with get_conn() as c:
        if enabled:
            c.execute("INSERT OR REPLACE INTO bp_meds_date_mode (date_str, use_override) VALUES (?, 1)", (date_str,))
            existing = c.execute("SELECT COUNT(*) AS n FROM bp_meds_overrides WHERE date_str=?", (date_str,)).fetchone()["n"]
            if existing == 0:
                fixed = c.execute("SELECT med_name, dose, time_str FROM bp_meds_regimen WHERE active=1 ORDER BY time_str ASC").fetchall()
                for r in fixed:
                    c.execute(
                        "INSERT INTO bp_meds_overrides (date_str, med_name, dose, time_str, taken) VALUES (?, ?, ?, ?, 1)",
                        (date_str, r["med_name"], r["dose"], r["time_str"])
                    )
        else:
            c.execute("INSERT OR REPLACE INTO bp_meds_date_mode (date_str, use_override) VALUES (?, 0)", (date_str,))

def get_meds_for_date(date_str: str) -> list[dict]:
    ensure_meds_tables()
    override = is_date_override_enabled(date_str)
    with get_conn() as c:
        if override:
            rows = c.execute(
                "SELECT id, med_name, dose, time_str, taken FROM bp_meds_overrides WHERE date_str=? ORDER BY time_str ASC",
                (date_str,)
            ).fetchall()
            return [{"id": r["id"], "med_name": r["med_name"], "dose": r["dose"], "time_str": r["time_str"], "taken": bool(r["taken"]), "mode": "Daily"} for r in rows]
        else:
            rows = c.execute(
                "SELECT id, med_name, dose, time_str FROM bp_meds_regimen WHERE active=1 ORDER BY time_str ASC"
            ).fetchall()
            return [{"id": r["id"], "med_name": r["med_name"], "dose": r["dose"], "time_str": r["time_str"], "taken": True, "mode": "Fixed"} for r in rows]
