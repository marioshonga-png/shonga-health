import os
import json
import time
import threading
import datetime
import webbrowser
import urllib.request
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from shonga_health.database import get_conn

STRAVA_CFG = os.path.expanduser("~/.config/shonga-health/strava.json")
STRAVA_HOST = "https://www." + "strava.com"
STRAVA_AUTH_URL = STRAVA_HOST + "/oauth/authorize"
STRAVA_TOKEN_URL = STRAVA_HOST + "/oauth/token"
STRAVA_ACT_URL = STRAVA_HOST + "/api/v3/activities"
STRAVA_LIST_URL = STRAVA_HOST + "/api/v3/athlete/activities?per_page=20"

SPORT_TO_STRAVA = {
    "Walking": "Walk",
    "Running": "Run",
    "Indoor Running": "Run",
    "Trail Running": "TrailRun",
    "Outdoor Cycling": "Ride",
    "Cycling": "Ride",
    "Indoor Cycling": "VirtualRide",
    "Spinning": "VirtualRide",
    "Pool Swimming": "Swim",
    "Open Water Swimming": "Swim",
    "Swimming": "Swim",
    "Hiking": "Hike",
    "Climbing": "RockClimbing",
    "Climb Stairs": "StairStepper",
    "Rowing": "Rowing",
    "HIIT": "HighIntensityIntervalTraining",
    "Strength Training": "WeightTraining",
    "Weightlifting": "WeightTraining",
    "Elliptical": "Elliptical",
    "Yoga": "Yoga",
    "Badminton": "Badminton",
    "Tennis": "Tennis",
    "Table Tennis": "TableTennis",
}

def load_strava_cfg() -> dict:
    os.makedirs(os.path.dirname(STRAVA_CFG), exist_ok=True)
    defaults = {
        "google_email": "",
        "strava_username": "",
        "client_id": "",
        "client_secret": "",
        "refresh_token": "",
        "access_token": "",
        "expires_at": 0,
        "upload_step_walks": True,
        "min_walk_steps": 7500,
    }
    if os.path.isfile(STRAVA_CFG):
        try:
            with open(STRAVA_CFG, "r") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults

def save_strava_cfg(cfg: dict):
    os.makedirs(os.path.dirname(STRAVA_CFG), exist_ok=True)
    with open(STRAVA_CFG, "w") as f:
        json.dump(cfg, f, indent=2)

