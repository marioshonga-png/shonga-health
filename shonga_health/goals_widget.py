import json
from PySide6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QDialog, QFormLayout, QDoubleSpinBox, QSpinBox
)
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QFont
from shonga_health.database import get_conn

DEFAULT_GOALS = {
    "target_weight_kg": 85.0,
    "start_weight_kg": 132.0,
    "target_sys": 120,
    "target_dia": 80,
    "target_sleep_hrs": 8.0,
    "target_diet_kcal": 2000.0,
    "target_ex_min": 45.0,
    "target_ex_kcal": 400.0,
}

def ensure_settings_table():
    with get_conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                val TEXT NOT NULL
            )
        """)

def load_goals() -> dict:
    ensure_settings_table()
    with get_conn() as c:
        row = c.execute("SELECT val FROM app_settings WHERE key='user_goals'").fetchone()
    if row:
        try:
            merged = dict(DEFAULT_GOALS)
            merged.update(json.loads(row["val"]))
            return merged
        except Exception:
            pass
    return dict(DEFAULT_GOALS)

def save_goals(g: dict):
    ensure_settings_table()
    with get_conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO app_settings (key, val) VALUES ('user_goals', ?)",
            (json.dumps(g),)
        )

class _CircularGoalWheel(QWidget):
    def __init__(self, title: str, color_hex: str, parent=None):
        super().__init__(parent)
        self.title = title
        self.color = QColor(color_hex)
        self.pct = 0.0
        self.sub_text = "--"
        self.setMinimumSize(135, 118)
        self.setMaximumHeight(128)

    def set_progress(self, pct: float, sub_text: str):
        self.pct = max(0.0, min(100.0, float(pct)))
        self.sub_text = sub_text
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # Subtle inner card backdrop
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.setBrush(QColor(18, 23, 33, 165))
        p.drawRoundedRect(2, 2, w - 4, h - 4, 10, 10)

        # Title at top
        p.setPen(self.color)
        p.setFont(QFont("Sans Serif", 9, QFont.Bold))
        p.drawText(QRectF(4, 5, w - 8, 16), Qt.AlignCenter, self.title)

        # Ring geometry
        ring_sz = min(w - 34, h - 46)
        rx = (w - ring_sz) / 2.0
        ry = 23.0
        rect = QRectF(rx, ry, ring_sz, ring_sz)

        # Background track
        bg_pen = QPen(QColor(255, 255, 255, 32), 6.5, Qt.SolidLine, Qt.RoundCap)
        p.setPen(bg_pen)
        p.drawArc(rect, 0, 360 * 16)

        # Active progress arc
        fg_pen = QPen(self.color, 6.5, Qt.SolidLine, Qt.RoundCap)
        p.setPen(fg_pen)
        span_angle = int(-self.pct * 3.6 * 16)
        p.drawArc(rect, 90 * 16, span_angle)

        # Center percentage label
        p.setPen(QColor("#ffffff"))
        p.setFont(QFont("Sans Serif", 11, QFont.Bold))
        p.drawText(rect, Qt.AlignCenter, f"{int(round(self.pct))}%")

        # Bottom detail text
        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Sans Serif", 8))
        p.drawText(QRectF(4, h - 20, w - 8, 16), Qt.AlignCenter, self.sub_text)

class GoalsEditDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Health & Fitness Goals")
        self.setMinimumWidth(480)
        self.setStyleSheet("""
            QDialog { background-color: #161b24; color: #f8fafc; }
            QLabel { color: #e2e8f0; font-size: 16px; }
            QDoubleSpinBox, QSpinBox {
                background-color: #232a38; color: #ffffff;
                border: 1px solid #3a4559; border-radius: 6px; padding: 7px 10px; font-size: 16px;
            }
            QPushButton {
                background-color: #00e5ff; color: #0b1016; font-weight: bold;
                border-radius: 6px; padding: 9px 16px; font-size: 15px;
            }
        """)
        g = load_goals()
        lay = QVBoxLayout(self)
        hdr = QLabel("Set Target Goals for Dashboard Wheels")
        hdr.setStyleSheet("font-size: 20px; font-weight: bold; color: #00e5ff;")
        lay.addWidget(hdr)

        form = QFormLayout()
        self.start_wt = QDoubleSpinBox(); self.start_wt.setRange(30, 300); self.start_wt.setValue(g["start_weight_kg"]); self.start_wt.setSuffix(" kg")
        self.targ_wt = QDoubleSpinBox(); self.targ_wt.setRange(30, 300); self.targ_wt.setValue(g["target_weight_kg"]); self.targ_wt.setSuffix(" kg")
        self.targ_sys = QSpinBox(); self.targ_sys.setRange(80, 180); self.targ_sys.setValue(int(g["target_sys"])); self.targ_sys.setSuffix(" mmHg")
        self.targ_dia = QSpinBox(); self.targ_dia.setRange(50, 120); self.targ_dia.setValue(int(g["target_dia"])); self.targ_dia.setSuffix(" mmHg")
        self.targ_slp = QDoubleSpinBox(); self.targ_slp.setRange(4, 14); self.targ_slp.setSingleStep(0.5); self.targ_slp.setValue(g["target_sleep_hrs"]); self.targ_slp.setSuffix(" hrs")
        self.targ_cal = QDoubleSpinBox(); self.targ_cal.setRange(800, 6000); self.targ_cal.setSingleStep(50); self.targ_cal.setValue(g["target_diet_kcal"]); self.targ_cal.setSuffix(" kcal")
        self.targ_ex_min = QDoubleSpinBox(); self.targ_ex_min.setRange(5, 300); self.targ_ex_min.setValue(g["target_ex_min"]); self.targ_ex_min.setSuffix(" min/day")
        self.targ_ex_kcal = QDoubleSpinBox(); self.targ_ex_kcal.setRange(50, 3000); self.targ_ex_kcal.setSingleStep(25); self.targ_ex_kcal.setValue(g["target_ex_kcal"]); self.targ_ex_kcal.setSuffix(" kcal/day")

        form.addRow("Starting Weight:", self.start_wt)
        form.addRow("Target Weight:", self.targ_wt)
        form.addRow("Target Systolic BP:", self.targ_sys)
        form.addRow("Target Diastolic BP:", self.targ_dia)
        form.addRow("Target Sleep:", self.targ_slp)
        form.addRow("Daily Calorie Goal:", self.targ_cal)
        form.addRow("Exercise Duration Goal:", self.targ_ex_min)
        form.addRow("Exercise Burn Goal:", self.targ_ex_kcal)
        lay.addLayout(form)

        btn_save = QPushButton("Save Goals")
        btn_save.clicked.connect(self._save)
        lay.addWidget(btn_save)

    def _save(self):
        save_goals({
            "start_weight_kg": self.start_wt.value(),
            "target_weight_kg": self.targ_wt.value(),
            "target_sys": self.targ_sys.value(),
            "target_dia": self.targ_dia.value(),
            "target_sleep_hrs": self.targ_slp.value(),
            "target_diet_kcal": self.targ_cal.value(),
            "target_ex_min": self.targ_ex_min.value(),
            "target_ex_kcal": self.targ_ex_kcal.value(),
        })
        self.accept()

class GoalsDashboardBar(QFrame):
    goalsUpdated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            GoalsDashboardBar {
                background-color: rgba(20, 26, 36, 188);
                border: 1px solid rgba(0, 229, 255, 65);
                border-radius: 14px;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        left_col = QVBoxLayout()
        left_col.setSpacing(4)
        lbl = QLabel("GOALS\nATTAINED")
        lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: #00e5ff; background: transparent;")
        btn_edit = QPushButton("Edit Goals")
        btn_edit.setStyleSheet("""
            QPushButton {
                background-color: rgba(0, 172, 193, 215); color: #ffffff;
                font-weight: bold; font-size: 12px; border-radius: 6px; padding: 5px 9px;
            }
            QPushButton:hover { background-color: #26c6da; }
        """)
        btn_edit.clicked.connect(self._open_edit)
        left_col.addWidget(lbl)
        left_col.addWidget(btn_edit)
        left_col.addStretch()
        lay.addLayout(left_col)

        self.w_weight = _CircularGoalWheel("WEIGHT GOAL", "#69f0ae")
        self.w_bp = _CircularGoalWheel("BP TARGET", "#ff5252")
        self.w_sleep = _CircularGoalWheel("SLEEP GOAL", "#b388ff")
        self.w_diet = _CircularGoalWheel("DIETARY KCAL", "#ffd54f")
        self.w_ex_dur = _CircularGoalWheel("EXERCISE TIME", "#ff9100")
        self.w_ex_burn = _CircularGoalWheel("EXERCISE BURN", "#00e5ff")

        for w in (self.w_weight, self.w_bp, self.w_sleep, self.w_diet, self.w_ex_dur, self.w_ex_burn):
            lay.addWidget(w, 1)

    def _open_edit(self):
        if GoalsEditDialog(self).exec():
            self.goalsUpdated.emit()

    def refresh_for_date(self, d_str: str):
        g = load_goals()
        with get_conn() as c:
            wt_row = c.execute(
                "SELECT value FROM vitals_log WHERE metric_type='Weight' AND substr(timestamp,1,10)<=? ORDER BY timestamp DESC LIMIT 1",
                (d_str,)
            ).fetchone()
            bp_row = c.execute(
                "SELECT AVG(systolic) AS s, AVG(diastolic) AS d FROM blood_pressure WHERE substr(timestamp,1,10)=?",
                (d_str,)
            ).fetchone()
            if not bp_row or bp_row["s"] is None:
                bp_row = c.execute(
                    "SELECT systolic AS s, diastolic AS d FROM blood_pressure WHERE substr(timestamp,1,10)<=? ORDER BY timestamp DESC LIMIT 1",
                    (d_str,)
                ).fetchone()
            slp_row = c.execute("SELECT sleep_hrs FROM sleep_log WHERE date_str=?", (d_str,)).fetchone()
            meal_row = c.execute("SELECT COALESCE(SUM(kcal), 0) AS k FROM meals_log WHERE substr(timestamp,1,10)=?", (d_str,)).fetchone()
            wrk_row = c.execute(
                "SELECT COALESCE(SUM(duration_min), 0) AS m, COALESCE(SUM(calories), 0) AS kc FROM workouts_log WHERE date_str=?",
                (d_str,)
            ).fetchone()

        # 1. Weight Goal %
        if wt_row:
            cur_w = float(wt_row["value"])
            st_w, tg_w = float(g["start_weight_kg"]), float(g["target_weight_kg"])
            if abs(st_w - tg_w) > 0.1:
                wt_pct = ((st_w - cur_w) / (st_w - tg_w)) * 100.0
            else:
                wt_pct = 100.0 if cur_w <= tg_w else max(0.0, (tg_w / cur_w) * 100.0)
            self.w_weight.set_progress(wt_pct, f"{cur_w:.1f} / {tg_w:.0f} kg")
        else:
            self.w_weight.set_progress(0.0, "No weight")

        # 2. Blood Pressure Target % (100% when at or below target sys/dia)
        if bp_row and bp_row["s"] is not None:
            cs, cd = float(bp_row["s"]), float(bp_row["d"])
            ts, td = float(g["target_sys"]), float(g["target_dia"])
            s_score = 100.0 if cs <= ts else max(0.0, 100.0 - ((cs - ts) * 2.2))
            d_score = 100.0 if cd <= td else max(0.0, 100.0 - ((cd - td) * 2.5))
            self.w_bp.set_progress((s_score + d_score) / 2.0, f"{int(round(cs))}/{int(round(cd))} mmHg")
        else:
            self.w_bp.set_progress(0.0, "No BP log")

        # 3. Sleep Goal %
        slp_h = float(slp_row["sleep_hrs"]) if slp_row else 0.0
        tg_slp = max(1.0, float(g["target_sleep_hrs"]))
        self.w_sleep.set_progress((slp_h / tg_slp) * 100.0, f"{slp_h:.1f} / {tg_slp:.1f} h")

        # 4. Dietary Calories %
        cal_in = float(meal_row["k"]) if meal_row else 0.0
        tg_cal = max(100.0, float(g["target_diet_kcal"]))
        self.w_diet.set_progress((cal_in / tg_cal) * 100.0, f"{cal_in:.0f} / {tg_cal:.0f}")

        # 5. Exercise Duration %
        ex_m = float(wrk_row["m"]) if wrk_row else 0.0
        tg_m = max(1.0, float(g["target_ex_min"]))
        self.w_ex_dur.set_progress((ex_m / tg_m) * 100.0, f"{ex_m:.0f} / {tg_m:.0f} m")

        # 6. Exercise Calories Burnt %
        ex_kc = float(wrk_row["kc"]) if wrk_row else 0.0
        tg_kc = max(1.0, float(g["target_ex_kcal"]))
        self.w_ex_burn.set_progress((ex_kc / tg_kc) * 100.0, f"{ex_kc:.0f} / {tg_kc:.0f} kcal")
