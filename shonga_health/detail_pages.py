import math
import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QFrame, QCheckBox, QComboBox
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QBrush
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from shonga_health.database import get_conn
from shonga_health.meal_dialog import MealComposerDialog, ensure_meal_group_columns
from shonga_health.bp_photo_dialog import PhotoBloodPressureDialog, QuickLogMedTimeDialog, MedDoseLogsDialog, ensure_bp_photo_column
from shonga_health.date_picker import DateMenuSelector
from shonga_health.meds_ai import get_meds_for_date, is_date_override_enabled, set_date_override_enabled
from shonga_health.meds_dialog import BpMedsManagerDialog
from shonga_health.log_dialogs import (
    StepsDialog, ExerciseDialog, SleepDialog,
    BloodPressureDialog, VitalsDialog, WeightDialog
)

PAGE_DEFS = [
    ("Steps", "Daily Steps & Distance", "#00e5ff", "+ Log Steps", StepsDialog),
    ("Sleep", "Sleep Duration & Recovery", "#b388ff", "+ Log Sleep", SleepDialog),
    ("Workouts", "Polaroid Boost Workouts", "#ff9100", "+ Log Workout", ExerciseDialog),
    ("Blood Pressure", "Blood Pressure Monitor (At Rest / Exercise)", "#ff5252", "+ Log BP", PhotoBloodPressureDialog),
    ("Heart Rate & SpO2", "Heart Rate & Oxygen Saturation", "#1de9b6", "+ Log HR / SpO2", VitalsDialog),
    ("Body Weight", "Body Weight & BMI Trajectory", "#69f0ae", "+ Log Weight", WeightDialog),
    ("Nutrition", "Meals & Daily Calorie Intake", "#ffd54f", "+ Log Meal", MealComposerDialog),
]