def authorize_strava_oauth_async(client_id: str, client_secret: str, cb, google_email: str = ""):
    def _worker():
        cid = client_id.strip()
        csec = client_secret.strip()
        if not cid or not csec:
            cb("Enter your Strava API Client ID and Client Secret first.")
            return

        code_holder = {"code": None, "err": None}

        class _CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if "code" in qs:
                    code_holder["code"] = qs["code"][0]
                    msg = b"<h2>Strava Connected to Shonga Health!</h2><p>You can close this tab and return to Shonga Health.</p>"
                else:
                    code_holder["err"] = qs.get("error", ["Authorization denied"])[0]
                    msg = b"<h2>Strava Authorization Cancelled</h2>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(msg)

            def log_message(self, *_args):
                pass

        class _ReusableHTTPServer(HTTPServer):
            allow_reuse_address = True

        try:
            server = _ReusableHTTPServer(("127.0.0.1", 0), _CallbackHandler)
            server.timeout = 150
            cb_port = server.server_address[1]
        except Exception as e:
            cb(f"Could not start local OAuth listener: {e}")
            return

        params = {
            "client_id": cid,
            "redirect_uri": f"http://localhost:{cb_port}/callback",
            "response_type": "code",
            "approval_prompt": "force",
            "scope": "activity:write,activity:read_all",
        }
        if google_email.strip():
            params["login_hint"] = google_email.strip()

        auth_url = "https://strava.com?" + urllib.parse.urlencode(params)
        webbrowser.open(auth_url)
        cb("Browser opened — click 'Continue with Google' on Strava, then click 'Authorize'...")

        deadline = time.time() + 150
        while time.time() < deadline and not code_holder["code"] and not code_holder["err"]:
            server.handle_request()
        server.server_close()

        if code_holder["err"] or not code_holder["code"]:
            cb(f"Strava authorization failed: {code_holder['err'] or 'Timed out'}")
            return

        try:
            body = urllib.parse.urlencode({
                "client_id": cid,
                "client_secret": csec,
                "code": code_holder["code"],
                "grant_type": "authorization_code",
            }).encode("utf-8")
            req = urllib.request.Request(STRAVA_TOKEN_URL, data=body, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                td = json.loads(resp.read().decode("utf-8"))

            cfg = load_strava_cfg()
            cfg["client_id"] = cid
            cfg["client_secret"] = csec
            cfg["access_token"] = td["access_token"]
            cfg["refresh_token"] = td["refresh_token"]
            cfg["expires_at"] = td.get("expires_at", int(time.time()) + 3600)
            ath = td.get("athlete", {})
            if ath:
                full_ath = f"{ath.get('firstname', '')} {ath.get('lastname', '')}".strip()
                if full_ath:
                    cfg["strava_username"] = ath.get("username") or full_ath
            save_strava_cfg(cfg)
            cb(f"Strava connected for {cfg.get('strava_username') or 'Athlete'}! Ready to upload workouts to Discovery Vitality.")
        except Exception as e:
            cb(f"Strava token exchange error: {e}")

    threading.Thread(target=_worker, daemon=True).start()

def _get_valid_strava_token() -> str:
    cfg = load_strava_cfg()
    cid = str(cfg.get("client_id", "")).strip()
    csec = str(cfg.get("client_secret", "")).strip()
    rtok = str(cfg.get("refresh_token", "")).strip()
    if not cid or not csec or not rtok:
        raise RuntimeError("Strava not connected — open Settings -> 4. Strava & Discovery Vitality first.")

    now_ts = int(time.time())
    token = cfg.get("access_token", "")
    if not token or int(cfg.get("expires_at", 0)) <= now_ts + 60:
        body = urllib.parse.urlencode({
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rtok,
            "grant_type": "refresh_token",
        }).encode("utf-8")
        req = urllib.request.Request(STRAVA_TOKEN_URL, data=body, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            td = json.loads(resp.read().decode("utf-8"))
        token = cfg["access_token"] = td["access_token"]
        cfg["refresh_token"] = td.get("refresh_token", rtok)
        cfg["expires_at"] = td.get("expires_at", now_ts + 3600)
        save_strava_cfg(cfg)
    return token

def _run_strava_sync() -> str:
    cfg = load_strava_cfg()
    token = _get_valid_strava_token()
    uploaded_cnt = 0
    downloaded_cnt = 0

    with get_conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS strava_uploaded_workouts (
                workout_id INTEGER PRIMARY KEY,
                strava_activity_id TEXT,
                uploaded_at TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS strava_uploaded_step_days (
                date_str TEXT PRIMARY KEY,
                steps INTEGER,
                strava_activity_id TEXT,
                uploaded_at TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS strava_activities (
                strava_id TEXT PRIMARY KEY,
                date_str TEXT,
                name TEXT,
                sport TEXT,
                dist_km REAL,
                duration_min REAL,
                kcal REAL
            )
        """)

        pending_workouts = c.execute("""
            SELECT w.* FROM workouts_log w
            LEFT JOIN strava_uploaded_workouts u ON u.workout_id = w.id
            WHERE u.workout_id IS NULL
            ORDER BY w.date_str ASC, w.start_time ASC
        """).fetchall()

        for w in pending_workouts:
            sport = SPORT_TO_STRAVA.get(w["exercise_type"], "Workout")
            start_iso = f"{w['date_str']}T{w['start_time']}:00"
            elapsed_sec = max(60, int(round(float(w["duration_min"] or 1.0) * 60)))
            dist_m = max(0.0, float(w["distance_km"] or 0.0) * 1000.0)
            if dist_m == 0.0 and int(w["steps"] or 0) > 0:
                dist_m = round(int(w["steps"]) * 0.76, 1)

            payload = urllib.parse.urlencode({
                "name": f"{w['exercise_type']} (Polaroid Boost PA90)",
                "sport_type": sport,
                "start_date_local": start_iso,
                "elapsed_time": elapsed_sec,
                "distance": dist_m,
                "description": f"Synced from Polaroid Boost PA90 via Shonga Health • {int(w['steps'] or 0):,} steps • {float(w['calories'] or 0):.0f} kcal",
            }).encode("utf-8")

            req = urllib.request.Request(
                STRAVA_ACT_URL,
                data=payload,
                headers={"Authorization": f"Bearer {token}"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    created = json.loads(resp.read().decode("utf-8"))
                sid = str(created.get("id", ""))
            except urllib.error.HTTPError as he:
                if he.code == 409:
                    sid = f"dup_{w['id']}"
                else:
                    raise
            c.execute(
                "INSERT OR REPLACE INTO strava_uploaded_workouts VALUES (?, ?, ?)",
                (w["id"], sid, datetime.datetime.now().isoformat()),
            )
            if sid:
                c.execute(
                    "INSERT OR IGNORE INTO strava_activities VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (sid, w["date_str"], w["exercise_type"], sport, round(dist_m / 1000.0, 2), float(w["duration_min"] or 0), float(w["calories"] or 0)),
                )
            uploaded_cnt += 1

        if cfg.get("upload_step_walks", True):
            min_steps = int(cfg.get("min_walk_steps", 7500))
            step_days = c.execute(
                "SELECT * FROM daily_activity WHERE steps >= ? ORDER BY date_str DESC LIMIT 7",
                (min_steps,),
            ).fetchall()
            for d in step_days:
                dk = d["date_str"]
                already_day = c.execute("SELECT 1 FROM strava_uploaded_step_days WHERE date_str=?", (dk,)).fetchone()
                has_workout = c.execute("SELECT 1 FROM workouts_log WHERE date_str=?", (dk,)).fetchone()
                if already_day or has_workout:
                    continue
                st_val = int(d["steps"])
                dist_m = round(float(d["dist_km"] or (st_val * 0.00076)) * 1000.0, 1)
                elapsed_sec = max(1800, int(round((st_val / 100.0) * 60)))
                payload = urllib.parse.urlencode({
                    "name": f"Daily Active Walk ({st_val:,} steps)",
                    "sport_type": "Walk",
                    "start_date_local": f"{dk}T17:00:00",
                    "elapsed_time": elapsed_sec,
                    "distance": dist_m,
                    "description": f"Daily PA90 step goal ({st_val:,} steps) synced via Shonga Health for Discovery Vitality.",
                }).encode("utf-8")
                req = urllib.request.Request(
                    STRAVA_ACT_URL,
                    data=payload,
                    headers={"Authorization": f"Bearer {token}"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    created = json.loads(resp.read().decode("utf-8"))
                sid = str(created.get("id", ""))
                c.execute(
                    "INSERT OR REPLACE INTO strava_uploaded_step_days VALUES (?, ?, ?, ?)",
                    (dk, st_val, sid, datetime.datetime.now().isoformat()),
                )
                uploaded_cnt += 1

        req_get = urllib.request.Request(
            STRAVA_LIST_URL,
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req_get, timeout=15) as resp:
            acts = json.loads(resp.read().decode("utf-8"))

        for act in reversed(acts):
            sid = str(act.get("id", ""))
            if not sid or c.execute("SELECT 1 FROM strava_activities WHERE strava_id=?", (sid,)).fetchone():
                continue
            dt_s = str(act.get("start_date_local") or act.get("start_date") or datetime.date.today().isoformat())
            d_key = dt_s[:10]
            st_hm = dt_s[11:16] if len(dt_s) >= 16 else "08:00"
            dist_km = round(float(act.get("distance", 0.0)) / 1000.0, 2)
            mins = round(float(act.get("moving_time", 0.0)) / 60.0, 1)
            kcal = round(float(act.get("calories") or act.get("kilojoules") or (dist_km * 62.0)), 1)
            sport = str(act.get("sport_type") or act.get("type") or "Workout")
            name = str(act.get("name") or sport)
            end_dt = datetime.datetime.strptime(f"{d_key} {st_hm}", "%Y-%m-%d %H:%M") + datetime.timedelta(minutes=mins)

            c.execute("INSERT INTO strava_activities VALUES (?, ?, ?, ?, ?, ?, ?)", (sid, d_key, name, sport, dist_km, mins, kcal))
            c.execute(
                "INSERT INTO workouts_log (date_str, exercise_type, start_time, end_time, duration_min, calories, steps, distance_km) "
                "VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                (d_key, name, st_hm, end_dt.strftime("%H:%M"), mins, kcal, dist_km),
            )
            if act.get("average_heartrate"):
                c.execute(
                    "INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Heart Rate', ?, 'Strava')",
                    (dt_s.replace("T", " ")[:19], round(float(act["average_heartrate"]))),
                )
            downloaded_cnt += 1

    return f"Strava Synced -> Uploaded {uploaded_cnt} workout(s) to Strava (Discovery Vitality) • Downloaded {downloaded_cnt}!"

def sync_strava_async(cb):
    def _w():
        try:
            msg = _run_strava_sync()
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            msg = f"Strava API HTTP {he.code}: {err_body[:180]}"
        except Exception as e:
            msg = f"Strava sync: {e}"
        cb(msg)
    threading.Thread(target=_w, daemon=True).start()
