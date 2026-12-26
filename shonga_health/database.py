APP_VERSION = "1.0-39"
import os, sqlite3, hashlib, secrets, datetime

DB_DIR = os.path.expanduser("~/.local/share/shonga-health")
DB_PATH = os.path.join(DB_DIR, "health.db")

def get_conn():
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT DEFAULT '',
            dob TEXT DEFAULT '1985-01-01',
            pw_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            sex TEXT DEFAULT 'Male',
            height_cm REAL DEFAULT 175.0,
            calorie_goal REAL DEFAULT 2000.0
        );
        CREATE TABLE IF NOT EXISTS daily_activity (
            date_str TEXT PRIMARY KEY,
            steps INTEGER DEFAULT 0,
            kcal_burned REAL DEFAULT 0.0,
            dist_km REAL DEFAULT 0.0,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS sleep_segments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_str TEXT NOT NULL,
            start_ts TEXT NOT NULL,
            end_ts TEXT NOT NULL,
            stage TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS steps_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            steps INTEGER DEFAULT 0,
            dist_km REAL DEFAULT 0.0,
            kcal_burned REAL DEFAULT 0.0,
            source TEXT DEFAULT 'Manual'
        );
        CREATE TABLE IF NOT EXISTS workouts_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_str TEXT NOT NULL,
            exercise_type TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            duration_min REAL DEFAULT 0.0,
            calories REAL DEFAULT 0.0,
            steps INTEGER DEFAULT 0,
            distance_km REAL DEFAULT 0.0
        );
        CREATE TABLE IF NOT EXISTS sleep_log (
            date_str TEXT PRIMARY KEY,
            sleep_hrs REAL DEFAULT 0.0,
            bed_time TEXT DEFAULT '22:30',
            wake_time TEXT DEFAULT '06:30',
            quality TEXT DEFAULT 'Good', deep_hrs REAL DEFAULT 0.0, light_hrs REAL DEFAULT 0.0, rem_hrs REAL DEFAULT 0.0, awake_hrs REAL DEFAULT 0.0,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS blood_pressure (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            systolic INTEGER NOT NULL,
            diastolic INTEGER NOT NULL,
            pulse INTEGER,
            context TEXT DEFAULT 'At Rest',
            source TEXT DEFAULT 'Manual'
        );
        CREATE TABLE IF NOT EXISTS vitals_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            metric_type TEXT NOT NULL,
            value REAL NOT NULL,
            source TEXT DEFAULT 'Manual'
        );
        CREATE TABLE IF NOT EXISTS meals_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            food_name TEXT NOT NULL,
            grams REAL NOT NULL,
            kcal REAL NOT NULL,
            protein REAL DEFAULT 0.0,
            carbs REAL DEFAULT 0.0,
            fat REAL DEFAULT 0.0
        );
        """)
        cols = [r["name"] for r in c.execute("PRAGMA table_info(users)").fetchall()]
        if "full_name" not in cols:
            c.execute("ALTER TABLE users ADD COLUMN full_name TEXT DEFAULT ''")
        if "dob" not in cols:
            c.execute("ALTER TABLE users ADD COLUMN dob TEXT DEFAULT '1985-01-01'")
        if "sex" not in cols:
            c.execute("ALTER TABLE users ADD COLUMN sex TEXT DEFAULT 'Male'")
        scols = [r["name"] for r in c.execute("PRAGMA table_info(sleep_log)").fetchall()]
        if "bed_time" not in scols:
            c.execute("ALTER TABLE sleep_log ADD COLUMN bed_time TEXT DEFAULT '22:30'")
        if "wake_time" not in scols:
            c.execute("ALTER TABLE sleep_log ADD COLUMN wake_time TEXT DEFAULT '06:30'")

def register_user(username: str, password: str, full_name: str = "", sex: str = "Male", height_cm: float = 175.0, dob: str = "1985-01-01"):
    uname = username.strip().lower()
    if len(uname) < 2 or len(password) < 4:
        return False, "Username (2+ chars) and password (4+ chars) required."
    salt = secrets.token_hex(16)
    pw_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    fname = full_name.strip() or uname.title()
    try:
        with get_conn() as c:
            c.execute("INSERT INTO users (username, full_name, sex, dob, pw_hash, salt, height_cm) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (uname, fname, sex, dob, pw_hash, salt, height_cm))
        return True, "Account created!"
    except sqlite3.IntegrityError:
        return False, "Username already exists."

def verify_user(username: str, password: str):
    uname = username.strip().lower()
    with get_conn() as c:
        row = c.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
    if not row:
        return None
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), row["salt"].encode(), 100_000).hex()
    return dict(row) if secrets.compare_digest(check, row["pw_hash"]) else None
