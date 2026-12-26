import datetime
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit,
    QComboBox, QRadioButton, QButtonGroup
)
from PySide6.QtCore import Qt, QDate, QTime
from shonga_health.database import get_conn
from shonga_health.date_picker import DateMenuSelector

DIALOG_STYLE = """
    QDialog { background-color: #181b22; color: #f0f4f8; }
    QLabel { color: #e2e8f0; font-size: 26px; }
    QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QComboBox {
        background-color: #252a34; color: #ffffff;
        border: 1px solid #3a4152; border-radius: 6px;
        padding: 12px 14px; font-size: 26px;
    }
    QRadioButton::indicator { width: 24px; height: 24px; }
    QRadioButton { color: #f0f4f8; font-size: 26px; font-weight: bold; }
    QPushButton {
        background-color: #00acc1; color: #0a1014;
        font-weight: bold; border-radius: 7px; padding: 14px 22px; font-size: 26px;
    }
    QPushButton:hover { background-color: #26c6da; }
    QPushButton#cancelBtn { background-color: #2d3340; color: #cbd5e1; }
"""

POLAROID_EXERCISES = {
    "Walking": True,
    "Running": True,
    "Outdoor Cycling": True,
    "Indoor Cycling": False,
    "Pool Swimming": True,
    "Open Water Swimming": True,
    "Hiking": True,
    "Rowing": True,
    "HIIT": False,
    "Strength Training": False,
    "Elliptical": False,
    "Yoga": False,
}

class _BaseLogDialog(QDialog):
    def __init__(self, title_text: str, accent: str = "#00e5ff", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title_text)
        self.setMinimumWidth(680)
        self.setStyleSheet(DIALOG_STYLE)
        self.root_lay = QVBoxLayout(self)
        self.root_lay.setSpacing(12)
        self.root_lay.setContentsMargins(22, 18, 22, 18)
        hdr = QLabel(title_text)
        hdr.setStyleSheet(f"font-size: 36px; font-weight: bold; color: {accent};")
        self.root_lay.addWidget(hdr)
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.root_lay.addLayout(self.form)

    def add_buttons(self, save_label: str, on_save):
        row = QHBoxLayout()
        cancel = QPushButton("Cancel"); cancel.setObjectName("cancelBtn"); cancel.clicked.connect(self.reject)
        save = QPushButton(save_label); save.clicked.connect(on_save)
        row.addWidget(cancel); row.addWidget(save)
        self.root_lay.addLayout(row)

class StepsDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Daily Steps", "#00e5ff", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.mode_in = QComboBox(); self.mode_in.addItems(["Add to Today's Total (+)", "Set Exact Day Total (=)"])
        self.steps_in = QSpinBox(); self.steps_in.setRange(1, 100000); self.steps_in.setValue(1000)
        self.dist_in = QDoubleSpinBox(); self.dist_in.setRange(0.0, 200.0); self.dist_in.setValue(0.75); self.dist_in.setSuffix(" km")
        self.kcal_in = QDoubleSpinBox(); self.kcal_in.setRange(0.0, 10000.0); self.kcal_in.setValue(45.0); self.kcal_in.setSuffix(" kcal")
        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Action:", self.mode_in)
        self.form.addRow("Steps:", self.steps_in)
        self.form.addRow("Distance:", self.dist_in)
        self.form.addRow("Active Calories:", self.kcal_in)
        self.add_buttons("Save Steps", self._save)

    def _save(self):
        dk = self.date_in.date().toString("yyyy-MM-dd")
        st, dst, kc = self.steps_in.value(), self.dist_in.value(), self.kcal_in.value()
        now_s = datetime.datetime.now().isoformat()
        with get_conn() as c:
            if self.mode_in.currentIndex() == 0:
                c.execute(
                    "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(date_str) DO UPDATE SET steps=daily_activity.steps+excluded.steps, "
                    "kcal_burned=daily_activity.kcal_burned+excluded.kcal_burned, dist_km=daily_activity.dist_km+excluded.dist_km, updated_at=excluded.updated_at",
                    (dk, st, kc, dst, now_s)
                )
            else:
                c.execute(
                    "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(date_str) DO UPDATE SET steps=excluded.steps, kcal_burned=excluded.kcal_burned, dist_km=excluded.dist_km, updated_at=excluded.updated_at",
                    (dk, st, kc, dst, now_s)
                )
        self.accept()

class ExerciseDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Polaroid Boost Workout Logger", "#ff9100", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.type_in = QComboBox(); self.type_in.addItems(list(POLAROID_EXERCISES.keys()))
        self.start_in = QTimeEdit(QTime.currentTime().addSecs(-1800)); self.start_in.setDisplayFormat("HH:mm")
        self.end_in = QTimeEdit(QTime.currentTime()); self.end_in.setDisplayFormat("HH:mm")
        self.dur_lbl = QLabel("30 min")
        self.kcal_in = QDoubleSpinBox(); self.kcal_in.setRange(0.0, 10000.0); self.kcal_in.setValue(220.0); self.kcal_in.setSuffix(" kcal")
        self.steps_in = QSpinBox(); self.steps_in.setRange(0, 100000); self.steps_in.setValue(2500)
        self.dist_in = QDoubleSpinBox(); self.dist_in.setRange(0.0, 500.0); self.dist_in.setDecimals(2); self.dist_in.setValue(2.0); self.dist_in.setSuffix(" km")

        self.start_in.timeChanged.connect(self._recalc_dur)
        self.end_in.timeChanged.connect(self._recalc_dur)
        self.type_in.currentTextChanged.connect(self._on_type_change)

        self.form.addRow("Workout Date:", self.date_in)
        self.form.addRow("Exercise Type:", self.type_in)
        self.form.addRow("Time Started:", self.start_in)
        self.form.addRow("Time Ended:", self.end_in)
        self.form.addRow("Duration:", self.dur_lbl)
        self.form.addRow("Calories Burnt:", self.kcal_in)
        self.form.addRow("Workout Steps (+Total):", self.steps_in)
        self.form.addRow("Displacement Distance:", self.dist_in)
        self.add_buttons("Log Workout", self._save)

    def _recalc_dur(self):
        mins = self.start_in.time().secsTo(self.end_in.time()) / 60.0
        if mins <= 0:
            mins += 1440.0
        self.dur_lbl.setText(f"{mins:.0f} min ({mins/60.0:.2f} hrs)")

    def _on_type_change(self, ex_name):
        has_dist = POLAROID_EXERCISES.get(ex_name, False)
        self.dist_in.setEnabled(has_dist)
        if not has_dist:
            self.dist_in.setValue(0.0)

    def _save(self):
        dk = self.date_in.date().toString("yyyy-MM-dd")
        ex = self.type_in.currentText()
        st_t, en_t = self.start_in.time().toString("HH:mm"), self.end_in.time().toString("HH:mm")
        mins = self.start_in.time().secsTo(self.end_in.time()) / 60.0
        if mins <= 0:
            mins += 1440.0
        kc = self.kcal_in.value()
        st = self.steps_in.value()
        dst = self.dist_in.value() if self.dist_in.isEnabled() else 0.0
        now_s = datetime.datetime.now().isoformat()

        with get_conn() as c:
            c.execute(
                "INSERT INTO workouts_log (date_str, exercise_type, start_time, end_time, duration_min, calories, steps, distance_km) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (dk, ex, st_t, en_t, round(mins, 1), kc, st, dst)
            )
            c.execute(
                "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(date_str) DO UPDATE SET steps=daily_activity.steps+excluded.steps, "
                "kcal_burned=daily_activity.kcal_burned+excluded.kcal_burned, dist_km=daily_activity.dist_km+excluded.dist_km, updated_at=excluded.updated_at",
                (dk, st, kc, dst, now_s)
            )
        self.accept()
class SleepDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Sleep Recovery", "#b388ff", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.bed_in = QTimeEdit(QTime(22, 30)); self.bed_in.setDisplayFormat("HH:mm")
        self.wake_in = QTimeEdit(QTime(6, 30)); self.wake_in.setDisplayFormat("HH:mm")
        self.hrs_in = QDoubleSpinBox(); self.hrs_in.setRange(0.5, 20.0); self.hrs_in.setValue(8.0); self.hrs_in.setSuffix(" hrs")
        self.qual_in = QComboBox(); self.qual_in.addItems(["Excellent", "Good", "Fair", "Poor"])

        self.bed_in.timeChanged.connect(self._recalc_hrs)
        self.wake_in.timeChanged.connect(self._recalc_hrs)

        self.form.addRow("Wake-Up Date:", self.date_in)
        self.form.addRow("Bedtime:", self.bed_in)
        self.form.addRow("Wake Time:", self.wake_in)
        self.form.addRow("Total Sleep:", self.hrs_in)
        self.form.addRow("Sleep Quality:", self.qual_in)
        self.add_buttons("Save Sleep", self._save)

    def _recalc_hrs(self):
        secs = self.bed_in.time().secsTo(self.wake_in.time())
        if secs <= 0:
            secs += 86400
        self.hrs_in.setValue(round(secs / 3600.0, 2))

    def _save(self):
        dk = self.date_in.date().toString("yyyy-MM-dd")
        with get_conn() as c:
            c.execute(
                "INSERT INTO sleep_log (date_str, sleep_hrs, bed_time, wake_time, quality, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(date_str) DO UPDATE SET sleep_hrs=excluded.sleep_hrs, bed_time=excluded.bed_time, "
                "wake_time=excluded.wake_time, quality=excluded.quality, updated_at=excluded.updated_at",
                (dk, self.hrs_in.value(), self.bed_in.time().toString("HH:mm"), self.wake_in.time().toString("HH:mm"),
                 self.qual_in.currentText(), datetime.datetime.now().isoformat())
            )
        self.accept()

class BloodPressureDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Blood Pressure Reading", "#ff5252", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.time_in = QTimeEdit(QTime.currentTime()); self.time_in.setDisplayFormat("HH:mm")
        self.sys_in = QSpinBox(); self.sys_in.setRange(50, 260); self.sys_in.setValue(120); self.sys_in.setSuffix(" mmHg")
        self.dia_in = QSpinBox(); self.dia_in.setRange(30, 180); self.dia_in.setValue(80); self.dia_in.setSuffix(" mmHg")
        self.pulse_in = QSpinBox(); self.pulse_in.setRange(30, 220); self.pulse_in.setValue(72); self.pulse_in.setSuffix(" bpm")

        sw_row = QHBoxLayout()
        self.rb_rest = QRadioButton("At Rest"); self.rb_rest.setChecked(True)
        self.rb_ex = QRadioButton("Exercise")
        grp = QButtonGroup(self); grp.addButton(self.rb_rest); grp.addButton(self.rb_ex)
        sw_row.addWidget(self.rb_rest); sw_row.addWidget(self.rb_ex)

        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Time:", self.time_in)
        self.form.addRow("Systolic:", self.sys_in)
        self.form.addRow("Diastolic:", self.dia_in)
        self.form.addRow("Pulse:", self.pulse_in)
        self.form.addRow("Condition:", sw_row)
        self.add_buttons("Save Blood Pressure", self._save)

    def _save(self):
        ts = f"{self.date_in.date().toString('yyyy-MM-dd')}T{self.time_in.time().toString('HH:mm')}:00"
        ctx = "At Rest" if self.rb_rest.isChecked() else "Exercise"
        with get_conn() as c:
            c.execute(
                "INSERT INTO blood_pressure (timestamp, systolic, diastolic, pulse, context, source) VALUES (?, ?, ?, ?, ?, 'Manual')",
                (ts, self.sys_in.value(), self.dia_in.value(), self.pulse_in.value(), ctx)
            )
        self.accept()

class VitalsDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Heart Rate & SpO2", "#1de9b6", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.time_in = QTimeEdit(QTime.currentTime()); self.time_in.setDisplayFormat("HH:mm")
        self.hr_in = QSpinBox(); self.hr_in.setRange(30, 230); self.hr_in.setValue(68); self.hr_in.setSuffix(" bpm")
        self.hr_state = QComboBox(); self.hr_state.addItems(["Resting HR", "Active / Workout HR"])
        self.spo2_in = QSpinBox(); self.spo2_in.setRange(70, 100); self.spo2_in.setValue(98); self.spo2_in.setSuffix(" %")

        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Time:", self.time_in)
        self.form.addRow("Heart Rate:", self.hr_in)
        self.form.addRow("HR State:", self.hr_state)
        self.form.addRow("Oxygen (SpO2):", self.spo2_in)
        self.add_buttons("Save Vitals", self._save)

    def _save(self):
        ts = f"{self.date_in.date().toString('yyyy-MM-dd')}T{self.time_in.time().toString('HH:mm')}:00"
        hr_type = "Resting HR" if "Resting" in self.hr_state.currentText() else "HR"
        with get_conn() as c:
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, ?, ?, 'Manual')", (ts, hr_type, self.hr_in.value()))
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'SpO2', ?, 'Manual')", (ts, self.spo2_in.value()))
        self.accept()

class WeightDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Body Weight", "#69f0ae", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.time_in = QTimeEdit(QTime.currentTime()); self.time_in.setDisplayFormat("HH:mm")
        self.wt_in = QDoubleSpinBox(); self.wt_in.setRange(30.0, 300.0); self.wt_in.setDecimals(1); self.wt_in.setValue(80.0); self.wt_in.setSuffix(" kg")
        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Time:", self.time_in)
        self.form.addRow("Body Weight:", self.wt_in)
        self.add_buttons("Save Weight", self._save)

    def _save(self):
        ts = f"{self.date_in.date().toString('yyyy-MM-dd')}T{self.time_in.time().toString('HH:mm')}:00"
        with get_conn() as c:
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Weight', ?, 'Manual')", (ts, self.wt_in.value()))
        self.accept()
class SleepDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Sleep Recovery", "#b388ff", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.bed_in = QTimeEdit(QTime(22, 30)); self.bed_in.setDisplayFormat("HH:mm")
        self.wake_in = QTimeEdit(QTime(6, 30)); self.wake_in.setDisplayFormat("HH:mm")
        self.hrs_in = QDoubleSpinBox(); self.hrs_in.setRange(0.5, 20.0); self.hrs_in.setValue(8.0); self.hrs_in.setSuffix(" hrs")
        self.qual_in = QComboBox(); self.qual_in.addItems(["Excellent", "Good", "Fair", "Poor"])

        self.bed_in.timeChanged.connect(self._recalc_hrs)
        self.wake_in.timeChanged.connect(self._recalc_hrs)

        self.form.addRow("Wake-Up Date:", self.date_in)
        self.form.addRow("Bedtime:", self.bed_in)
        self.form.addRow("Wake Time:", self.wake_in)
        self.form.addRow("Total Sleep:", self.hrs_in)
        self.form.addRow("Sleep Quality:", self.qual_in)
        self.add_buttons("Save Sleep", self._save)

    def _recalc_hrs(self):
        secs = self.bed_in.time().secsTo(self.wake_in.time())
        if secs <= 0:
            secs += 86400
        self.hrs_in.setValue(round(secs / 3600.0, 2))

    def _save(self):
        dk = self.date_in.date().toString("yyyy-MM-dd")
        with get_conn() as c:
            c.execute(
                "INSERT INTO sleep_log (date_str, sleep_hrs, bed_time, wake_time, quality, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(date_str) DO UPDATE SET sleep_hrs=excluded.sleep_hrs, bed_time=excluded.bed_time, "
                "wake_time=excluded.wake_time, quality=excluded.quality, updated_at=excluded.updated_at",
                (dk, self.hrs_in.value(), self.bed_in.time().toString("HH:mm"), self.wake_in.time().toString("HH:mm"),
                 self.qual_in.currentText(), datetime.datetime.now().isoformat())
            )
        self.accept()

class BloodPressureDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Blood Pressure Reading", "#ff5252", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.time_in = QTimeEdit(QTime.currentTime()); self.time_in.setDisplayFormat("HH:mm")
        self.sys_in = QSpinBox(); self.sys_in.setRange(50, 260); self.sys_in.setValue(120); self.sys_in.setSuffix(" mmHg")
        self.dia_in = QSpinBox(); self.dia_in.setRange(30, 180); self.dia_in.setValue(80); self.dia_in.setSuffix(" mmHg")
        self.pulse_in = QSpinBox(); self.pulse_in.setRange(30, 220); self.pulse_in.setValue(72); self.pulse_in.setSuffix(" bpm")

        sw_row = QHBoxLayout()
        self.rb_rest = QRadioButton("At Rest"); self.rb_rest.setChecked(True)
        self.rb_ex = QRadioButton("Exercise")
        grp = QButtonGroup(self); grp.addButton(self.rb_rest); grp.addButton(self.rb_ex)
        sw_row.addWidget(self.rb_rest); sw_row.addWidget(self.rb_ex)

        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Time:", self.time_in)
        self.form.addRow("Systolic:", self.sys_in)
        self.form.addRow("Diastolic:", self.dia_in)
        self.form.addRow("Pulse:", self.pulse_in)
        self.form.addRow("Condition:", sw_row)
        self.add_buttons("Save Blood Pressure", self._save)

    def _save(self):
        ts = f"{self.date_in.date().toString('yyyy-MM-dd')}T{self.time_in.time().toString('HH:mm')}:00"
        ctx = "At Rest" if self.rb_rest.isChecked() else "Exercise"
        with get_conn() as c:
            c.execute(
                "INSERT INTO blood_pressure (timestamp, systolic, diastolic, pulse, context, source) VALUES (?, ?, ?, ?, ?, 'Manual')",
                (ts, self.sys_in.value(), self.dia_in.value(), self.pulse_in.value(), ctx)
            )
        self.accept()

class VitalsDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Heart Rate & SpO2", "#1de9b6", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.time_in = QTimeEdit(QTime.currentTime()); self.time_in.setDisplayFormat("HH:mm")
        self.hr_in = QSpinBox(); self.hr_in.setRange(30, 230); self.hr_in.setValue(68); self.hr_in.setSuffix(" bpm")
        self.hr_state = QComboBox(); self.hr_state.addItems(["Resting HR", "Active / Workout HR"])
        self.spo2_in = QSpinBox(); self.spo2_in.setRange(70, 100); self.spo2_in.setValue(98); self.spo2_in.setSuffix(" %")

        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Time:", self.time_in)
        self.form.addRow("Heart Rate:", self.hr_in)
        self.form.addRow("HR State:", self.hr_state)
        self.form.addRow("Oxygen (SpO2):", self.spo2_in)
        self.add_buttons("Save Vitals", self._save)

    def _save(self):
        ts = f"{self.date_in.date().toString('yyyy-MM-dd')}T{self.time_in.time().toString('HH:mm')}:00"
        hr_type = "Resting HR" if "Resting" in self.hr_state.currentText() else "HR"
        with get_conn() as c:
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, ?, ?, 'Manual')", (ts, hr_type, self.hr_in.value()))
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'SpO2', ?, 'Manual')", (ts, self.spo2_in.value()))
        self.accept()

class WeightDialog(_BaseLogDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__("Log Body Weight", "#69f0ae", parent)
        self.date_in = DateMenuSelector(default_date, font_size=22, pad_v=11); self.date_in.setCalendarPopup(True); self.date_in.setDisplayFormat("yyyy-MM-dd")
        self.time_in = QTimeEdit(QTime.currentTime()); self.time_in.setDisplayFormat("HH:mm")
        self.wt_in = QDoubleSpinBox(); self.wt_in.setRange(30.0, 300.0); self.wt_in.setDecimals(1); self.wt_in.setValue(80.0); self.wt_in.setSuffix(" kg")
        self.form.addRow("Date:", self.date_in)
        self.form.addRow("Time:", self.time_in)
        self.form.addRow("Body Weight:", self.wt_in)
        self.add_buttons("Save Weight", self._save)

    def _save(self):
        ts = f"{self.date_in.date().toString('yyyy-MM-dd')}T{self.time_in.time().toString('HH:mm')}:00"
        with get_conn() as c:
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Weight', ?, 'Manual')", (ts, self.wt_in.value()))
        self.accept()