class _DetailChart(FigureCanvasQTAgg):
    def __init__(self, color_a="#00e5ff", color_b="#448aff"):
        self.fig = Figure(figsize=(5.5, 4.0), dpi=100)
        self.fig.patch.set_alpha(0.0)
        super().__init__(self.fig)
        self.setStyleSheet("background: transparent;")
        self.ax = self.fig.add_subplot(111)
        self.color_a = color_a
        self.color_b = color_b

    def render_data(self, title: str, labels: list[str], vals_a: list[float], vals_b: list[float] | None = None,
                    la: str = "Value", lb: str = "Secondary", med_markers: list[tuple[float, float, str]] | None = None):
        self.ax.clear()
        self.ax.set_facecolor((0.08, 0.10, 0.15, 0.65))
        self.ax.tick_params(colors="#e2e8f0", labelsize=10)
        for sp in self.ax.spines.values():
            sp.set_color((0.45, 0.52, 0.65, 0.45))
        self.ax.grid(True, color=(0.45, 0.52, 0.65, 0.25), linestyle="--", linewidth=0.8)
        self.ax.set_title(title, color="#ffffff", fontsize=13, fontweight="bold", pad=10)
        if vals_a:
            x = list(range(len(vals_a)))
            self.ax.plot(x, vals_a, marker="o", color=self.color_a, linewidth=2.4, label=la)
            if vals_b and len(vals_b) == len(vals_a):
                self.ax.plot(x, vals_b, marker="s", color=self.color_b, linewidth=2.4, label=lb)
                if med_markers:
                    mx = [m[0] for m in med_markers]
                    my = [m[1] for m in med_markers]
                    self.ax.scatter(mx, my, marker="v", s=145, color="#ffffff", edgecolor="#00e5ff", linewidth=1.2, zorder=6, label="BP Meds")
                self.ax.legend(facecolor=(0.08, 0.10, 0.15, 0.8), edgecolor="none", labelcolor="#ffffff", fontsize=10)
            else:
                base_y = 0.0 if min(vals_a) == 0.0 else min(vals_a) * 0.94
                self.ax.fill_between(x, vals_a, base_y, color=self.color_a, alpha=0.26)
                if min(vals_a) == 0.0 and max(vals_a) > 0:
                    self.ax.set_ylim(0, max(vals_a) * 1.15)
            step = max(1, len(labels) // 10)
            self.ax.set_xticks(x[::step])
            self.ax.set_xticklabels(labels[::step], rotation=22, ha="right")
        self.fig.tight_layout()
        self.draw()
    def render_sleep_hypnogram(self, title: str, segments: list[dict], summary_row=None):
        import matplotlib.dates as mdates
        self.ax.clear()
        self.ax.set_facecolor((0.06, 0.09, 0.14, 0.85))
        self.ax.tick_params(colors="#e2e8f0", labelsize=10)
        for sp in self.ax.spines.values():
            sp.set_color((0.45, 0.52, 0.65, 0.45))
        self.ax.grid(True, axis="x", color=(0.45, 0.52, 0.65, 0.25), linestyle="--", linewidth=0.8)
        self.ax.set_title(title, color="#ffffff", fontsize=13, fontweight="bold", pad=10)

        stage_cfg = {
            "Deep Sleep":  {"y": 0, "color": "#2979ff", "label": "Deep sleep"},
            "Light Sleep": {"y": 1, "color": "#4dd0e1", "label": "Light sleep"},
            "REM":         {"y": 2, "color": "#ffd54f", "label": "REM"},
            "Wide Awake":  {"y": 3, "color": "#ff7043", "label": "Wide awake"},
        }

        if not segments:
            self.ax.text(0.5, 0.5, "Sync PA90 watch to view timestamped sleep stages", color="#94a3b8", ha="center", va="center", fontsize=13)
            self.draw()
            return

        seen = set()
        for seg in segments:
            st_dt = datetime.datetime.strptime(seg["start_ts"][:19], "%Y-%m-%d %H:%M:%S")
            en_dt = datetime.datetime.strptime(seg["end_ts"][:19], "%Y-%m-%d %H:%M:%S")
            cfg = stage_cfg.get(seg["stage"], stage_cfg["Light Sleep"])
            x0 = mdates.date2num(st_dt)
            width = max(1.0 / 1440.0, mdates.date2num(en_dt) - x0)
            lbl = cfg["label"] if seg["stage"] not in seen else None
            seen.add(seg["stage"])
            # Full-height watch-style vertical band + stepped stage bar
            self.ax.barh(cfg["y"], width, left=x0, height=0.72, color=cfg["color"], edgecolor=cfg["color"], alpha=0.95, label=lbl)

        self.ax.set_yticks([0, 1, 2, 3])
        self.ax.set_yticklabels(["Deep sleep", "Light sleep", "REM", "Wide awake"], fontsize=11, fontweight="bold")
        self.ax.set_ylim(-0.6, 3.6)
        self.ax.xaxis_date()
        self.ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        self.fig.autofmt_xdate(rotation=0, ha="center")

        if summary_row:
            rk = summary_row.keys()
            def _hm(h_val):
                mins = int(round(float(h_val or 0.0) * 60))
                return f"{mins // 60:02d}h {mins % 60:02d}m"
            dh = _hm(summary_row["deep_hrs"]) if "deep_hrs" in rk else "--"
            lh = _hm(summary_row["light_hrs"]) if "light_hrs" in rk else "--"
            rh = _hm(summary_row["rem_hrs"]) if "rem_hrs" in rk else "--"
            ah = _hm(summary_row["awake_hrs"]) if "awake_hrs" in rk else "--"
            self.ax.set_xlabel(
                f"● Deep: {dh}    ● Light: {lh}    ● REM: {rh}    ● Wide awake: {ah}",
                color="#f8fafc", fontsize=11, fontweight="bold", labelpad=8
            )

        if seen:
            self.ax.legend(loc="upper right", frameon=True, facecolor="#141a24", edgecolor="#334155", labelcolor="#f8fafc", fontsize=9)
        self.fig.tight_layout()
        self.draw()

class MetricDetailPage(QWidget):
    def __init__(self, key: str, title: str, accent: str, btn_label: str | None, dlg_cls,
                 on_back, on_data_changed, parent=None):
        super().__init__(parent)
        self.key = key
        self.title = title
        self.accent = accent
        self.dlg_cls = dlg_cls
        self.on_data_changed = on_data_changed
        self.setStyleSheet("background: transparent;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 20)
        lay.setSpacing(14)

        top = QHBoxLayout()
        btn_back = QPushButton("<- Back to Dashboard")
        btn_back.clicked.connect(on_back)
        top.addWidget(btn_back)

        hdr = QLabel(title)
        hdr.setStyleSheet(f"font-size: 26px; font-weight: bold; color: {accent}; padding-left: 10px;")
        top.addWidget(hdr)
        top.addStretch()

        self.page_date = DateMenuSelector(QDate.currentDate(), font_size=16, pad_v=7)
        self.page_date.dateChanged.connect(self.reload)
        top.addWidget(self.page_date)

        if btn_label and dlg_cls:
            btn_add = QPushButton(btn_label)
            btn_add.clicked.connect(self._open_add)
            top.addWidget(btn_add)
        if self.key == "Blood Pressure":
            btn_log_med_tm = QPushButton("+ Log Meds Time")
            btn_log_med_tm.setStyleSheet("background-color: #00acc1; color: #0b1016; font-weight: bold;")
            btn_log_med_tm.clicked.connect(self._open_quick_med_time)
            top.addWidget(btn_log_med_tm)
        lay.addLayout(top)

        split = QHBoxLayout()
        split.setSpacing(16)

        left_card = QFrame()
        left_card.setStyleSheet("QFrame { background-color: rgba(28, 33, 42, 205); border-radius: 14px; }")
        l_lay = QVBoxLayout(left_card)
        l_lay.setContentsMargins(14, 14, 14, 14)
        t_lbl = QLabel("Recorded History (Selected Date)")
        t_lbl.setStyleSheet("font-size: 18px; font-weight: bold; color: #f8fafc;")
        l_lay.addWidget(t_lbl)

        self.table = QTableWidget(0, 2)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: rgba(16, 20, 28, 200);
                color: #ffffff;
                gridline-color: rgba(255, 255, 255, 35);
                font-size: 15px;
                border: none;
                border-radius: 8px;
            }
            QHeaderView::section {
                background-color: rgba(38, 45, 58, 230);
                color: #00e5ff;
                font-weight: bold;
                font-size: 15px;
                padding: 8px;
                border: none;
            }
        """)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        tables_row = QHBoxLayout()
        tables_row.setSpacing(10)
        tables_row.addWidget(self.table, 1)

        if self.key == "Blood Pressure":
            med_panel = QFrame()
            med_panel.setStyleSheet("QFrame { background-color: rgba(18, 24, 34, 215); border: 1px solid rgba(0, 229, 255, 70); border-radius: 10px; }")
            mp_lay = QVBoxLayout(med_panel)
            mp_lay.setContentsMargins(8, 8, 8, 8)
            mp_lay.setSpacing(6)

            mp_hdr = QHBoxLayout()
            mp_lbl = QLabel("BP Medications")
            mp_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #00e5ff; border: none;")
            btn_logs = QPushButton("📋 Dose Logs")
            btn_logs.setToolTip("View logged medication times and delete a time marker (all meds) or individual meds")
            btn_logs.setStyleSheet("background-color: #263244; color: #ffd54f; padding: 5px 9px; font-size: 13px; border: 1px solid #ffd54f;")
            btn_logs.clicked.connect(self._open_dose_logs)
            btn_meds = QPushButton("+ Regimen")
            btn_meds.setToolTip("Manage fixed daily medication list & search OpenFDA")
            btn_meds.setStyleSheet("padding: 5px 9px; font-size: 13px;")
            btn_meds.clicked.connect(self._open_meds_menu)
            mp_hdr.addWidget(mp_lbl); mp_hdr.addStretch(); mp_hdr.addWidget(btn_logs); mp_hdr.addWidget(btn_meds)
            mp_lay.addLayout(mp_hdr)

            self.med_override_chk = QCheckBox("Edit Daily (Unchecked = Fixed)")
            self.med_override_chk.setStyleSheet("color: #ffd54f; font-size: 13px; font-weight: bold;")
            self.med_override_chk.toggled.connect(self._toggle_med_mode)
            mp_lay.addWidget(self.med_override_chk)

            self.med_table = QTableWidget(0, 4)
            self.med_table.setHorizontalHeaderLabels(["Time", "Medication", "Dose", "Del"])
            mh = self.med_table.horizontalHeader()
            mh.setSectionResizeMode(0, QHeaderView.Fixed); self.med_table.setColumnWidth(0, 56)
            mh.setSectionResizeMode(1, QHeaderView.Stretch)
            mh.setSectionResizeMode(2, QHeaderView.Fixed); self.med_table.setColumnWidth(2, 64)
            mh.setSectionResizeMode(3, QHeaderView.Fixed); self.med_table.setColumnWidth(3, 40)
            self.med_table.verticalHeader().setVisible(False)
            self.med_table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.med_table.setStyleSheet(self.table.styleSheet())
            mp_lay.addWidget(self.med_table)

            tables_row.addWidget(med_panel, 1)

        l_lay.addLayout(tables_row)
        split.addWidget(left_card, 1)

        right_card = QFrame()
        right_card.setStyleSheet("QFrame { background-color: rgba(28, 33, 42, 205); border-radius: 14px; }")
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(14, 14, 14, 14)

        chart_top = QHBoxLayout()
        ct_lbl = QLabel("Trend & Response Chart")
        ct_lbl.setStyleSheet("font-size: 17px; font-weight: bold; color: #f8fafc;")
        self.chart_range = QComboBox()
        self.chart_range.addItems(["Day", "Week", "Month", "6 Months", "Year"])
        self.chart_range.setCurrentText("Day")
        self.chart_range.setStyleSheet("""
            QComboBox {
                background-color: #1e2636; color: #00e5ff; font-weight: bold;
                font-size: 15px; border: 1px solid rgba(0, 229, 255, 110);
                border-radius: 6px; padding: 5px 12px; min-width: 130px;
            }
        """)
        self.chart_range.currentTextChanged.connect(self.reload)
        chart_top.addWidget(ct_lbl); chart_top.addStretch(); chart_top.addWidget(self.chart_range)
        r_lay.addLayout(chart_top)

        self.chart = _DetailChart(accent, "#448aff")
        r_lay.addWidget(self.chart)
        split.addWidget(right_card, 1)

        lay.addLayout(split, 1)
    def _open_quick_med_time(self):
        dlg = QuickLogMedTimeDialog(self.page_date.date(), self)
        if dlg.exec():
            self.reload()
            self.on_data_changed()

    def _delete_bp_row(self, bp_id: int):
        with get_conn() as c:
            c.execute("DELETE FROM blood_pressure WHERE id=?", (bp_id,))
        self.reload()
        self.on_data_changed()

    def _edit_meal_row(self, meal_dict: dict):
        dlg = MealComposerDialog(self.page_date.date(), parent=self, existing_meal=meal_dict)
        if dlg.exec():
            self.reload()
            self.on_data_changed()

    def _delete_meal_row(self, meal_id: int):
        with get_conn() as c:
            c.execute("DELETE FROM meals_log WHERE id=?", (meal_id,))
        self.reload()
        self.on_data_changed()

    def _delete_med_row(self, med_id: int, mode: str, med_name: str, time_str: str):
        d_str = self.page_date.date().toString("yyyy-MM-dd")
        with get_conn() as c:
            if mode == "Daily":
                c.execute("DELETE FROM bp_meds_overrides WHERE id=?", (med_id,))
            else:
                set_date_override_enabled(d_str, True)
                c.execute(
                    "DELETE FROM bp_meds_overrides WHERE date_str=? AND med_name=? AND time_str=?",
                    (d_str, med_name, time_str)
                )
        self.reload()
        self.on_data_changed()

    def _view_bp_photo(self, photo_path: str):
        import os
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel
        from PySide6.QtGui import QPixmap
        if not photo_path or not os.path.exists(photo_path):
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Blood Pressure Monitor Photo")
        dlg.setStyleSheet("background-color: #141821; color: #ffffff;")
        v = QVBoxLayout(dlg)
        lbl = QLabel()
        pix = QPixmap(photo_path)
        lbl.setPixmap(pix.scaled(720, 540, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        v.addWidget(lbl)
        dlg.exec()

    def _open_dose_logs(self):
        dlg = MedDoseLogsDialog(self.page_date.date(), self)
        dlg.exec()
        self.reload()
        self.on_data_changed()

    def _open_meds_menu(self):
        d_str = self.page_date.date().toString("yyyy-MM-dd")
        dlg = BpMedsManagerDialog(d_str, self)
        dlg.exec()
        self.reload()
        self.on_data_changed()

    def _toggle_med_mode(self, checked: bool):
        d_str = self.page_date.date().toString("yyyy-MM-dd")
        set_date_override_enabled(d_str, checked)
        self.reload()
        self.on_data_changed()

    def _open_add(self):
        if self.dlg_cls:
            dlg = self.dlg_cls(self.page_date.date(), self)
            if dlg.exec():
                self.reload()
                self.on_data_changed()

    def _populate_table(self, headers: list[str], rows: list[list[str]]):
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        hdr = self.table.horizontalHeader()
        if len(headers) == 2:
            hdr.setSectionResizeMode(0, QHeaderView.Fixed)
            self.table.setColumnWidth(0, 145)
            hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setRowCount(len(rows))
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter if c_idx == 0 else (Qt.AlignLeft | Qt.AlignVCenter))
                self.table.setItem(r_idx, c_idx, item)

    def reload(self):
        sel_qdate = self.page_date.date() if hasattr(self, "page_date") else QDate.currentDate()
        d_str = sel_qdate.toString("yyyy-MM-dd")
        c_span = self.chart_range.currentText() if hasattr(self, "chart_range") else "Month"
        span_days = {"Day": 0, "Week": 7, "Month": 30, "6 Months": 180, "Year": 365}.get(c_span, 30)
        cutoff_str = sel_qdate.addDays(-span_days).toString("yyyy-MM-dd")

        with get_conn() as c:
            if self.key == "Steps":
                step_recs = c.execute("SELECT * FROM steps_log WHERE timestamp LIKE ? ORDER BY timestamp ASC", (f"{d_str}%",)).fetchall()
                day_act = c.execute("SELECT * FROM daily_activity WHERE date_str=?", (d_str,)).fetchone()
                range_recs = c.execute(
                    "SELECT * FROM daily_activity WHERE date_str >= ? AND date_str <= ? ORDER BY date_str ASC",
                    (cutoff_str, d_str)
                ).fetchall()

                timeline_rows = []
                if step_recs:
                    prev_mins = None
                    prev_time_str = None
                    for r in step_recs:
                        t_str = r["timestamp"][11:16]
                        try:
                            hh, mm = int(t_str[:2]), int(t_str[3:5])
                            cur_mins = hh * 60 + mm
                        except Exception:
                            cur_mins = None

                        if prev_mins is not None and cur_mins is not None and (cur_mins - prev_mins) >= 45:
                            gap = cur_mins - prev_mins
                            gh, gm = gap // 60, gap % 60
                            dur_txt = f"{gh}h {gm}m" if gh else f"{gm}m"
                            timeline_rows.append([
                                f"{prev_time_str} -> {t_str}",
                                f"SEDENTARY PERIOD ({dur_txt} inactive)"
                            ])

                        timeline_rows.append([
                            t_str,
                            f"+{r['steps']:,} steps  •  {r['dist_km']:.2f} km  •  {r['kcal_burned']:.0f} kcal"
                        ])
                        prev_mins = cur_mins
                        prev_time_str = t_str

                    if prev_mins is not None:
                        end_cap = 21 * 60
                        if d_str == QDate.currentDate().toString("yyyy-MM-dd"):
                            _now = datetime.datetime.now()
                            end_cap = min(21 * 60, _now.hour * 60 + _now.minute)
                        if (end_cap - prev_mins) >= 60:
                            gap = end_cap - prev_mins
                            gh, gm = gap // 60, gap % 60
                            end_hh, end_mm = end_cap // 60, end_cap % 60
                            timeline_rows.append([
                                f"{prev_time_str} -> {end_hh:02d}:{end_mm:02d}",
                                f"SEDENTARY PERIOD ({gh}h {gm}m inactive)"
                            ])
                elif day_act and day_act["steps"] > 0:
                    t_str = (day_act["updated_at"] or "")[11:16] or "08:00"
                    timeline_rows.append([
                        t_str,
                        f"{day_act['steps']:,} steps total  •  {day_act['dist_km']:.2f} km  •  {day_act['kcal_burned']:.0f} kcal"
                    ])

                self._populate_table(["Time Frame", "Step Activity & Sedentary Periods"], timeline_rows)
                for row_i, row_vals in enumerate(timeline_rows):
                    if "SEDENTARY" in row_vals[1]:
                        for col_i in range(2):
                            it = self.table.item(row_i, col_i)
                            if it:
                                it.setForeground(QBrush(QColor("#ffb74d")))

                if c_span == "Day":
                    self.chart.render_data(f"Step Intervals ({d_str})", [r["timestamp"][11:16] for r in step_recs], [float(r["steps"]) for r in step_recs], la="Steps")
                else:
                    self.chart.render_data(f"Daily Steps ({c_span})", [r["date_str"][5:10] for r in range_recs], [float(r["steps"]) for r in range_recs], la="Steps")

            elif self.key == "Sleep":
                day_recs = c.execute("SELECT * FROM sleep_log WHERE date_str=? ORDER BY date_str ASC", (d_str,)).fetchall()
                range_recs = c.execute("SELECT * FROM sleep_log WHERE date_str >= ? AND date_str <= ? ORDER BY date_str ASC", (cutoff_str, d_str)).fetchall()
                table_rows = []
                for r in reversed(day_recs):
                    rk = r.keys()
                    dh = float(r["deep_hrs"] or 0.0) if "deep_hrs" in rk else 0.0
                    lh = float(r["light_hrs"] or 0.0) if "light_hrs" in rk else 0.0
                    rh = float(r["rem_hrs"] or 0.0) if "rem_hrs" in rk else 0.0
                    ah = float(r["awake_hrs"] or 0.0) if "awake_hrs" in rk else 0.0
                    stages = f"  |  Deep {dh:.1f}h • Light {lh:.1f}h • REM {rh:.1f}h • Awake {ah:.1f}h" if (dh + lh + rh) > 0 else ""
                    table_rows.append([f"{r['bed_time']}-{r['wake_time']}", f"{r['sleep_hrs']:.2f} hrs ({r['quality']}){stages}"])
                self._populate_table(["Bed -> Wake", "Sleep Stages & Quality"], table_rows)
                if c_span == "Day" and day_recs:
                    r0 = day_recs[-1]
                    segs = []
                    try:
                        segs = [dict(s) for s in c.execute("SELECT * FROM sleep_segments WHERE date_str=? ORDER BY start_ts ASC", (d_str,)).fetchall()]
                    except Exception:
                        segs = []
                    if segs:
                        self.chart.render_sleep_hypnogram(
                            f"Sleep Stages Timeline ({r0['bed_time']} -> {r0['wake_time']} • Total {r0['sleep_hrs']:.2f}h)",
                            segs,
                            summary_row=r0
                        )
                    else:
                        self.chart.render_data(f"Sleep Recovery ({d_str})", [r0["date_str"][5:10]], [float(r0["sleep_hrs"])], la="Sleep (hrs)")
                else:
                    restorative = [
                        (float(r["deep_hrs"] or 0.0) + float(r["rem_hrs"] or 0.0)) if "deep_hrs" in r.keys() else 0.0
                        for r in range_recs
                    ]
                    self.chart.render_data(
                        f"Sleep Recovery & Restorative Stages ({c_span})",
                        [r["date_str"][5:10] for r in range_recs],
                        [float(r["sleep_hrs"]) for r in range_recs],
                        restorative if any(x > 0 for x in restorative) else None,
                        la="Total Sleep (hrs)", lb="Deep + REM (hrs)"
                    )

            elif self.key == "Workouts":
                day_recs = c.execute("SELECT * FROM workouts_log WHERE date_str=? ORDER BY start_time ASC", (d_str,)).fetchall()
                range_recs = c.execute("SELECT * FROM workouts_log WHERE date_str >= ? AND date_str <= ? ORDER BY date_str ASC, start_time ASC", (cutoff_str, d_str)).fetchall()
                self._populate_table(
                    ["Time", "Exercise & Output"],
                    [[f"{r['start_time']}-{r['end_time']}", f"{r['exercise_type']}: {r['duration_min']:.0f}m  •  {r['calories']:.0f} kcal  •  +{r['steps']:,} steps"] for r in reversed(day_recs)]
                )
                if c_span == "Day":
                    self.chart.render_data(f"Workouts ({d_str})", [r["start_time"] for r in day_recs], [float(r["calories"]) for r in day_recs], la="Calories (kcal)")
                else:
                    self.chart.render_data(f"Workout Burn ({c_span})", [r["date_str"][5:10] for r in range_recs], [float(r["calories"]) for r in range_recs], la="Calories (kcal)")

            elif self.key == "Blood Pressure":
                ensure_bp_photo_column()
                day_recs = c.execute("SELECT * FROM blood_pressure WHERE timestamp LIKE ? ORDER BY timestamp ASC", (f"{d_str}%",)).fetchall()
                range_recs = c.execute(
                    "SELECT * FROM blood_pressure WHERE substr(timestamp, 1, 10) >= ? AND substr(timestamp, 1, 10) <= ? ORDER BY timestamp ASC",
                    (cutoff_str, d_str)
                ).fetchall()
                rev_recs = list(reversed(day_recs))
                self.table.setColumnCount(3)
                self.table.setHorizontalHeaderLabels(["Time", "BP (mmHg)", "Del"])
                th = self.table.horizontalHeader()
                th.setSectionResizeMode(0, QHeaderView.Fixed); self.table.setColumnWidth(0, 64)
                th.setSectionResizeMode(1, QHeaderView.Stretch)
                th.setSectionResizeMode(2, QHeaderView.Fixed); self.table.setColumnWidth(2, 46)
                self.table.setRowCount(len(rev_recs))
                for r_i, r in enumerate(rev_recs):
                    t_item = QTableWidgetItem(r["timestamp"][11:16])
                    t_item.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(r_i, 0, t_item)

                    p_path = r["photo_path"] if "photo_path" in r.keys() else ""
                    cam_tag = " 📷" if p_path else ""
                    bp_txt = f"{r['systolic']}/{r['diastolic']}{cam_tag}"
                    if p_path:
                        btn_cam = QPushButton(bp_txt)
                        btn_cam.setToolTip("Click to view attached BP monitor photo")
                        btn_cam.setStyleSheet("background: transparent; color: #00e5ff; font-weight: bold; text-align: left; padding: 2px 4px;")
                        btn_cam.clicked.connect(lambda _, pp=p_path: self._view_bp_photo(pp))
                        self.table.setCellWidget(r_i, 1, btn_cam)
                    else:
                        v_item = QTableWidgetItem(bp_txt)
                        v_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                        self.table.setItem(r_i, 1, v_item)

                    btn_del = QPushButton("✕")
                    btn_del.setToolTip("Delete this BP reading")
                    btn_del.setStyleSheet("background-color: #b71c1c; color: #ffffff; font-weight: bold; padding: 2px 6px; border-radius: 4px;")
                    btn_del.clicked.connect(lambda _, rid=r["id"]: self._delete_bp_row(rid))
                    self.table.setCellWidget(r_i, 2, btn_del)

                meds_today = get_meds_for_date(d_str)
                if hasattr(self, "med_override_chk"):
                    self.med_override_chk.blockSignals(True)
                    self.med_override_chk.setChecked(is_date_override_enabled(d_str))
                    self.med_override_chk.blockSignals(False)
                if hasattr(self, "med_table"):
                    self.med_table.setRowCount(len(meds_today))
                    for m_i, m in enumerate(meds_today):
                        for c_i, val in enumerate([m["time_str"], m["med_name"].split("—")[0].strip(), m["dose"]]):
                            it = QTableWidgetItem(val)
                            it.setTextAlignment(Qt.AlignCenter if c_i != 1 else (Qt.AlignLeft | Qt.AlignVCenter))
                            self.med_table.setItem(m_i, c_i, it)
                        btn_del_m = QPushButton("✕")
                        btn_del_m.setToolTip("Delete this medication log time")
                        btn_del_m.setStyleSheet("background-color: #b71c1c; color: #ffffff; font-weight: bold; padding: 2px 5px; border-radius: 4px;")
                        btn_del_m.clicked.connect(
                            lambda _, rid=m["id"], md=m["mode"], mn=m["med_name"], tm=m["time_str"]: self._delete_med_row(rid, md, mn, tm)
                        )
                        self.med_table.setCellWidget(m_i, 3, btn_del_m)

                if c_span == "Day":
                    day_recs_asc = sorted(day_recs, key=lambda r: r["timestamp"].replace("T", " ").replace("T", " "))
                    markers = []
                    if day_recs_asc:
                        bp_mins = [int(r["timestamp"][11:13]) * 60 + int(r["timestamp"][14:16]) for r in day_recs_asc]
                        top_y = max(float(r["systolic"]) for r in day_recs_asc) + 6.0
                        for m in meds_today:
                            mt = m["time_str"]
                            m_min = int(mt[:2]) * 60 + int(mt[3:5])
                            if len(bp_mins) == 1 or m_min <= bp_mins[0]:
                                mx = 0.0
                            elif m_min >= bp_mins[-1]:
                                mx = float(len(bp_mins) - 1)
                            else:
                                mx = 0.0
                                for idx_b in range(len(bp_mins) - 1):
                                    if bp_mins[idx_b] <= m_min <= bp_mins[idx_b + 1]:
                                        span = max(1, bp_mins[idx_b + 1] - bp_mins[idx_b])
                                        mx = idx_b + (m_min - bp_mins[idx_b]) / span
                                        break
                            markers.append((mx, top_y, m["med_name"]))
                    self.chart.render_data(
                        f"BP Response to Meds ({d_str})",
                        [r["timestamp"][11:16] for r in day_recs_asc],
                        [float(r["systolic"]) for r in day_recs_asc],
                        [float(r["diastolic"]) for r in day_recs_asc],
                        la="Systolic", lb="Diastolic", med_markers=markers
                    )
                else:
                    markers = []
                    if range_recs:
                        top_y = max(float(r["systolic"]) for r in range_recs) + 6.0
                        seen_dates = set()
                        for idx_r, r in enumerate(range_recs):
                            rd = r["timestamp"][:10]
                            if rd not in seen_dates and get_meds_for_date(rd):
                                markers.append((float(idx_r), top_y, "Meds"))
                                seen_dates.add(rd)
                    self.chart.render_data(
                        f"Blood Pressure Trend ({c_span})",
                        [r["timestamp"][5:10] for r in range_recs],
                        [float(r["systolic"]) for r in range_recs],
                        [float(r["diastolic"]) for r in range_recs],
                        la="Systolic", lb="Diastolic", med_markers=markers
                    )

            elif self.key == "Heart Rate & SpO2":
                day_recs = c.execute("SELECT * FROM vitals_log WHERE metric_type IN ('Resting HR','HR','Heart Rate','SpO2') AND timestamp LIKE ? ORDER BY timestamp ASC", (f"{d_str}%",)).fetchall()
                self._populate_table(
                    ["Time", "Vital & Reading"],
                    [[r["timestamp"][11:16], f"{r['metric_type']}: {int(round(r['value']))}{'%' if r['metric_type']=='SpO2' else ' bpm'}"] for r in reversed(day_recs)]
                )
                if c_span == "Day":
                    day_hr = [r for r in day_recs if r["metric_type"] in ("Resting HR", "HR", "Heart Rate")]
                    self.chart.render_data(f"Heart Rate ({d_str})", [r["timestamp"][11:16] for r in day_hr], [float(r["value"]) for r in day_hr], la="Heart Rate (bpm)")
                else:
                    range_hr = c.execute(
                        "SELECT * FROM vitals_log WHERE metric_type IN ('Resting HR','HR','Heart Rate') AND substr(timestamp, 1, 10) >= ? AND substr(timestamp, 1, 10) <= ? ORDER BY timestamp ASC",
                        (cutoff_str, d_str)
                    ).fetchall()
                    self.chart.render_data(f"Heart Rate Trend ({c_span})", [r["timestamp"][5:10] for r in range_hr], [float(r["value"]) for r in range_hr], la="Heart Rate (bpm)")

            elif self.key == "Body Weight":
                day_recs = c.execute("SELECT * FROM vitals_log WHERE metric_type='Weight' AND timestamp LIKE ? ORDER BY timestamp ASC", (f"{d_str}%",)).fetchall()
                self._populate_table(
                    ["Time", "Recorded Body Weight"],
                    [[r["timestamp"][11:16], f"{r['value']:.1f} kg"] for r in reversed(day_recs)]
                )
                if c_span == "Day":
                    self.chart.render_data(f"Body Weight ({d_str})", [r["timestamp"][11:16] for r in day_recs], [float(r["value"]) for r in day_recs], la="Weight (kg)")
                else:
                    range_wt = c.execute(
                        "SELECT * FROM vitals_log WHERE metric_type='Weight' AND substr(timestamp, 1, 10) >= ? AND substr(timestamp, 1, 10) <= ? ORDER BY timestamp ASC",
                        (cutoff_str, d_str)
                    ).fetchall()
                    self.chart.render_data(f"Body Weight Trajectory ({c_span})", [r["timestamp"][5:10] for r in range_wt], [float(r["value"]) for r in range_wt], la="Weight (kg)")

            elif self.key == "Nutrition":
                ensure_meal_group_columns()
                day_recs = c.execute("SELECT * FROM meals_log WHERE timestamp LIKE ? ORDER BY timestamp ASC", (f"{d_str}%",)).fetchall()
                rev_meals = list(reversed(day_recs))
                self.table.setColumnCount(4)
                self.table.setHorizontalHeaderLabels(["Time", "Meal Composition & Total Calories", "Edit", "Del"])
                th = self.table.horizontalHeader()
                th.setSectionResizeMode(0, QHeaderView.Fixed); self.table.setColumnWidth(0, 72)
                th.setSectionResizeMode(1, QHeaderView.Stretch)
                th.setSectionResizeMode(2, QHeaderView.Fixed); self.table.setColumnWidth(2, 62)
                th.setSectionResizeMode(3, QHeaderView.Fixed); self.table.setColumnWidth(3, 48)
                self.table.setRowCount(len(rev_meals))
                for r_i, r in enumerate(rev_meals):
                    t_it = QTableWidgetItem(r["timestamp"][11:16])
                    t_it.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(r_i, 0, t_it)

                    desc = f"{r['food_name']}  •  Total: {r['kcal']:.0f} kcal"
                    d_it = QTableWidgetItem(desc)
                    d_it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    self.table.setItem(r_i, 1, d_it)

                    m_dict = dict(r)
                    btn_ed = QPushButton("Edit")
                    btn_ed.setStyleSheet("background-color: #0284c7; color: #ffffff; font-weight: bold; padding: 3px 6px; border-radius: 4px;")
                    btn_ed.clicked.connect(lambda _, md=m_dict: self._edit_meal_row(md))
                    self.table.setCellWidget(r_i, 2, btn_ed)

                    btn_rm = QPushButton("✕")
                    btn_rm.setStyleSheet("background-color: #b71c1c; color: #ffffff; font-weight: bold; padding: 3px 6px; border-radius: 4px;")
                    btn_rm.clicked.connect(lambda _, mid=r["id"]: self._delete_meal_row(mid))
                    self.table.setCellWidget(r_i, 3, btn_rm)
                if c_span == "Day":
                    # Build a smooth 24-hour curve (every 5 mins) with rounded cosine arches at logged meals
                    meal_by_min = {}
                    for r in day_recs:
                        t_s = r["timestamp"][11:16]
                        try:
                            m_idx = int(t_s[:2]) * 60 + int(t_s[3:5])
                        except Exception:
                            m_idx = 12 * 60
                        meal_by_min[m_idx] = meal_by_min.get(m_idx, 0.0) + float(r["kcal"])

                    half_width = 40.0  # 40-minute smooth arch radius so apexes are rounded, not pointy
                    grid_mins = list(range(0, 1440, 5))
                    for m_idx in meal_by_min:
                        if m_idx not in grid_mins:
                            grid_mins.append(m_idx)
                    grid_mins.sort()

                    labels_24, vals_24 = [], []
                    for gm in grid_mins:
                        lbl = f"{gm // 60:02d}:00" if gm % 60 == 0 else ""
                        y_val = 0.0
                        for m_idx, tot_kc in meal_by_min.items():
                            dist = abs(gm - m_idx)
                            if dist <= half_width:
                                # Raised cosine arch: smooth rounded peak at dist=0, smooth taper to 0 at edges
                                arch = tot_kc * 0.5 * (1.0 + math.cos(math.pi * dist / half_width))
                                y_val = max(y_val, arch)
                        labels_24.append(lbl)
                        vals_24.append(round(y_val, 1))

                    # Draw smooth curve without dense dots on every 5-min grid point
                    self.chart.ax.clear()
                    self.chart.ax.set_facecolor((0.08, 0.10, 0.15, 0.65))
                    self.chart.ax.tick_params(colors="#e2e8f0", labelsize=10)
                    for sp in self.chart.ax.spines.values():
                        sp.set_color((0.45, 0.52, 0.65, 0.45))
                    self.chart.ax.grid(True, color=(0.45, 0.52, 0.65, 0.25), linestyle="--", linewidth=0.8)
                    day_tot_kcal = sum(float(r["kcal"]) for r in day_recs)
                    self.chart.ax.set_title(f"24h Meal Curve ({d_str})  •  Day Total: {day_tot_kcal:,.0f} kcal", color="#ffffff", fontsize=13, fontweight="bold", pad=10)

                    x_pts = list(range(len(vals_24)))
                    self.chart.ax.plot(x_pts, vals_24, color="#ffd54f", linewidth=2.6)
                    self.chart.ax.fill_between(x_pts, vals_24, 0.0, color="#ffe082", alpha=0.25)

                    # Place glowing peak markers & HH:mm labels right at each logged meal apex
                    peak_x, peak_y = [], []
                    for m_idx, tot_kc in sorted(meal_by_min.items()):
                        xi = grid_mins.index(m_idx)
                        peak_x.append(xi)
                        peak_y.append(tot_kc)
                        self.chart.ax.annotate(
                            f"{m_idx // 60:02d}:{m_idx % 60:02d}\n({tot_kc:.0f} kcal)",
                            xy=(xi, tot_kc), xytext=(0, 8), textcoords="offset points",
                            ha="center", fontsize=9, fontweight="bold", color="#fff8e1"
                        )
                    if peak_x:
                        self.chart.ax.scatter(peak_x, peak_y, color="#ffd54f", edgecolor="#ffffff", s=55, zorder=5)
                        self.chart.ax.set_ylim(0, max(peak_y) * 1.24)

                    tick_idx = [i for i, l in enumerate(labels_24) if l and (int(l[:2]) % 3 == 0)]
                    self.chart.ax.set_xticks(tick_idx)
                    self.chart.ax.set_xticklabels([labels_24[i] for i in tick_idx], rotation=0, ha="center")
                    self.chart.fig.tight_layout()
                    self.chart.draw()
                else:
                    range_meals = c.execute(
                        "SELECT substr(timestamp, 1, 10) AS full_d, SUM(kcal) AS tot_kcal FROM meals_log WHERE substr(timestamp, 1, 10) >= ? AND substr(timestamp, 1, 10) <= ? GROUP BY substr(timestamp, 1, 10) ORDER BY substr(timestamp, 1, 10) ASC",
                        (cutoff_str, d_str)
                    ).fetchall()
                    by_day = {r["full_d"]: float(r["tot_kcal"]) for r in range_meals}
                    labels_r, vals_r = [], []
                    cur_d = sel_qdate.addDays(-span_days)
                    while cur_d <= sel_qdate:
                        iso_d = cur_d.toString("yyyy-MM-dd")
                        labels_r.append(iso_d[5:10])
                        vals_r.append(by_day.get(iso_d, 0.0))
                        cur_d = cur_d.addDays(1)
                    period_tot_kcal = sum(vals_r)
                    self.chart.render_data(f"Calorie Intake ({c_span})  •  {c_span} Total: {period_tot_kcal:,.0f} kcal", labels_r, vals_r, la="Calories (kcal)")
