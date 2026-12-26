import os, json, datetime, subprocess, threading
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QPushButton,
    QComboBox, QSpinBox, QTabWidget, QWidget, QLineEdit, QFileDialog,
    QTextEdit, QApplication, QCheckBox, QFrame
)
from PySide6.QtCore import Qt, Signal, QObject
from PySide6.QtGui import QFontDatabase
from shonga_health.database import get_conn
from shonga_health.goals_widget import ensure_settings_table
from shonga_health.nutrition_ai import search_local_foods, search_open_food_facts_async
from shonga_health.meds_ai import search_local_meds, search_online_meds_async
from shonga_health.ai_importer import import_health_file_async
from shonga_health.pa90_ble import sync_pa90_async
from shonga_health.sensors_sync import load_strava_cfg, save_strava_cfg, authorize_strava_oauth_async, sync_strava_async

SMARTWATCH_PROFILES = {
    "Polaroid Boost (via Smart-Time Pro App)": {
        "companion": "Smart-Time Pro (Android / iOS)",
        "protocol": "Smart-Time Pro Export -> Auto-Folder / Health Connect Bridge",
        "guide": (
            "1. Polaroid Boost watches pair with the 'Smart-Time Pro' phone app over proprietary BLE GATT.\n"
            "2. Open Smart-Time Pro on your phone -> Profile / Health Sync -> Export Activity, Sleep & Heart Rate (CSV/XLSX) "
            "or sync via Google Health Connect / Apple Health.\n"
            "3. Point the Sync Folder below to your phone sync directory (e.g., ~/Downloads or KDE Connect folder) and click 'Sync Smartwatch Data Now'."
        ),
    },
    "Garmin Watch (Forerunner / Venu / Fenix)": {
        "companion": "Garmin Connect",
        "protocol": "Garmin Connect FIT / CSV / TCX Export",
        "guide": "Export daily summary CSV or FIT/TCX activities from Garmin Connect and sync from your watch sync folder.",
    },
    "Samsung Galaxy Watch": {
        "companion": "Samsung Health",
        "protocol": "Samsung Health CSV Data Download",
        "guide": "In Samsung Health -> Settings -> Download Personal Data, then select the exported folder below.",
    },
    "Apple Watch": {
        "companion": "Apple Health",
        "protocol": "Apple Health export.xml / CSV",
        "guide": "Export health data from the iPhone Health app and import into Shonga Health.",
    },
    "Huawei Watch / Band": {
        "companion": "Huawei Health",
        "protocol": "Huawei Health Data Export",
        "guide": "Request/export activity and heart rate logs from Huawei Health and sync below.",
    },
    "Amazfit / Zepp Watch": {
        "companion": "Zepp App",
        "protocol": "Zepp CSV / GPX Export",
        "guide": "Export activity and sleep CSV files from the Zepp app and sync below.",
    },
    "Fitbit / Google Pixel Watch": {
        "companion": "Fitbit App / Health Connect",
        "protocol": "Fitbit JSON / CSV Archive",
        "guide": "Download your Fitbit daily logs and sync from the selected folder.",
    },
    "Xiaomi Mi Band / Redmi Watch": {
        "companion": "Mi Fitness / Zepp Life",
        "protocol": "Mi Fitness CSV Export",
        "guide": "Export daily activity, sleep, and heart rate CSV logs from Mi Fitness and sync below.",
    },
}

def load_app_font_prefs() -> tuple[str, int]:
    ensure_settings_table()
    with get_conn() as c:
        row = c.execute("SELECT val FROM app_settings WHERE key='ui_font'").fetchone()
    if row:
        try:
            d = json.loads(row["val"])
            return d.get("family", ""), int(d.get("size_pt", 11))
        except Exception:
            pass
    return "", 11

def save_app_font_prefs(family: str, size_pt: int):
    ensure_settings_table()
    with get_conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO app_settings (key, val) VALUES ('ui_font', ?)",
            (json.dumps({"family": family, "size_pt": size_pt}),)
        )

