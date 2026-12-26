from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QComboBox, QTimeEdit, QTableWidget, QTableWidgetItem, QHeaderView, QCheckBox
)
from PySide6.QtCore import Qt, QTime, Signal, QObject
from shonga_health.database import get_conn
from shonga_health.meds_ai import (
    ensure_meds_tables, search_local_meds, get_med_common_doses,
    search_online_meds_async, is_date_override_enabled,
    set_date_override_enabled, get_meds_for_date
)

class _MedBridge(QObject):
    done_sig = Signal(dict, str)

class BpMedsManagerDialog(QDialog):
    def __init__(self, date_str: str, parent=None):
        super().__init__(parent)
        self.date_str = date_str
        ensure_meds_tables()
        self.setWindowTitle(f"Blood Pressure Medication Regimen — {date_str}")
        self.resize(860, 620)
        self.setStyleSheet("""
            QDialog { background-color: #141821; color: #f8fafc; }
            QLabel { color: #f8fafc; font-size: 16px; }
            QLineEdit, QComboBox, QTimeEdit {
                background-color: #202634; color: #ffffff;
                border: 1px solid #3a4559; border-radius: 6px;
                padding: 8px 12px; font-size: 16px;
            }
            QPushButton {
                background-color: #00acc1; color: #0b1016; font-weight: bold;
                border-radius: 6px; padding: 9px 16px; font-size: 15px;
            }
            QPushButton:hover { background-color: #26c6da; }
            QPushButton#delBtn { background-color: #d32f2f; color: #ffffff; }
            QPushButton#delBtn:hover { background-color: #ef5350; }
            QCheckBox { color: #ffd54f; font-size: 16px; font-weight: bold; spacing: 8px; }
            QCheckBox::indicator { width: 22px; height: 22px; }
            QTableWidget {
                background-color: #1a202c; color: #ffffff;
                gridline-color: #2d3748; font-size: 15px; border-radius: 8px;
            }
            QHeaderView::section {
                background-color: #263042; color: #00e5ff;
                font-weight: bold; font-size: 15px; padding: 7px; border: none;
            }
        """)

        self.bridge = _MedBridge()
        self.bridge.done_sig.connect(self._on_online_done)

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        hdr = QLabel("Blood Pressure Medication & Dosage Schedule")
        hdr.setStyleSheet("font-size: 22px; font-weight: bold; color: #00e5ff;")
        lay.addWidget(hdr)

        # Toggle Switch: Fixed Daily Schedule vs. Edit This Date Only
        mode_row = QHBoxLayout()
        self.chk_daily = QCheckBox(f"Edit Daily Schedule for {date_str} Only (Unchecked = Fixed Daily Regimen)")
        self.chk_daily.setChecked(is_date_override_enabled(date_str))
        self.chk_daily.toggled.connect(self._on_mode_toggled)
        mode_row.addWidget(self.chk_daily)
        mode_row.addStretch()
        lay.addLayout(mode_row)

        # Search Offline / Online Drug Catalog (including pharmaceutical companies)
        search_row = QHBoxLayout()
        self.search_in = QLineEdit()
        self.search_in.setPlaceholderText("Search medication, generic, or pharmaceutical company (e.g. Coversyl, Pfizer, Adcock)...")
        self.search_in.textChanged.connect(self._filter_meds)
        btn_web = QPushButton("Download / Search Online (OpenFDA)")
        btn_web.clicked.connect(self._search_online)
        search_row.addWidget(self.search_in, 1)
        search_row.addWidget(btn_web)
        lay.addLayout(search_row)

        self.status_lbl = QLabel("Select a medication below—common dosages are suggested automatically and can be edited.")
        self.status_lbl.setStyleSheet("color: #94a3b8; font-size: 14px;")
        lay.addWidget(self.status_lbl)

        # Medication Selector + Editable Dosage + Time + Add Button
        add_row = QHBoxLayout()
        self.med_combo = QComboBox()
        self.med_combo.setEditable(True)
        self.med_combo.addItems(search_local_meds(""))
        self.med_combo.currentTextChanged.connect(self._on_med_selected)

        self.dose_combo = QComboBox()
        self.dose_combo.setEditable(True)
        self.dose_combo.setMinimumWidth(145)
        self.dose_combo.setToolTip("Suggested common dosages (editable)")

        self.time_in = QTimeEdit(QTime(8, 0))
        self.time_in.setDisplayFormat("HH:mm")

        btn_add = QPushButton("+ Add to List")
        btn_add.clicked.connect(self._add_med)

        add_row.addWidget(self.med_combo, 3)
        add_row.addWidget(self.dose_combo, 1)
        add_row.addWidget(self.time_in)
        add_row.addWidget(btn_add)
        lay.addLayout(add_row)

        # Active Medication List Table
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Time", "Medication & Brand", "Dose", "Action"])
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Fixed); self.tbl.setColumnWidth(0, 95)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Fixed); self.tbl.setColumnWidth(2, 125)
        h.setSectionResizeMode(3, QHeaderView.Fixed); self.tbl.setColumnWidth(3, 110)
        self.tbl.verticalHeader().setVisible(False)
        lay.addWidget(self.tbl, 1)

        bot = QHBoxLayout()
        bot.addStretch()
        btn_done = QPushButton("Save & Close")
        btn_done.clicked.connect(self.accept)
        bot.addWidget(btn_done)
        lay.addLayout(bot)

        self._on_med_selected(self.med_combo.currentText())
        self._reload_table()

    def _on_mode_toggled(self, checked: bool):
        set_date_override_enabled(self.date_str, checked)
        self._reload_table()

    def _filter_meds(self, txt: str):
        matches = search_local_meds(txt)
        self.med_combo.blockSignals(True)
        self.med_combo.clear()
        self.med_combo.addItems(matches)
        if txt and not matches:
            self.med_combo.setEditText(txt)
        self.med_combo.blockSignals(False)
        self._on_med_selected(self.med_combo.currentText())

    def _on_med_selected(self, med_name: str):
        doses = get_med_common_doses(med_name.strip())
        cur = self.dose_combo.currentText()
        self.dose_combo.clear()
        self.dose_combo.addItems(doses)
        if doses:
            self.dose_combo.setCurrentText(doses[0])
        elif cur:
            self.dose_combo.setEditText(cur)

    def _search_online(self):
        q = self.search_in.text().strip()
        if not q:
            self.status_lbl.setText("Enter a drug or company name in the search box first.")
            return
        self.status_lbl.setText(f"Downloading matching medications from OpenFDA for '{q}'...")
        search_online_meds_async(q, lambda res, err: self.bridge.done_sig.emit(res or {}, err or ""))

    def _on_online_done(self, found: dict, err: str):
        if err:
            self.status_lbl.setText(err)
            return
        self._filter_meds(self.search_in.text())
        self.status_lbl.setText(f"Downloaded & saved {len(found)} medication(s) to your offline database.")

    def _add_med(self):
        med_name = self.med_combo.currentText().strip()
        dose = self.dose_combo.currentText().strip() or "1 tab"
        tm = self.time_in.time().toString("HH:mm")
        if not med_name:
            return
        with get_conn() as c:
            if self.chk_daily.isChecked():
                c.execute(
                    "INSERT INTO bp_meds_overrides (date_str, med_name, dose, time_str, taken) VALUES (?, ?, ?, ?, 1)",
                    (self.date_str, med_name, dose, tm)
                )
            else:
                c.execute(
                    "INSERT INTO bp_meds_regimen (med_name, dose, time_str, active) VALUES (?, ?, ?, 1)",
                    (med_name, dose, tm)
                )
        self._reload_table()

    def _remove_med(self, row_id: int, is_daily: bool):
        with get_conn() as c:
            if is_daily:
                c.execute("DELETE FROM bp_meds_overrides WHERE id=?", (row_id,))
            else:
                c.execute("DELETE FROM bp_meds_regimen WHERE id=?", (row_id,))
        self._reload_table()

    def _reload_table(self):
        items = get_meds_for_date(self.date_str)
        self.tbl.setRowCount(len(items))
        for idx, it in enumerate(items):
            for c_i, val in enumerate([it["time_str"], it["med_name"], it["dose"]]):
                cell = QTableWidgetItem(val)
                cell.setTextAlignment(Qt.AlignCenter if c_i != 1 else (Qt.AlignLeft | Qt.AlignVCenter))
                self.tbl.setItem(idx, c_i, cell)
            btn_rm = QPushButton("Remove")
            btn_rm.setObjectName("delBtn")
            is_daily = (it["mode"] == "Daily")
            btn_rm.clicked.connect(lambda _, rid=it["id"], d_flag=is_daily: self._remove_med(rid, d_flag))
            self.tbl.setCellWidget(idx, 3, btn_rm)
