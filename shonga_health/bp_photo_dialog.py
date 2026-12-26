import os, shutil, datetime
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QPushButton,
    QSpinBox, QTimeEdit, QComboBox, QFileDialog, QCheckBox
)
from PySide6.QtCore import Qt, QDate, QTime
from PySide6.QtGui import QPixmap, QImageReader
from shonga_health.database import get_conn
from shonga_health.date_picker import DateMenuSelector
from shonga_health.meds_ai import (
    ensure_meds_tables, search_local_meds, get_med_common_doses,
    set_date_override_enabled
)

def ensure_bp_photo_column():
    with get_conn() as c:
        cols = [r["name"] for r in c.execute("PRAGMA table_info(blood_pressure)").fetchall()]
        if "photo_path" not in cols:
            c.execute("ALTER TABLE blood_pressure ADD COLUMN photo_path TEXT DEFAULT ''")

def extract_photo_datetime(image_path: str) -> tuple[QDate | None, QTime | None]:
    # 1. Try PIL/Pillow EXIF DateTimeOriginal
    try:
        from PIL import Image
        with Image.open(image_path) as im:
            exif = im.getexif()
            if exif:
                for tag_id in (36867, 36868, 306):  # DateTimeOriginal, DateTimeDigitized, DateTime
                    val = exif.get(tag_id)
                    if val and isinstance(val, str) and len(val) >= 16:
                        # Format: "YYYY:MM:DD HH:MM:SS"
                        parts = val.strip().split(" ")
                        d_p = parts[0].replace(":", "-").split("-")
                        t_p = parts[1].split(":")
                        qd = QDate(int(d_p[0]), int(d_p[1]), int(d_p[2]))
                        qt = QTime(int(t_p[0]), int(t_p[1]), int(t_p[2]) if len(t_p) > 2 else 0)
                        if qd.isValid() and qt.isValid():
                            return qd, qt
    except Exception:
        pass

    # 2. Fallback to file modification timestamp
    try:
        mtime = os.path.getmtime(image_path)
        dt = datetime.datetime.fromtimestamp(mtime)
        return QDate(dt.year, dt.month, dt.day), QTime(dt.hour, dt.minute, dt.second)
    except Exception:
        return None, None