def apply_saved_font_to_app():
    fam, sz = load_app_font_prefs()
    app = QApplication.instance()
    if app and (fam or sz != 11):
        f = app.font()
        if fam:
            f.setFamily(fam)
        f.setPointSize(max(8, min(22, sz)))
        app.setFont(f)

def load_device_prefs() -> dict:
    ensure_settings_table()
    with get_conn() as c:
        row = c.execute("SELECT val FROM app_settings WHERE key='device_sync'").fetchone()
    if row:
        try:
            return json.loads(row["val"])
        except Exception:
            pass
    return {
        "watch_model": "Polaroid Boost (via Smart-Time Pro App)",
        "companion_app": "Smart-Time Pro",
        "phone_sync_dir": os.path.expanduser("~/Downloads"),
    }

def save_device_prefs(prefs: dict):
    ensure_settings_table()
    with get_conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO app_settings (key, val) VALUES ('device_sync', ?)",
            (json.dumps(prefs),)
        )

class _SyncBridge(QObject):
    msg_sig = Signal(str)
class SettingsDialog(QDialog):
    fontChanged = Signal()
    dataSynced = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Shonga Health Suite — Settings & Device Sync")
        self.resize(820, 580)
        self.setStyleSheet("""
            QDialog { background-color: #141821; color: #f8fafc; }
            QLabel { color: #e2e8f0; font-size: 15px; }
            QTabWidget::pane { border: 1px solid #2d3748; border-radius: 8px; background: #181e29; }
            QTabBar::tab {
                background: #202837; color: #cbd5e1; padding: 10px 18px;
                font-weight: bold; font-size: 14px; border-top-left-radius: 6px; border-top-right-radius: 6px;
            }
            QTabBar::tab:selected { background: #00acc1; color: #0b1016; }
            QComboBox, QSpinBox, QLineEdit, QTextEdit {
                background-color: #222938; color: #ffffff;
                border: 1px solid #3a4559; border-radius: 6px; padding: 8px 12px; font-size: 15px;
            }
            QPushButton {
                background-color: #00e5ff; color: #0b1016; font-weight: bold;
                border-radius: 6px; padding: 9px 16px; font-size: 15px;
            }
            QPushButton:hover { background-color: #4dd0e1; }
        """)

        self.bridge = _SyncBridge()
        self.bridge.msg_sig.connect(self._append_log)
        self.bridge.msg_sig.connect(lambda m: self.gdrive_status_lbl.setText(m) if hasattr(self, 'gdrive_status_lbl') and ('Google Drive' in m or 'Backup' in m) else None)

        lay = QVBoxLayout(self)
        hdr = QLabel("⚙  Application Settings, Databases & Smartwatch Integration")
        hdr.setStyleSheet("font-size: 21px; font-weight: bold; color: #00e5ff;")
        lay.addWidget(hdr)

        tabs = QTabWidget()
        tabs.addTab(self._build_font_tab(), "1. App Font & Display")
        tabs.addTab(self._build_db_tab(), "2. Dietary & Meds Databases")
        tabs.addTab(self._build_device_tab(), "3. Phone & Smartwatch Sync")
        tabs.addTab(self._build_strava_tab(), "4. Strava & Discovery Vitality")
        lay.addWidget(tabs, 1)

        bot = QHBoxLayout()
        self.gdrive_status_lbl = QLabel("Daily Google Drive backup scheduled (20:00)")
        self.gdrive_status_lbl.setStyleSheet("color: #94a3b8; font-size: 13px;")
        btn_gdrive = QPushButton("☁️ Backup to Google Drive Now")
        btn_gdrive.setStyleSheet("background-color: #1e88e5; color: #ffffff; font-weight: bold;")
        btn_gdrive.clicked.connect(self._run_gdrive_backup)
        bot.addWidget(btn_gdrive)
        bot.addWidget(self.gdrive_status_lbl, 1)
        btn_close = QPushButton("Close Settings")
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        lay.addLayout(bot)

    def _build_font_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 18, 18, 18)
        v.setSpacing(14)

        fam, sz = load_app_font_prefs()
        form = QFormLayout()
        self.font_combo = QComboBox()
        fams = ["System Default"] + sorted(QFontDatabase.families())
        self.font_combo.addItems(fams)
        if fam and fam in fams:
            self.font_combo.setCurrentText(fam)

        self.size_spin = QSpinBox()
        self.size_spin.setRange(8, 22)
        self.size_spin.setValue(sz)
        self.size_spin.setSuffix(" pt")

        form.addRow("Application Font Family:", self.font_combo)
        form.addRow("Base Text Size:", self.size_spin)
        v.addLayout(form)

        btn_apply = QPushButton("Apply Font Across Entire App")
        btn_apply.clicked.connect(self._apply_font)
        v.addWidget(btn_apply)

        self.font_status = QLabel("Adjusting font updates menus, tables, cards, and dialogs immediately.")
        self.font_status.setStyleSheet("color: #94a3b8;")
        v.addWidget(self.font_status)
        v.addStretch()
        return w

    def _apply_font(self):
        chosen = self.font_combo.currentText()
        fam = "" if chosen == "System Default" else chosen
        sz = self.size_spin.value()
        save_app_font_prefs(fam, sz)
        apply_saved_font_to_app()
        self.font_status.setText(f"Saved font: {chosen} at {sz} pt.")
        self.fontChanged.emit()

    def _build_db_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 18, 18, 18)
        v.setSpacing(12)

        f_cnt = len(search_local_foods(""))
        m_cnt = len(search_local_meds(""))
        self.db_counts_lbl = QLabel(f"Offline Dietary Foods Cached: {f_cnt} items   |   Offline Medications Cached: {m_cnt} items")
        self.db_counts_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffd54f;")
        v.addWidget(self.db_counts_lbl)

        row1 = QHBoxLayout()
        self.food_seed_in = QLineEdit()
        self.food_seed_in.setPlaceholderText("Download food category into offline DB (e.g., chicken, yogurt, rice, fruit)...")
        btn_dl_food = QPushButton("Download Food Pack")
        btn_dl_food.clicked.connect(self._download_food_pack)
        row1.addWidget(self.food_seed_in, 1); row1.addWidget(btn_dl_food)
        v.addLayout(row1)

        row2 = QHBoxLayout()
        self.med_seed_in = QLineEdit()
        self.med_seed_in.setPlaceholderText("Download drug/company pack into offline DB (e.g., amlodipine, perindopril, pfizer)...")
        btn_dl_med = QPushButton("Download Meds Pack")
        btn_dl_med.clicked.connect(self._download_med_pack)
        row2.addWidget(self.med_seed_in, 1); row2.addWidget(btn_dl_med)
        v.addLayout(row2)

        self.db_log = QTextEdit()
        self.db_log.setReadOnly(True)
        self.db_log.setPlaceholderText("Database update status log...")
        v.addWidget(self.db_log, 1)
        return w

    def _append_log(self, msg: str):
        if hasattr(self, "db_log"):
            self.db_log.append(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}")
            self.db_counts_lbl.setText(
                f"Offline Dietary Foods Cached: {len(search_local_foods(''))} items   |   "
                f"Offline Medications Cached: {len(search_local_meds(''))} items"
            )
        if hasattr(self, "sync_log"):
            self.sync_log.append(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}")

    def _download_food_pack(self):
        q = self.food_seed_in.text().strip() or "healthy food"
        self._append_log(f"Downloading dietary records for '{q}' from OpenFoodFacts...")
        search_open_food_facts_async(
            q,
            lambda res, err: self.bridge.msg_sig.emit(err if err else f"Saved {len(res)} food items for '{q}' to offline database.")
        )

    def _download_med_pack(self):
        q = self.med_seed_in.text().strip() or "amlodipine"
        self._append_log(f"Downloading medication records for '{q}' from OpenFDA...")
        search_online_meds_async(
            q,
            lambda res, err: self.bridge.msg_sig.emit(err if err else f"Saved {len(res)} medications for '{q}' to offline database.")
        )

    def _build_device_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(10)

        prefs = load_device_prefs()
        form = QFormLayout()

        self.watch_combo = QComboBox()
        self.watch_combo.addItems(list(SMARTWATCH_PROFILES.keys()))
        if prefs.get("watch_model") in SMARTWATCH_PROFILES:
            self.watch_combo.setCurrentText(prefs["watch_model"])
        self.watch_combo.currentTextChanged.connect(self._on_watch_changed)

        self.app_combo = QComboBox()
        self.app_combo.setEditable(True)
        self.app_combo.addItems([
            "Smart-Time Pro (Polaroid Boost)",
            "KDE Connect + Smart-Time Pro Bridge",
            "Google Health Connect",
            "Garmin Connect",
            "Samsung Health",
            "Apple Health",
            "Huawei Health",
            "Zepp / Mi Fitness",
        ])
        if prefs.get("companion_app"):
            self.app_combo.setCurrentText(prefs["companion_app"])

        dir_row = QHBoxLayout()
        self.sync_dir_in = QLineEdit(prefs.get("phone_sync_dir") or os.path.expanduser("~/Downloads"))
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._pick_sync_dir)
        dir_row.addWidget(self.sync_dir_in, 1); dir_row.addWidget(btn_browse)

        form.addRow("Smartwatch Model:", self.watch_combo)
        form.addRow("Companion Phone App:", self.app_combo)
        form.addRow("Phone / Watch Sync Folder:", dir_row)
        v.addLayout(form)

        self.guide_lbl = QLabel()
        self.guide_lbl.setWordWrap(True)
        self.guide_lbl.setStyleSheet("background-color: #202837; color: #ffd54f; padding: 10px; border-radius: 6px; font-size: 13.5px;")
        v.addWidget(self.guide_lbl)

        act_row = QHBoxLayout()
        btn_save_dev = QPushButton("Save Device Profile")
        btn_save_dev.clicked.connect(self._save_device)
        btn_ble_pa90 = QPushButton("📡 Direct BLE Sync (PA90 Watch)")
        btn_ble_pa90.setStyleSheet("background-color: #00e5ff; color: #0b1016;")
        btn_ble_pa90.clicked.connect(self._run_pa90_ble)
        btn_sync_now = QPushButton("🔄 Sync Folder")
        btn_sync_now.setStyleSheet("background-color: #1de9b6; color: #0b1016;")
        btn_sync_now.clicked.connect(self._run_device_sync)
        act_row.addWidget(btn_save_dev)
        act_row.addWidget(btn_ble_pa90, 1)
        act_row.addWidget(btn_sync_now)
        v.addLayout(act_row)

        scfg = load_strava_cfg()
        strava_box = QFrame()
        strava_box.setStyleSheet("background-color: rgba(252, 76, 2, 24); border: 1px solid rgba(252, 76, 2, 120); border-radius: 10px;")
        sl = QVBoxLayout(strava_box)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(8)
        shdr = QLabel("🟠 Strava -> Discovery Vitality Bridge (Auto-Upload Watch Workouts)")
        shdr.setStyleSheet("font-size: 16px; font-weight: bold; color: #ff7043; border: none;")
        sl.addWidget(shdr)

        s_info = QLabel("1. Link Strava inside your Discovery Vitality app (Devices & Apps -> Strava).\n2. Create a free API App at https://strava.com (Authorization Callback Domain: localhost) and connect below:")
        s_info.setWordWrap(True)
        s_info.setStyleSheet("color: #e2e8f0; font-size: 13px; border: none;")
        sl.addWidget(s_info)

        s_row1 = QHBoxLayout()
        self.strava_cid = QLineEdit(str(scfg.get("client_id", ""))); self.strava_cid.setPlaceholderText("Strava Client ID")
        self.strava_sec = QLineEdit(str(scfg.get("client_secret", ""))); self.strava_sec.setPlaceholderText("Strava Client Secret"); self.strava_sec.setEchoMode(QLineEdit.Password)
        s_row1.addWidget(QLabel("Client ID:"))
        s_row1.addWidget(self.strava_cid, 1)
        s_row1.addWidget(QLabel("Secret:"))
        s_row1.addWidget(self.strava_sec, 1)
        sl.addLayout(s_row1)

        s_row2 = QHBoxLayout()
        self.chk_step_walks = QCheckBox("Auto-upload daily step goal (≥7,500 steps) as Walk")
        self.chk_step_walks.setChecked(bool(scfg.get("upload_step_walks", True)))
        self.chk_step_walks.setStyleSheet("color: #ffd54f; font-size: 13px; border: none;")
        btn_auth_strava = QPushButton("🔗 Connect Strava (Browser)")
        btn_auth_strava.setStyleSheet("background-color: #fc4c02; color: #ffffff; font-weight: bold;")
        btn_auth_strava.clicked.connect(self._connect_strava)
        btn_sync_strava = QPushButton("⬆️ Sync Strava Now")
        btn_sync_strava.setStyleSheet("background-color: #ff7043; color: #0b1016; font-weight: bold;")
        btn_sync_strava.clicked.connect(self._sync_strava_now)
        s_row2.addWidget(self.chk_step_walks, 1)
        s_row2.addWidget(btn_auth_strava)
        s_row2.addWidget(btn_sync_strava)
        sl.addLayout(s_row2)
        v.addWidget(strava_box)

        self.sync_log = QTextEdit()
        self.sync_log.setReadOnly(True)
        self.sync_log.setMaximumHeight(135)
        self.sync_log.setPlaceholderText("Smartwatch & phone sync activity log...")
        v.addWidget(self.sync_log)

        self._on_watch_changed(self.watch_combo.currentText())
        return w

    def _on_watch_changed(self, model_name: str):
        info = SMARTWATCH_PROFILES.get(model_name, {})
        if info:
            self.guide_lbl.setText(f"Integration Protocol ({info['protocol']}):\n{info['guide']}")

    def _pick_sync_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Select Phone / Smartwatch Sync Folder", self.sync_dir_in.text())
        if d:
            self.sync_dir_in.setText(d)

    def _save_device(self):
        save_device_prefs({
            "watch_model": self.watch_combo.currentText(),
            "companion_app": self.app_combo.currentText(),
            "phone_sync_dir": self.sync_dir_in.text().strip(),
        })
        self._append_log(f"Saved smartwatch profile: {self.watch_combo.currentText()} via {self.app_combo.currentText()}.")

    def _run_pa90_ble(self):
        sync_pa90_async(lambda msg: (self.bridge.msg_sig.emit(msg), self.dataSynced.emit()))

    def _run_device_sync(self):
        self._save_device()
        folder = self.sync_dir_in.text().strip()
        if not folder or not os.path.isdir(folder):
            self._append_log("Sync folder not found—please choose a valid folder.")
            return
        candidates = []
        for fn in os.listdir(folder):
            low = fn.lower()
            if low.endswith((".csv", ".docx")) and any(k in low for k in ("smart", "polaroid", "health", "watch", "fit", "step", "bp", "sleep", "shonga")):
                candidates.append(os.path.join(folder, fn))
        if not candidates:
            self._append_log(f"No Smart-Time Pro / smartwatch export files (.csv/.docx) found in {folder}. Export from Smart-Time Pro to this folder and click Sync.")
            return
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        latest = candidates[0]
        self._append_log(f"Importing latest smartwatch export: {os.path.basename(latest)}...")
        import_health_file_async(latest, lambda msg: (self.bridge.msg_sig.emit(msg), self.dataSynced.emit()))

    def _connect_strava(self):
        cfg = load_strava_cfg()
        cfg["client_id"] = self.strava_cid.text().strip()
        cfg["client_secret"] = self.strava_sec.text().strip()
        cfg["upload_step_walks"] = self.chk_step_walks.isChecked()
        save_strava_cfg(cfg)
        authorize_strava_oauth_async(cfg["client_id"], cfg["client_secret"], lambda m: self.bridge.msg_sig.emit(m))

    def _sync_strava_now(self):
        cfg = load_strava_cfg()
        if self.strava_cid.text().strip():
            cfg["client_id"] = self.strava_cid.text().strip()
        if self.strava_sec.text().strip():
            cfg["client_secret"] = self.strava_sec.text().strip()
        cfg["upload_step_walks"] = self.chk_step_walks.isChecked()
        save_strava_cfg(cfg)
        self._append_log("Syncing workouts with Strava -> Discovery Vitality...")
        sync_strava_async(lambda m: (self.bridge.msg_sig.emit(m), self.dataSynced.emit()))


    def _build_strava_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(12)

        scfg = load_strava_cfg()
        hdr = QLabel("🟠 Strava API & Discovery Vitality Integration (Google Account Login)")
        hdr.setStyleSheet("font-size: 18px; font-weight: bold; color: #ff7043;")
        v.addWidget(hdr)

        guide = QLabel(
            "• Discovery Vitality links directly to Strava (Discovery App -> Vitality -> Devices & Apps -> Strava).\n"
            "• Because you sign in to Strava with your Google Account, Strava uses OAuth browser login rather than a plain password.\n"
            "• Step 1: Visit https://strava.com (sign in with Google), create an app with Authorization Callback Domain: localhost.\n"
            "• Step 2: Enter your Google Login Email, Strava Client ID & Client Secret below, then click 'Sign In with Google / Strava'."
        )
        guide.setWordWrap(True)
        guide.setStyleSheet("background-color: rgba(252, 76, 2, 24); border: 1px solid rgba(252, 76, 2, 110); border-radius: 8px; padding: 10px; color: #f8fafc; font-size: 13px;")
        v.addWidget(guide)

        form = QFormLayout()
        form.setSpacing(9)

        self.st_google_email = QLineEdit(str(scfg.get("google_email", "")))
        self.st_google_email.setPlaceholderText("your.email@gmail.com (Google account used for Strava)")

        self.st_username = QLineEdit(str(scfg.get("strava_username", "")))
        self.st_username.setPlaceholderText("Strava Username / Display Name (auto-filled after login)")

        self.st_client_id = QLineEdit(str(scfg.get("client_id", "")))
        self.st_client_id.setPlaceholderText("Numeric Client ID from Strava API Settings")

        self.st_client_secret = QLineEdit(str(scfg.get("client_secret", "")))
        self.st_client_secret.setEchoMode(QLineEdit.Password)
        self.st_client_secret.setPlaceholderText("Client Secret from Strava API Settings")

        self.st_refresh_tok = QLineEdit(str(scfg.get("refresh_token", "")))
        self.st_refresh_tok.setEchoMode(QLineEdit.Password)
        self.st_refresh_tok.setPlaceholderText("Auto-populated via Google/Browser OAuth (or paste Refresh Token)")

        self.st_step_walks = QCheckBox("Auto-upload daily step goal (≥7,500 steps) as a Walk workout for Vitality points")
        self.st_step_walks.setChecked(bool(scfg.get("upload_step_walks", True)))
        self.st_step_walks.setStyleSheet("color: #ffd54f; font-weight: bold; font-size: 14px;")

        form.addRow("Google Login Email:", self.st_google_email)
        form.addRow("Strava Username:", self.st_username)
        form.addRow("Strava Client ID:", self.st_client_id)
        form.addRow("Strava Client Secret:", self.st_client_secret)
        form.addRow("OAuth Refresh Token:", self.st_refresh_tok)
        form.addRow("", self.st_step_walks)
        v.addLayout(form)

        status_txt = "✅ Connected (OAuth Refresh Token Saved)" if scfg.get("refresh_token") else "⚠️ Not Authorized Yet — Click 'Sign In with Google / Strava' below"
        self.st_status_lbl = QLabel(status_txt)
        self.st_status_lbl.setStyleSheet("color: #69f0ae; font-weight: bold; font-size: 14px;")
        v.addWidget(self.st_status_lbl)

        btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 Save Strava Credentials")
        btn_save.clicked.connect(self._save_strava_tab)

        btn_oauth = QPushButton("🔗 Sign In with Google / Strava")
        btn_oauth.setStyleSheet("background-color: #fc4c02; color: #ffffff; font-weight: bold;")
        btn_oauth.clicked.connect(self._oauth_strava_tab)

        btn_push = QPushButton("⬆️ Upload to Strava -> Discovery Now")
        btn_push.setStyleSheet("background-color: #00c853; color: #ffffff; font-weight: bold;")
        btn_push.clicked.connect(self._sync_strava_tab)

        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_oauth, 1)
        btn_row.addWidget(btn_push)
        v.addLayout(btn_row)

        self.strava_log = QTextEdit()
        self.strava_log.setReadOnly(True)
        self.strava_log.setMaximumHeight(95)
        self.strava_log.setPlaceholderText("Strava & Discovery Vitality upload status log...")
        self.bridge.msg_sig.connect(lambda m: self.strava_log.append(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {m}") if hasattr(self, "strava_log") else None)
        v.addWidget(self.strava_log)
        return w

    def _save_strava_tab(self):
        cfg = load_strava_cfg()
        cfg["google_email"] = self.st_google_email.text().strip()
        cfg["strava_username"] = self.st_username.text().strip()
        cfg["client_id"] = self.st_client_id.text().strip()
        cfg["client_secret"] = self.st_client_secret.text().strip()
        if self.st_refresh_tok.text().strip():
            cfg["refresh_token"] = self.st_refresh_tok.text().strip()
        cfg["upload_step_walks"] = self.st_step_walks.isChecked()
        save_strava_cfg(cfg)
        self.st_status_lbl.setText("✅ Strava settings saved!" if cfg.get("refresh_token") else "Saved credentials — click 'Sign In with Google / Strava' to authorize.")
        self.bridge.msg_sig.emit("Saved Strava & Discovery Vitality settings.")

    def _oauth_strava_tab(self):
        self._save_strava_tab()
        cfg = load_strava_cfg()
        def _done(msg: str):
            self.bridge.msg_sig.emit(msg)
            fresh = load_strava_cfg()
            if fresh.get("refresh_token"):
                self.st_refresh_tok.setText(fresh["refresh_token"])
                if fresh.get("strava_username"):
                    self.st_username.setText(fresh["strava_username"])
                self.st_status_lbl.setText(f"✅ Connected as {fresh.get('strava_username') or fresh.get('google_email') or 'Strava Athlete'}")
        authorize_strava_oauth_async(cfg["client_id"], cfg["client_secret"], _done, google_email=cfg.get("google_email", ""))

    def _sync_strava_tab(self):
        self._save_strava_tab()
        self.bridge.msg_sig.emit("Uploading PA90 workouts to Strava for Discovery Vitality...")
        sync_strava_async(lambda m: (self.bridge.msg_sig.emit(m), self.dataSynced.emit()))


    def _run_gdrive_backup(self):
        script = os.path.expanduser("~/.local/bin/backup-shonga-health.sh")
        if not os.path.isfile(script):
            self.gdrive_status_lbl.setText("⚠️ Backup script not found at ~/.local/bin/backup-shonga-health.sh")
            return
        self.gdrive_status_lbl.setText("Uploading SQLite snapshot & config to Google Drive...")
        def _worker():
            try:
                res = subprocess.run([script], capture_output=True, text=True, timeout=60)
                if res.returncode == 0:
                    msg = f"✅ Backed up to Google Drive ({datetime.datetime.now().strftime('%H:%M:%S')})"
                else:
                    msg = f"⚠️ Backup error: {(res.stderr or res.stdout).strip()[:100]}"
            except Exception as e:
                msg = f"⚠️ Backup failed: {e}"
            self.bridge.msg_sig.emit(msg)
        threading.Thread(target=_worker, daemon=True).start()
