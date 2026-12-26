import json
import datetime
from PySide6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QDialog, QFormLayout, QDoubleSpinBox, QComboBox, QLineEdit,
    QCheckBox, QDateEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QScrollArea
)
from PySide6.QtCore import Qt, QRectF, Signal, QDate
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QBrush
from shonga_health.database import get_conn

GOAL_METRICS = {
    "Weight (kg)": {"unit": "kg", "color": "#69f0ae", "mode": "weight_drop", "default_start": 132.0, "default_target": 84.0},
    "Steps": {"unit": "steps", "color": "#00e5ff", "mode": "sum_steps", "default_start": 0.0, "default_target": 8000.0},
    "Distance (km)": {"unit": "km", "color": "#40c4ff", "mode": "sum_dist", "default_start": 0.0, "default_target": 5.0},
    "Sleep (hrs)": {"unit": "hrs", "color": "#b388ff", "mode": "avg_sleep", "default_start": 0.0, "default_target": 8.0},
    "Systolic BP (mmHg)": {"unit": "mmHg", "color": "#ff5252", "mode": "target_max_bp_sys", "default_start": 150.0, "default_target": 120.0},
    "Diastolic BP (mmHg)": {"unit": "mmHg", "color": "#ff8a80", "mode": "target_max_bp_dia", "default_start": 95.0, "default_target": 80.0},
    "Heart Rate (bpm)": {"unit": "bpm", "color": "#1de9b6", "mode": "target_max_hr", "default_start": 95.0, "default_target": 72.0},
    "SpO2 (%)": {"unit": "%", "color": "#64ffda", "mode": "min_spo2", "default_start": 94.0, "default_target": 98.0},
    "Dietary Calories (kcal)": {"unit": "kcal", "color": "#ffd54f", "mode": "sum_diet_kcal", "default_start": 0.0, "default_target": 2000.0},
    "Protein (g)": {"unit": "g", "color": "#ffe57f", "mode": "sum_protein", "default_start": 0.0, "default_target": 140.0},
    "Exercise Time (min)": {"unit": "min", "color": "#ff9100", "mode": "sum_ex_min", "default_start": 0.0, "default_target": 45.0},
    "Exercise Burn (kcal)": {"unit": "kcal", "color": "#ffab40", "mode": "sum_ex_kcal", "default_start": 0.0, "default_target": 400.0},
    "Workouts Count": {"unit": "sessions", "color": "#ea80fc", "mode": "count_workouts", "default_start": 0.0, "default_target": 1.0},
}

DEFAULT_GOAL_ITEMS = [
    {"id": "g_custom_wt", "title": "Target Weight 84kg", "scope": "Custom", "metric": "Weight (kg)", "start_val": 132.0, "target_val": 84.0, "timed": False, "start_date": "2026-01-01", "end_date": "2026-12-31", "pinned": True},
    {"id": "g_daily_steps", "title": "Daily Steps", "scope": "Daily", "metric": "Steps", "start_val": 0.0, "target_val": 8000.0, "timed": False, "start_date": "", "end_date": "", "pinned": True},
    {"id": "g_daily_sleep", "title": "Daily Sleep", "scope": "Daily", "metric": "Sleep (hrs)", "start_val": 0.0, "target_val": 8.0, "timed": False, "start_date": "", "end_date": "", "pinned": True},
    {"id": "g_daily_bp", "title": "Systolic BP Goal", "scope": "Daily", "metric": "Systolic BP (mmHg)", "start_val": 150.0, "target_val": 120.0, "timed": False, "start_date": "", "end_date": "", "pinned": True},
    {"id": "g_daily_ex", "title": "Exercise Burn", "scope": "Daily", "metric": "Exercise Burn (kcal)", "start_val": 0.0, "target_val": 400.0, "timed": False, "start_date": "", "end_date": "", "pinned": True},
    {"id": "g_month_steps", "title": "Monthly Steps", "scope": "Monthly", "metric": "Steps", "start_val": 0.0, "target_val": 200000.0, "timed": False, "start_date": "", "end_date": "", "pinned": True},
    {"id": "g_year_dist", "title": "Yearly Distance", "scope": "Yearly", "metric": "Distance (km)", "start_val": 0.0, "target_val": 1000.0, "timed": False, "start_date": "", "end_date": "", "pinned": True},
]

def ensure_settings_table():
    with get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, val TEXT NOT NULL)")