class PhotoBloodPressureDialog(QDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__(parent)
        ensure_bp_photo_column()
        self.setWindowTitle("Log Blood Pressure Reading (with Photo & Metadata)")
        self.setMinimumWidth(640)
        self.setStyleSheet("""
            QDialog { background-color: #181b22; color: #f0f4f8; }
            QLabel { color: #e2e8f0; font-size: 20px; }
            QSpinBox, QTimeEdit, QComboBox {
                background-color: #252a34; color: #ffffff;
                border: 1px solid #3a4152; border-radius: 6px;
                padding: 10px 14px; font-size: 20px;
            }
            QCheckBox { color: #00e5ff; font-size: 16px; font-weight: bold; spacing: 8px; }
            QCheckBox::indicator { width: 20px; height: 20px; }
            QPushButton {
                background-color: #ff5252; color: #ffffff;
                font-weight: bold; border-radius: 7px; padding: 11px 18px; font-size: 18px;
            }
            QPushButton:hover { background-color: #ff7070; }
            QPushButton#photoBtn { background-color: #00acc1; color: #0b1016; }
            QPushButton#photoBtn:hover { background-color: #26c6da; }
            QPushButton#cancelBtn { background-color: #2d3340; color: #cbd5e1; }
        """)

        self._photo_src_path = ""
        self._exif_date = None
        self._exif_time = None

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        hdr = QLabel("Log Blood Pressure Reading")
        hdr.setStyleSheet("font-size: 24px; font-weight: bold; color: #ff5252;")
        lay.addWidget(hdr)

        # Photo Picker & EXIF Metadata Row
        photo_row = QHBoxLayout()
        btn_photo = QPushButton("📷 Select BP Monitor Photo")
        btn_photo.setObjectName("photoBtn")
        btn_photo.clicked.connect(self._pick_photo)
        self.photo_status = QLabel("No photo attached")
        self.photo_status.setStyleSheet("font-size: 14px; color: #94a3b8;")
        photo_row.addWidget(btn_photo)
        photo_row.addWidget(self.photo_status, 1)
        lay.addLayout(photo_row)

        self.chk_use_exif = QCheckBox("Use Photo Metadata Date & Time (Uncheck to enter manually)")
        self.chk_use_exif.setChecked(True)
        self.chk_use_exif.setEnabled(False)
        self.chk_use_exif.toggled.connect(self._on_exif_toggled)
        lay.addWidget(self.chk_use_exif)

        self.preview_lbl = QLabel()
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        self.preview_lbl.setMaximumHeight(160)
        self.preview_lbl.hide()
        lay.addWidget(self.preview_lbl)

        form = QFormLayout()
        form.setSpacing(10)
        self.date_in = DateMenuSelector(default_date, font_size=18, pad_v=8)
        self.time_in = QTimeEdit(QTime.currentTime())
        self.time_in.setDisplayFormat("HH:mm")
        self.sys_in = QSpinBox(); self.sys_in.setRange(50, 260); self.sys_in.setValue(120); self.sys_in.setSuffix(" mmHg")
        self.dia_in = QSpinBox(); self.dia_in.setRange(30, 180); self.dia_in.setValue(80); self.dia_in.setSuffix(" mmHg")
        self.pulse_in = QSpinBox(); self.pulse_in.setRange(30, 230); self.pulse_in.setValue(72); self.pulse_in.setSuffix(" bpm")
        self.ctx_in = QComboBox(); self.ctx_in.addItems(["At Rest", "Post-Exercise", "Morning", "Evening"])

        form.addRow("Date:", self.date_in)
        form.addRow("Time:", self.time_in)
        form.addRow("Systolic:", self.sys_in)
        form.addRow("Diastolic:", self.dia_in)
        form.addRow("Pulse:", self.pulse_in)
        form.addRow("Context:", self.ctx_in)
        lay.addLayout(form)

        btns = QHBoxLayout()
        b_cancel = QPushButton("Cancel"); b_cancel.setObjectName("cancelBtn"); b_cancel.clicked.connect(self.reject)
        b_save = QPushButton("Save Reading"); b_save.clicked.connect(self._save)
        btns.addWidget(b_cancel); btns.addWidget(b_save)
        lay.addLayout(btns)

    def _pick_photo(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self, "Select Blood Pressure Monitor Photo", os.path.expanduser("~/Pictures"),
            "Images (*.png *.jpg *.jpeg *.webp *.heic);;All Files (*)"
        )
        if not fpath:
            return
        self._photo_src_path = fpath
        self.photo_status.setText(os.path.basename(fpath))
        pix = QPixmap(fpath)
        if not pix.isNull():
            self.preview_lbl.setPixmap(pix.scaled(320, 155, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.preview_lbl.show()

        qd, qt = extract_photo_datetime(fpath)
        if qd and qt:
            self._exif_date, self._exif_time = qd, qt
            self.chk_use_exif.setEnabled(True)
            self.chk_use_exif.setChecked(True)
            self.date_in.setDate(qd)
            self.time_in.setTime(qt)
            self.photo_status.setText(f"{os.path.basename(fpath)}  (Metadata: {qd.toString('yyyy-MM-dd')} {qt.toString('HH:mm')})")

    def _on_exif_toggled(self, checked: bool):
        if checked and self._exif_date and self._exif_time:
            self.date_in.setDate(self._exif_date)
            self.time_in.setTime(self._exif_time)

    def _save(self):
        d = self.date_in.date().toString("yyyy-MM-dd")
        tm = self.time_in.time().toString("HH:mm:00")
        ts = f"{d} {tm}"
        saved_photo = ""
        if self._photo_src_path and os.path.exists(self._photo_src_path):
            dest_dir = os.path.expanduser("~/.local/share/shonga-health/bp_photos")
            os.makedirs(dest_dir, exist_ok=True)
            ext = os.path.splitext(self._photo_src_path)[1] or ".jpg"
            dest_path = os.path.join(dest_dir, f"bp_{d}_{tm.replace(':', '')}{ext}")
            try:
                shutil.copy2(self._photo_src_path, dest_path)
                saved_photo = dest_path
            except Exception:
                saved_photo = self._photo_src_path

        with get_conn() as c:
            c.execute(
                "INSERT INTO blood_pressure (timestamp, systolic, diastolic, pulse, context, source, photo_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ts, self.sys_in.value(), self.dia_in.value(), self.pulse_in.value(), self.ctx_in.currentText(), "Photo" if saved_photo else "Manual", saved_photo)
            )
        self.accept()

class QuickLogMedTimeDialog(QDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__(parent)
        ensure_meds_tables()
        self.setWindowTitle("Log Blood Pressure Medication Time")
        self.resize(740, 560)
        self.setStyleSheet("""
            QDialog { background-color: #181b22; color: #f0f4f8; }
            QLabel { color: #e2e8f0; font-size: 16px; }
            QLineEdit, QComboBox, QTimeEdit {
                background-color: #252a34; color: #ffffff;
                border: 1px solid #3a4152; border-radius: 6px;
                padding: 8px 12px; font-size: 16px;
            }
            QCheckBox { color: #ffffff; font-size: 16px; font-weight: bold; spacing: 8px; }
            QCheckBox::indicator { width: 22px; height: 22px; }
            QPushButton {
                background-color: #00e5ff; color: #0b1016;
                font-weight: bold; border-radius: 7px; padding: 10px 18px; font-size: 16px;
            }
            QPushButton:hover { background-color: #4dd0e1; }
            QPushButton#addBtn { background-color: #00acc1; color: #0b1016; padding: 8px 14px; }
            QPushButton#rmBtn { background-color: #b71c1c; color: #ffffff; padding: 4px 10px; border-radius: 5px; }
            QPushButton#cancelBtn { background-color: #2d3340; color: #cbd5e1; }
            QTableWidget {
                background-color: #1e2430; color: #ffffff;
                gridline-color: #2f384a; font-size: 15px; border-radius: 8px;
            }
            QHeaderView::section {
                background-color: #263042; color: #00e5ff;
                font-weight: bold; font-size: 15px; padding: 7px; border: none;
            }
        """)

        from PySide6.QtWidgets import QTableWidget, QHeaderView, QLineEdit
        from shonga_health.meds_ai import get_meds_for_date

        self._get_meds_for_date = get_meds_for_date
        self._QLineEdit = QLineEdit

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        hdr = QLabel("Log Time of Blood Pressure Medications")
        hdr.setStyleSheet("font-size: 22px; font-weight: bold; color: #00e5ff;")
        lay.addWidget(hdr)

        sub = QLabel("All listed medications are ticked by default. Edit any dose, untick skipped meds, or add/remove items below.")
        sub.setStyleSheet("font-size: 14px; color: #94a3b8;")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        # Date & Time Taken Bar
        dt_row = QHBoxLayout()
        dt_row.setSpacing(12)
        dt_row.addWidget(QLabel("Date:"))
        self.date_in = DateMenuSelector(default_date, font_size=16, pad_v=7)
        self.date_in.dateChanged.connect(self._load_checklist)
        dt_row.addWidget(self.date_in)

        dt_row.addWidget(QLabel("Time Taken:"))
        self.time_in = QTimeEdit(QTime.currentTime())
        self.time_in.setDisplayFormat("HH:mm")
        dt_row.addWidget(self.time_in)
        dt_row.addStretch()
        lay.addLayout(dt_row)

        # Checklist Table of Listed Meds (Tick Box | Medication | Editable Dose | Subtract)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Take", "Medication & Brand", "Dose (Editable)", "Remove"])
        th = self.tbl.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.Fixed); self.tbl.setColumnWidth(0, 65)
        th.setSectionResizeMode(1, QHeaderView.Stretch)
        th.setSectionResizeMode(2, QHeaderView.Fixed); self.tbl.setColumnWidth(2, 155)
        th.setSectionResizeMode(3, QHeaderView.Fixed); self.tbl.setColumnWidth(3, 85)
        self.tbl.verticalHeader().setVisible(False)
        lay.addWidget(self.tbl, 1)

        # Quick Add Medication Row (Add new med directly into the list)
        add_row = QHBoxLayout()
        self.add_med_combo = QComboBox()
        self.add_med_combo.setEditable(True)
        self.add_med_combo.addItems(search_local_meds(""))
        self.add_med_combo.currentTextChanged.connect(self._on_add_med_changed)

        self.add_dose_combo = QComboBox()
        self.add_dose_combo.setEditable(True)
        self.add_dose_combo.setMinimumWidth(135)

        btn_add = QPushButton("+ Add Med")
        btn_add.setObjectName("addBtn")
        btn_add.clicked.connect(self._add_to_list)

        add_row.addWidget(self.add_med_combo, 3)
        add_row.addWidget(self.add_dose_combo, 1)
        add_row.addWidget(btn_add)
        lay.addLayout(add_row)

        btns = QHBoxLayout()
        b_cancel = QPushButton("Cancel"); b_cancel.setObjectName("cancelBtn"); b_cancel.clicked.connect(self.reject)
        b_save = QPushButton("Log All Checked Meds at Selected Time"); b_save.clicked.connect(self._save)
        btns.addWidget(b_cancel); btns.addWidget(b_save)
        lay.addLayout(btns)

        self._on_add_med_changed(self.add_med_combo.currentText())
        self._load_checklist()

    def _on_add_med_changed(self, name: str):
        doses = get_med_common_doses(name.strip())
        self.add_dose_combo.clear()
        self.add_dose_combo.addItems(doses)
        if doses:
            self.add_dose_combo.setCurrentText(doses[0])

    def _load_checklist(self):
        d_str = self.date_in.date().toString("yyyy-MM-dd")
        items = self._get_meds_for_date(d_str)
        self.tbl.setRowCount(len(items))
        self._row_widgets = []
        for idx, it in enumerate(items):
            chk = QCheckBox()
            chk.setChecked(True)
            chk_wrap = QHBoxLayout()
            chk_wrap.setContentsMargins(0, 0, 0, 0)
            chk_wrap.setAlignment(Qt.AlignCenter)
            chk_wrap.addWidget(chk)
            from PySide6.QtWidgets import QWidget
            w_cell = QWidget()
            w_cell.setLayout(chk_wrap)
            self.tbl.setCellWidget(idx, 0, w_cell)

            lbl_med = QLabel(it["med_name"])
            lbl_med.setStyleSheet("padding-left: 6px; font-size: 15px;")
            self.tbl.setCellWidget(idx, 1, lbl_med)

            dose_edit = self._QLineEdit(it["dose"])
            dose_edit.setStyleSheet("padding: 4px 8px; font-size: 15px;")
            self.tbl.setCellWidget(idx, 2, dose_edit)

            btn_rm = QPushButton("✕")
            btn_rm.setObjectName("rmBtn")
            btn_rm.setToolTip("Remove medication from list")
            btn_rm.clicked.connect(lambda _, r=idx: self._remove_row(r))
            self.tbl.setCellWidget(idx, 3, btn_rm)

            self._row_widgets.append((chk, it["med_name"], dose_edit, it["id"], it["mode"]))

    def _add_to_list(self):
        med = self.add_med_combo.currentText().strip()
        dose = self.add_dose_combo.currentText().strip() or "1 tab"
        tm = self.time_in.time().toString("HH:mm")
        if not med:
            return
        with get_conn() as c:
            c.execute(
                "INSERT INTO bp_meds_regimen (med_name, dose, time_str, active) VALUES (?, ?, ?, 1)",
                (med, dose, tm)
            )
        self._load_checklist()

    def _remove_row(self, row_idx: int):
        if row_idx < 0 or row_idx >= len(self._row_widgets):
            return
        _, _, _, rid, mode = self._row_widgets[row_idx]
        with get_conn() as c:
            if mode == "Daily":
                c.execute("DELETE FROM bp_meds_overrides WHERE id=?", (rid,))
            else:
                c.execute("DELETE FROM bp_meds_regimen WHERE id=?", (rid,))
        self._load_checklist()

    def _save(self):
        d_str = self.date_in.date().toString("yyyy-MM-dd")
        tm = self.time_in.time().toString("HH:mm")
        checked_entries = []
        for chk, med_name, dose_edit, _, _ in self._row_widgets:
            if chk.isChecked():
                dose_val = dose_edit.text().strip() or "1 tab"
                checked_entries.append((med_name, dose_val))

        set_date_override_enabled(d_str, True)
        with get_conn() as c:
            c.execute("DELETE FROM bp_meds_overrides WHERE date_str=? AND time_str=?", (d_str, tm))
            for med_name, dose_val in checked_entries:
                c.execute(
                    "INSERT INTO bp_meds_overrides (date_str, med_name, dose, time_str, taken) VALUES (?, ?, ?, ?, 1)",
                    (d_str, med_name, dose_val, tm)
                )
        self.accept()


class MedDoseLogsDialog(QDialog):
    def __init__(self, default_date: QDate, parent=None):
        super().__init__(parent)
        ensure_meds_tables()
        self.setWindowTitle("Medication Dose Logs & Time Markers")
        self.resize(780, 560)
        self.setStyleSheet("""
            QDialog { background-color: #141821; color: #f8fafc; }
            QLabel { color: #f8fafc; font-size: 16px; }
            QPushButton {
                background-color: #00acc1; color: #0b1016; font-weight: bold;
                border-radius: 6px; padding: 8px 14px; font-size: 14px;
            }
            QPushButton:hover { background-color: #26c6da; }
            QPushButton#delGroupBtn {
                background-color: #b71c1c; color: #ffffff; font-weight: bold;
                border-radius: 5px; padding: 5px 10px; font-size: 13px;
            }
            QPushButton#delGroupBtn:hover { background-color: #e53935; }
            QPushButton#delItemBtn {
                background-color: #7f1d1d; color: #fecaca; font-weight: bold;
                border-radius: 4px; padding: 3px 8px; font-size: 13px;
            }
            QPushButton#delItemBtn:hover { background-color: #dc2626; color: #ffffff; }
            QTableWidget {
                background-color: #1a202c; color: #ffffff;
                gridline-color: #2d3748; font-size: 15px; border-radius: 8px;
            }
            QHeaderView::section {
                background-color: #263042; color: #00e5ff;
                font-weight: bold; font-size: 15px; padding: 7px; border: none;
            }
        """)

        from collections import defaultdict
        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView
        from PySide6.QtGui import QColor, QBrush
        from shonga_health.meds_ai import get_meds_for_date, is_date_override_enabled

        self._defaultdict = defaultdict
        self._QTableWidgetItem = QTableWidgetItem
        self._QColor = QColor
        self._QBrush = QBrush
        self._get_meds_for_date = get_meds_for_date
        self._is_override = is_date_override_enabled

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        top = QHBoxLayout()
        hdr = QLabel("Logged Medication Times & Taken Doses")
        hdr.setStyleSheet("font-size: 21px; font-weight: bold; color: #00e5ff;")
        self.date_in = DateMenuSelector(default_date, font_size=16, pad_v=7)
        self.date_in.dateChanged.connect(self._reload)
        top.addWidget(hdr); top.addStretch(); top.addWidget(self.date_in)
        lay.addLayout(top)

        self.mode_lbl = QLabel("")
        self.mode_lbl.setStyleSheet("color: #ffd54f; font-size: 14px; font-weight: bold;")
        lay.addWidget(self.mode_lbl)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Time Marker", "Medication & Brand", "Dose", "Delete Options"])
        th = self.tbl.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.Fixed); self.tbl.setColumnWidth(0, 125)
        th.setSectionResizeMode(1, QHeaderView.Stretch)
        th.setSectionResizeMode(2, QHeaderView.Fixed); self.tbl.setColumnWidth(2, 115)
        th.setSectionResizeMode(3, QHeaderView.Fixed); self.tbl.setColumnWidth(3, 195)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.tbl, 1)

        bot = QHBoxLayout()
        btn_add_time = QPushButton("+ Log New Meds Time")
        btn_add_time.clicked.connect(self._open_add_time)
        btn_close = QPushButton("Done")
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_add_time); bot.addStretch(); bot.addWidget(btn_close)
        lay.addLayout(bot)

        self._reload()

    def _open_add_time(self):
        dlg = QuickLogMedTimeDialog(self.date_in.date(), self)
        if dlg.exec():
            self._reload()

    def _delete_time_group(self, time_str: str):
        d_str = self.date_in.date().toString("yyyy-MM-dd")
        set_date_override_enabled(d_str, True)
        with get_conn() as c:
            c.execute("DELETE FROM bp_meds_overrides WHERE date_str=? AND time_str=?", (d_str, time_str))
        self._reload()

    def _delete_single_med(self, med_id: int, mode: str, med_name: str, time_str: str):
        d_str = self.date_in.date().toString("yyyy-MM-dd")
        with get_conn() as c:
            if mode == "Daily":
                c.execute("DELETE FROM bp_meds_overrides WHERE id=?", (med_id,))
            else:
                set_date_override_enabled(d_str, True)
                c.execute(
                    "DELETE FROM bp_meds_overrides WHERE date_str=? AND med_name=? AND time_str=?",
                    (d_str, med_name, time_str)
                )
        self._reload()

    def _reload(self):
        d_str = self.date_in.date().toString("yyyy-MM-dd")
        is_ov = self._is_override(d_str)
        self.mode_lbl.setText(
            f"Date: {d_str}  •  Schedule Mode: {'Daily Custom Log' if is_ov else 'Fixed Daily Regimen'}"
        )
        items = self._get_meds_for_date(d_str)
        grouped = self._defaultdict(list)
        for it in items:
            grouped[it["time_str"]].append(it)

        # Build flat list of (is_header, time_str, item_dict_or_count)
        display_rows = []
        for tm in sorted(grouped.keys()):
            meds_at_tm = grouped[tm]
            display_rows.append((True, tm, len(meds_at_tm)))
            for m in meds_at_tm:
                display_rows.append((False, tm, m))

        self.tbl.setRowCount(len(display_rows))
        for r_i, (is_hdr, tm, payload) in enumerate(display_rows):
            if is_hdr:
                c0 = self._QTableWidgetItem(f"▼  {tm}")
                c0.setTextAlignment(Qt.AlignCenter)
                c0.setForeground(self._QBrush(self._QColor("#00e5ff")))
                c0.setBackground(self._QBrush(self._QColor("#232d3f")))
                self.tbl.setItem(r_i, 0, c0)

                c1 = self._QTableWidgetItem(f"TIME MARKER — All Meds Taken ({payload} item{'s' if payload != 1 else ''})")
                c1.setForeground(self._QBrush(self._QColor("#ffd54f")))
                c1.setBackground(self._QBrush(self._QColor("#232d3f")))
                self.tbl.setItem(r_i, 1, c1)

                c2 = self._QTableWidgetItem("Group")
                c2.setTextAlignment(Qt.AlignCenter)
                c2.setForeground(self._QBrush(self._QColor("#94a3b8")))
                c2.setBackground(self._QBrush(self._QColor("#232d3f")))
                self.tbl.setItem(r_i, 2, c2)

                btn_del_all = QPushButton("✕ Delete Time & All Meds")
                btn_del_all.setObjectName("delGroupBtn")
                btn_del_all.setToolTip("Delete this time marker and all medications logged at this time")
                btn_del_all.clicked.connect(lambda _, t=tm: self._delete_time_group(t))
                self.tbl.setCellWidget(r_i, 3, btn_del_all)
            else:
                m = payload
                c0 = self._QTableWidgetItem("   ↳")
                c0.setTextAlignment(Qt.AlignCenter)
                c0.setForeground(self._QBrush(self._QColor("#64748b")))
                self.tbl.setItem(r_i, 0, c0)

                c1 = self._QTableWidgetItem(m["med_name"])
                self.tbl.setItem(r_i, 1, c1)

                c2 = self._QTableWidgetItem(m["dose"])
                c2.setTextAlignment(Qt.AlignCenter)
                self.tbl.setItem(r_i, 2, c2)

                btn_del_one = QPushButton("✕ Remove Med")
                btn_del_one.setObjectName("delItemBtn")
                btn_del_one.setToolTip("Remove only this medication from this time marker")
                btn_del_one.clicked.connect(
                    lambda _, rid=m["id"], md=m["mode"], mn=m["med_name"], t=tm: self._delete_single_med(rid, md, mn, t)
                )
                self.tbl.setCellWidget(r_i, 3, btn_del_one)