def load_goal_items() -> list[dict]:
    ensure_settings_table()
    with get_conn() as c:
        row = c.execute("SELECT val FROM app_settings WHERE key='user_goal_items_v2'").fetchone()
    if row:
        try:
            items = json.loads(row["val"])
            if isinstance(items, list):
                return items
        except Exception:
            pass
    save_goal_items(DEFAULT_GOAL_ITEMS)
    return [dict(x) for x in DEFAULT_GOAL_ITEMS]

def save_goal_items(items: list[dict]):
    ensure_settings_table()
    with get_conn() as c:
        c.execute("INSERT OR REPLACE INTO app_settings (key, val) VALUES ('user_goal_items_v2', ?)", (json.dumps(items),))

def evaluate_goal_progress(item: dict, ref_date_str: str) -> tuple[float, str, str]:
    metric = item.get("metric", "Steps")
    meta = GOAL_METRICS.get(metric, GOAL_METRICS["Steps"])
    mode = meta["mode"]
    unit = meta["unit"]
    scope = item.get("scope", "Daily")
    start_val = float(item.get("start_val", 0.0))
    target_val = float(item.get("target_val", 1.0))

    if scope == "Daily":
        d_from, d_to = ref_date_str, ref_date_str
        badge = "DAILY"
    elif scope == "Monthly":
        d_from, d_to = f"{ref_date_str[:7]}-01", f"{ref_date_str[:7]}-31"
        badge = "MONTHLY"
    elif scope == "Yearly":
        d_from, d_to = f"{ref_date_str[:4]}-01-01", f"{ref_date_str[:4]}-12-31"
        badge = "YEARLY"
    else:
        if item.get("timed") and item.get("start_date") and item.get("end_date"):
            d_from, d_to = item["start_date"], item["end_date"]
            badge = f"CUSTOM • {d_to}"
        else:
            d_from, d_to = "2000-01-01", ref_date_str
            badge = "ALL-TIME"

    cur = None
    with get_conn() as c:
        if mode == "weight_drop":
            r = c.execute("SELECT value FROM vitals_log WHERE metric_type='Weight' AND substr(timestamp,1,10)<=? ORDER BY timestamp DESC LIMIT 1", (d_to,)).fetchone()
            cur = float(r["value"]) if r else None
        elif mode == "sum_steps":
            r = c.execute("SELECT COALESCE(SUM(steps), 0) AS v FROM daily_activity WHERE date_str>=? AND date_str<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])
        elif mode == "sum_dist":
            r = c.execute("SELECT COALESCE(SUM(dist_km), 0) AS v FROM daily_activity WHERE date_str>=? AND date_str<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])
        elif mode == "avg_sleep":
            r = c.execute("SELECT AVG(sleep_hrs) AS v FROM sleep_log WHERE date_str>=? AND date_str<=? AND sleep_hrs>0", (d_from, d_to)).fetchone()
            cur = float(r["v"]) if r and r["v"] is not None else 0.0
        elif mode == "target_max_bp_sys":
            r = c.execute("SELECT AVG(systolic) AS v FROM blood_pressure WHERE substr(timestamp,1,10)>=? AND substr(timestamp,1,10)<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"]) if r and r["v"] is not None else None
        elif mode == "target_max_bp_dia":
            r = c.execute("SELECT AVG(diastolic) AS v FROM blood_pressure WHERE substr(timestamp,1,10)>=? AND substr(timestamp,1,10)<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"]) if r and r["v"] is not None else None
        elif mode == "target_max_hr":
            r = c.execute("SELECT AVG(value) AS v FROM vitals_log WHERE metric_type IN ('Heart Rate','HR','Resting HR') AND substr(timestamp,1,10)>=? AND substr(timestamp,1,10)<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"]) if r and r["v"] is not None else None
        elif mode == "min_spo2":
            r = c.execute("SELECT AVG(value) AS v FROM vitals_log WHERE metric_type='SpO2' AND substr(timestamp,1,10)>=? AND substr(timestamp,1,10)<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"]) if r and r["v"] is not None else None
        elif mode == "sum_diet_kcal":
            r = c.execute("SELECT COALESCE(SUM(kcal), 0) AS v FROM meals_log WHERE substr(timestamp,1,10)>=? AND substr(timestamp,1,10)<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])
        elif mode == "sum_protein":
            r = c.execute("SELECT COALESCE(SUM(protein), 0) AS v FROM meals_log WHERE substr(timestamp,1,10)>=? AND substr(timestamp,1,10)<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])
        elif mode == "sum_ex_min":
            r = c.execute("SELECT COALESCE(SUM(duration_min), 0) AS v FROM workouts_log WHERE date_str>=? AND date_str<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])
        elif mode == "sum_ex_kcal":
            r = c.execute("SELECT COALESCE(SUM(calories), 0) AS v FROM workouts_log WHERE date_str>=? AND date_str<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])
        elif mode == "count_workouts":
            r = c.execute("SELECT COUNT(*) AS v FROM workouts_log WHERE date_str>=? AND date_str<=?", (d_from, d_to)).fetchone()
            cur = float(r["v"])

    if cur is None:
        return 0.0, f"No data / {target_val:g} {unit}", badge

    if mode == "weight_drop":
        if abs(start_val - target_val) > 0.05:
            pct = ((start_val - cur) / (start_val - target_val)) * 100.0
        else:
            pct = 100.0 if cur <= target_val else max(0.0, (target_val / cur) * 100.0)
        sub = f"{cur:.1f} -> {target_val:g} {unit}"
    elif mode in ("target_max_bp_sys", "target_max_bp_dia", "target_max_hr"):
        if cur <= target_val:
            pct = 100.0
        elif start_val > target_val:
            pct = ((start_val - cur) / (start_val - target_val)) * 100.0
        else:
            pct = max(0.0, 100.0 - (cur - target_val) * 2.5)
        sub = f"{cur:.0f} / {target_val:g} {unit}"
    else:
        pct = (cur / max(0.001, target_val)) * 100.0
        sub = f"{cur:,.0f} / {target_val:,.0f} {unit}" if target_val >= 20 else f"{cur:.1f} / {target_val:g} {unit}"

    return max(0.0, min(100.0, pct)), sub, badge

class _CircularGoalWheel(QWidget):
    def __init__(self, title: str, badge: str, color_hex: str, parent=None):
        super().__init__(parent)
        self.title = title
        self.badge = badge
        self.color = QColor(color_hex)
        self.pct = 0.0
        self.sub_text = "--"
        self.setMinimumSize(148, 134)
        self.setMaximumHeight(140)

    def set_progress(self, pct: float, sub_text: str):
        self.pct = max(0.0, min(100.0, float(pct)))
        self.sub_text = sub_text
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.setBrush(QColor(16, 21, 30, 185))
        p.drawRoundedRect(2, 2, w - 4, h - 4, 11, 11)

        p.setPen(self.color)
        p.setFont(QFont("Sans Serif", 9, QFont.Bold))
        p.drawText(QRectF(5, 5, w - 10, 15), Qt.AlignCenter, self.title[:18])

        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Sans Serif", 7, QFont.Bold))
        p.drawText(QRectF(5, 19, w - 10, 13), Qt.AlignCenter, self.badge[:20])

        ring_sz = min(w - 42, h - 56)
        rx = (w - ring_sz) / 2.0
        ry = 34.0
        rect = QRectF(rx, ry, ring_sz, ring_sz)

        p.setPen(QPen(QColor(255, 255, 255, 34), 6.5, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 0, 360 * 16)

        p.setPen(QPen(self.color, 6.5, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 90 * 16, int(-self.pct * 3.6 * 16))

        p.setPen(QColor("#ffffff"))
        p.setFont(QFont("Sans Serif", 11, QFont.Bold))
        p.drawText(rect, Qt.AlignCenter, f"{int(round(self.pct))}%")

        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Sans Serif", 8))
        p.drawText(QRectF(4, h - 20, w - 8, 16), Qt.AlignCenter, self.sub_text)

class GoalsDashboardBar(QFrame):
    manageRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            GoalsDashboardBar {
                background-color: rgba(18, 24, 35, 200);
                border: 1px solid rgba(0, 229, 255, 80);
                border-radius: 14px;
            }
        """)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(6)
        lbl = QLabel("GOAL\nWHEELS")
        lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #00e5ff; background: transparent;")
        btn = QPushButton("Manage Goals")
        btn.setStyleSheet("background-color: #00acc1; color: #ffffff; font-weight: bold; font-size: 12px; border-radius: 6px; padding: 6px 10px;")
        btn.clicked.connect(self.manageRequested.emit)
        left.addWidget(lbl)
        left.addWidget(btn)
        left.addStretch()
        outer.addLayout(left)

        self.wheel_box = QHBoxLayout()
        self.wheel_box.setSpacing(10)
        outer.addLayout(self.wheel_box, 1)

    def refresh_for_date(self, d_str: str):
        while self.wheel_box.count():
            child = self.wheel_box.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        items = [it for it in load_goal_items() if it.get("pinned", True)]
        if not items:
            empty = QLabel("No active goal wheels pinned — open 'Goals' from the top-right menu to add goals.")
            empty.setStyleSheet("color: #94a3b8; font-size: 14px;")
            self.wheel_box.addWidget(empty)
            return

        for it in items:
            meta = GOAL_METRICS.get(it.get("metric", "Steps"), GOAL_METRICS["Steps"])
            pct, sub, badge = evaluate_goal_progress(it, d_str)
            wheel = _CircularGoalWheel(it.get("title", it["metric"]), badge, meta["color"])
            wheel.set_progress(pct, sub)
            self.wheel_box.addWidget(wheel, 1)

class GoalsManagementPage(QWidget):
    def __init__(self, on_back, on_goals_changed, parent=None):
        super().__init__(parent)
        self.on_back = on_back
        self.on_goals_changed = on_goals_changed
        self.setStyleSheet("background: transparent;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 18)
        lay.setSpacing(14)

        top = QHBoxLayout()
        btn_back = QPushButton("<- Back to Dashboard")
        btn_back.clicked.connect(self.on_back)
        hdr = QLabel("Goals Manager — Daily, Monthly, Yearly & Custom Goals")
        hdr.setStyleSheet("font-size: 23px; font-weight: bold; color: #00e5ff;")
        top.addWidget(btn_back)
        top.addWidget(hdr)
        top.addStretch()
        lay.addLayout(top)

        builder = QFrame()
        builder.setStyleSheet("background-color: rgba(20, 26, 36, 205); border: 1px solid rgba(255,255,255,40); border-radius: 12px;")
        b_lay = QVBoxLayout(builder)
        b_lay.setContentsMargins(16, 14, 16, 14)
        b_lay.setSpacing(10)

        b_hdr = QLabel("Create New Goal (Any Metric • Daily / Monthly / Yearly / Custom Timed or Untimed)")
        b_hdr.setStyleSheet("font-size: 17px; font-weight: bold; color: #69f0ae;")
        b_lay.addWidget(b_hdr)

        row1 = QHBoxLayout()
        self.in_title = QLineEdit()
        self.in_title.setPlaceholderText("Goal Title (e.g. Drop to 84kg from 132kg)")
        self.in_scope = QComboBox()
        self.in_scope.addItems(["Daily", "Monthly", "Yearly", "Custom"])
        self.in_scope.currentTextChanged.connect(self._on_scope_changed)
        self.in_metric = QComboBox()
        self.in_metric.addItems(list(GOAL_METRICS.keys()))
        self.in_metric.currentTextChanged.connect(self._on_metric_changed)

        row1.addWidget(QLabel("Title:"))
        row1.addWidget(self.in_title, 2)
        row1.addWidget(QLabel("Category:"))
        row1.addWidget(self.in_scope, 1)
        row1.addWidget(QLabel("Element:"))
        row1.addWidget(self.in_metric, 1)
        b_lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.in_start = QDoubleSpinBox(); self.in_start.setRange(0, 10000000); self.in_start.setDecimals(1); self.in_start.setValue(132.0)
        self.in_target = QDoubleSpinBox(); self.in_target.setRange(0.1, 10000000); self.in_target.setDecimals(1); self.in_target.setValue(84.0)
        self.chk_timed = QCheckBox("Timed Custom Goal")
        self.chk_timed.setStyleSheet("color: #ffd54f; font-weight: bold; font-size: 15px;")
        self.chk_timed.toggled.connect(self._toggle_dates)
        self.dt_start = QDateEdit(QDate.currentDate()); self.dt_start.setCalendarPopup(True); self.dt_start.setDisplayFormat("yyyy-MM-dd")
        self.dt_end = QDateEdit(QDate.currentDate().addMonths(6)); self.dt_end.setCalendarPopup(True); self.dt_end.setDisplayFormat("yyyy-MM-dd")

        btn_add = QPushButton("+ Add Goal")
        btn_add.setStyleSheet("background-color: #00c853; color: #ffffff; font-weight: bold; padding: 8px 18px; border-radius: 7px;")
        btn_add.clicked.connect(self._add_goal)

        row2.addWidget(QLabel("Start Value:"))
        row2.addWidget(self.in_start)
        row2.addWidget(QLabel("Target Value:"))
        row2.addWidget(self.in_target)
        row2.addWidget(self.chk_timed)
        row2.addWidget(QLabel("From:"))
        row2.addWidget(self.dt_start)
        row2.addWidget(QLabel("To:"))
        row2.addWidget(self.dt_end)
        row2.addWidget(btn_add)
        b_lay.addLayout(row2)
        lay.addWidget(builder)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Title", "Category", "Element", "Start -> Target", "Timing", "Completion", "Top Wheel", "Action"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setStyleSheet("""
            QTableWidget { background-color: rgba(18, 24, 34, 215); color: #f8fafc; gridline-color: rgba(255,255,255,30); font-size: 15px; border-radius: 10px; }
            QHeaderView::section { background-color: #1e293b; color: #00e5ff; font-weight: bold; padding: 8px; border: none; }
        """)
        lay.addWidget(self.table, 1)

        self._on_scope_changed(self.in_scope.currentText())
        self.reload()

    def _on_scope_changed(self, scope: str):
        is_custom = (scope == "Custom")
        self.chk_timed.setEnabled(is_custom)
        if not is_custom:
            self.chk_timed.setChecked(False)
        self._toggle_dates(self.chk_timed.isChecked())

    def _toggle_dates(self, enabled: bool):
        self.dt_start.setEnabled(enabled)
        self.dt_end.setEnabled(enabled)

    def _on_metric_changed(self, metric: str):
        meta = GOAL_METRICS.get(metric, GOAL_METRICS["Steps"])
        self.in_start.setValue(meta["default_start"])
        self.in_target.setValue(meta["default_target"])

    def _add_goal(self):
        metric = self.in_metric.currentText()
        scope = self.in_scope.currentText()
        title = self.in_title.text().strip() or f"{scope} {metric}"
        items = load_goal_items()
        items.append({
            "id": f"g_{int(datetime.datetime.now().timestamp() * 1000)}",
            "title": title,
            "scope": scope,
            "metric": metric,
            "start_val": self.in_start.value(),
            "target_val": self.in_target.value(),
            "timed": bool(scope == "Custom" and self.chk_timed.isChecked()),
            "start_date": self.dt_start.date().toString("yyyy-MM-dd"),
            "end_date": self.dt_end.date().toString("yyyy-MM-dd"),
            "pinned": True,
        })
        save_goal_items(items)
        self.in_title.clear()
        self.reload()
        self.on_goals_changed()

    def _toggle_pin(self, idx: int):
        items = load_goal_items()
        if 0 <= idx < len(items):
            items[idx]["pinned"] = not items[idx].get("pinned", True)
            save_goal_items(items)
            self.reload()
            self.on_goals_changed()

    def _delete_goal(self, idx: int):
        items = load_goal_items()
        if 0 <= idx < len(items):
            items.pop(idx)
            save_goal_items(items)
            self.reload()
            self.on_goals_changed()

    def reload(self):
        items = load_goal_items()
        today_s = datetime.date.today().strftime("%Y-%m-%d")
        self.table.setRowCount(len(items))
        for r_i, it in enumerate(items):
            pct, sub, _ = evaluate_goal_progress(it, today_s)
            timing = f"{it['start_date']} -> {it['end_date']}" if it.get("timed") else ("Untimed / All-Time" if it.get("scope") == "Custom" else it.get("scope", "Daily"))
            vals = [
                it.get("title", ""),
                it.get("scope", "Daily"),
                it.get("metric", ""),
                f"{it.get('start_val', 0):g} -> {it.get('target_val', 0):g}",
                timing,
                f"{int(round(pct))}%  ({sub})",
            ]
            for c_i, v in enumerate(vals):
                cell = QTableWidgetItem(str(v))
                cell.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r_i, c_i, cell)

            btn_pin = QPushButton("Shown" if it.get("pinned", True) else "Hidden")
            btn_pin.setStyleSheet(f"background-color: {'#0284c7' if it.get('pinned', True) else '#475569'}; color: #fff; font-weight: bold; padding: 4px 8px; border-radius: 5px;")
            btn_pin.clicked.connect(lambda _, i=r_i: self._toggle_pin(i))
            self.table.setCellWidget(r_i, 6, btn_pin)

            btn_del = QPushButton("Delete")
            btn_del.setStyleSheet("background-color: #b71c1c; color: #fff; font-weight: bold; padding: 4px 8px; border-radius: 5px;")
            btn_del.clicked.connect(lambda _, i=r_i: self._delete_goal(i))
            self.table.setCellWidget(r_i, 7, btn_del)
