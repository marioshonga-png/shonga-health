import json
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QComboBox, QDoubleSpinBox, QTimeEdit, QTableWidget, QTableWidgetItem,
    QHeaderView
)
from PySide6.QtCore import Qt, QDate, QTime, Signal, QObject
from shonga_health.database import get_conn
from shonga_health.date_picker import DateMenuSelector
from shonga_health.nutrition_ai import (
    search_local_foods, get_food_nutrients, search_open_food_facts_async
)

class _MealFoodBridge(QObject):
    done_sig = Signal(dict, str)

def ensure_meal_group_columns():
    with get_conn() as c:
        cols = [r["name"] for r in c.execute("PRAGMA table_info(meals_log)").fetchall()]
        if "meal_title" not in cols:
            c.execute("ALTER TABLE meals_log ADD COLUMN meal_title TEXT DEFAULT ''")
        if "composition_json" not in cols:
            c.execute("ALTER TABLE meals_log ADD COLUMN composition_json TEXT DEFAULT ''")

class MealComposerDialog(QDialog):
    def __init__(self, default_date: QDate, parent=None, existing_meal: dict | None = None):
        if isinstance(parent, dict) and existing_meal is None:
            existing_meal = parent
            parent = None
        super().__init__(parent)
        ensure_meal_group_columns()
        self.existing_meal = existing_meal
        self.setWindowTitle("Edit Logged Meal" if existing_meal else "Log Complete Meal (Multi-Ingredient)")
        self.resize(820, 620)
        self.setStyleSheet("""
            QDialog { background-color: #141821; color: #f8fafc; }
            QLabel { color: #f8fafc; font-size: 16px; }
            QLineEdit, QComboBox, QDoubleSpinBox, QTimeEdit {
                background-color: #202634; color: #ffffff;
                border: 1px solid #3a4559; border-radius: 6px;
                padding: 8px 12px; font-size: 16px;
            }
            QPushButton {
                background-color: #ffd54f; color: #141821; font-weight: bold;
                border-radius: 6px; padding: 9px 16px; font-size: 15px;
            }
            QPushButton:hover { background-color: #ffe082; }
            QPushButton#webBtn { background-color: #00acc1; color: #0b1016; }
            QPushButton#webBtn:hover { background-color: #26c6da; }
            QPushButton#rmBtn { background-color: #b71c1c; color: #ffffff; padding: 4px 10px; border-radius: 5px; }
            QPushButton#delMealBtn { background-color: #b71c1c; color: #ffffff; }
            QPushButton#delMealBtn:hover { background-color: #e53935; }
            QPushButton#cancelBtn { background-color: #2d3340; color: #cbd5e1; }
            QTableWidget {
                background-color: #1a202c; color: #ffffff;
                gridline-color: #2d3748; font-size: 15px; border-radius: 8px;
            }
            QHeaderView::section {
                background-color: #263042; color: #ffd54f;
                font-weight: bold; font-size: 15px; padding: 7px; border: none;
            }
        """)

        self.bridge = _MealFoodBridge()
        self.bridge.done_sig.connect(self._on_online_done)
        self.items: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        hdr = QLabel("Edit Meal & Composition" if existing_meal else "Log Single Meal with Full Composition")
        hdr.setStyleSheet("font-size: 22px; font-weight: bold; color: #ffd54f;")
        lay.addWidget(hdr)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        self.title_in = QLineEdit()
        self.title_in.setPlaceholderText("Meal Name (e.g., Breakfast, Lunch, Dinner, Post-Workout Meal)...")
        self.title_in.setText(existing_meal.get("meal_title") or "Meal" if existing_meal else "Meal")

        init_date = default_date
        init_time = QTime.currentTime()
        if existing_meal and existing_meal.get("timestamp"):
            ts = existing_meal["timestamp"]
            try:
                y, m, d = int(ts[:4]), int(ts[5:7]), int(ts[8:10])
                init_date = QDate(y, m, d)
                hh, mm = int(ts[11:13]), int(ts[14:16])
                init_time = QTime(hh, mm)
            except Exception:
                pass

        self.date_in = DateMenuSelector(init_date, font_size=16, pad_v=7)
        self.time_in = QTimeEdit(init_time)
        self.time_in.setDisplayFormat("HH:mm")

        top_row.addWidget(QLabel("Meal:"))
        top_row.addWidget(self.title_in, 2)
        top_row.addWidget(QLabel("Date:"))
        top_row.addWidget(self.date_in)
        top_row.addWidget(QLabel("Time:"))
        top_row.addWidget(self.time_in)
        lay.addLayout(top_row)

        search_row = QHBoxLayout()
        self.search_in = QLineEdit()
        self.search_in.setPlaceholderText("Search offline food catalog or online OpenFoodFacts...")
        self.search_in.textChanged.connect(self._filter_foods)
        btn_web = QPushButton("Search Online & Save")
        btn_web.setObjectName("webBtn")
        btn_web.clicked.connect(self._search_online)
        search_row.addWidget(self.search_in, 1)
        search_row.addWidget(btn_web)
        lay.addLayout(search_row)

        add_row = QHBoxLayout()
        self.food_combo = QComboBox()
        self.food_combo.addItems(search_local_foods(""))
        self.grams_in = QDoubleSpinBox()
        self.grams_in.setRange(1.0, 5000.0)
        self.grams_in.setValue(100.0)
        self.grams_in.setSuffix(" g")
        btn_add_item = QPushButton("+ Add Ingredient to Meal")
        btn_add_item.clicked.connect(self._add_ingredient)
        add_row.addWidget(self.food_combo, 3)
        add_row.addWidget(self.grams_in, 1)
        add_row.addWidget(btn_add_item)
        lay.addLayout(add_row)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["Ingredient", "Portion (g)", "Calories", "Macros (P / C / F)", "Remove"])
        th = self.tbl.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.Stretch)
        th.setSectionResizeMode(1, QHeaderView.Fixed); self.tbl.setColumnWidth(1, 115)
        th.setSectionResizeMode(2, QHeaderView.Fixed); self.tbl.setColumnWidth(2, 105)
        th.setSectionResizeMode(3, QHeaderView.Fixed); self.tbl.setColumnWidth(3, 165)
        th.setSectionResizeMode(4, QHeaderView.Fixed); self.tbl.setColumnWidth(4, 85)
        self.tbl.verticalHeader().setVisible(False)
        lay.addWidget(self.tbl, 1)

        self.total_lbl = QLabel("Total Meal Energy: 0 kcal  |  Protein: 0.0g  •  Carbs: 0.0g  •  Fat: 0.0g")
        self.total_lbl.setStyleSheet("font-size: 17px; font-weight: bold; color: #00e5ff; padding: 6px; background-color: #1c2433; border-radius: 6px;")
        lay.addWidget(self.total_lbl)

        btns = QHBoxLayout()
        if existing_meal and existing_meal.get("id"):
            b_del = QPushButton("🗑 Delete Meal")
            b_del.setObjectName("delMealBtn")
            b_del.setToolTip("Permanently delete this entire logged meal")
            b_del.clicked.connect(self._delete_entire_meal)
            btns.addWidget(b_del)
        b_cancel = QPushButton("Cancel"); b_cancel.setObjectName("cancelBtn"); b_cancel.clicked.connect(self.reject)
        b_save = QPushButton("Save Complete Meal" if not existing_meal else "Update Meal")
        b_save.clicked.connect(self._save_meal)
        btns.addWidget(b_cancel); btns.addWidget(b_save)
        lay.addLayout(btns)

        if existing_meal:
            comp_raw = existing_meal.get("composition_json") or ""
            loaded = False
            if comp_raw:
                try:
                    parsed = json.loads(comp_raw)
                    if isinstance(parsed, list) and parsed:
                        self.items = parsed
                        loaded = True
                except Exception:
                    pass
            if not loaded:
                self.items = [{
                    "food_name": existing_meal.get("food_name", "Meal Item"),
                    "grams": float(existing_meal.get("grams") or 100.0),
                    "kcal": float(existing_meal.get("kcal") or 0.0),
                    "protein": float(existing_meal.get("protein") or 0.0),
                    "carbs": float(existing_meal.get("carbs") or 0.0),
                    "fat": float(existing_meal.get("fat") or 0.0),
                }]
        self._refresh_table()
    def _filter_foods(self, txt: str):
        matches = search_local_foods(txt)
        self.food_combo.clear()
        self.food_combo.addItems(matches)

    def _search_online(self):
        q = self.search_in.text().strip()
        if not q:
            return
        self.total_lbl.setText(f"Searching OpenFoodFacts for '{q}'...")
        search_open_food_facts_async(q, lambda res, err: self.bridge.done_sig.emit(res or {}, err or ""))

    def _on_online_done(self, found: dict, err: str):
        self._filter_foods(self.search_in.text())
        self._refresh_table()

    def _add_ingredient(self):
        fname = self.food_combo.currentText().strip()
        grams = self.grams_in.value()
        if not fname:
            return
        info = get_food_nutrients(fname)
        if not info:
            return
        factor = grams / 100.0
        self.items.append({
            "food_name": fname,
            "grams": round(grams, 1),
            "kcal": round(info["kcal"] * factor, 1),
            "protein": round(info["protein"] * factor, 1),
            "carbs": round(info["carbs"] * factor, 1),
            "fat": round(info["fat"] * factor, 1),
        })
        self._refresh_table()

    def _on_grams_changed(self, row_idx: int, new_grams: float):
        if row_idx < 0 or row_idx >= len(self.items):
            return
        it = self.items[row_idx]
        old_g = float(it.get("grams") or 100.0)
        if old_g > 0:
            ratio = new_grams / old_g
            it["grams"] = round(new_grams, 1)
            it["kcal"] = round(it["kcal"] * ratio, 1)
            it["protein"] = round(it["protein"] * ratio, 1)
            it["carbs"] = round(it["carbs"] * ratio, 1)
            it["fat"] = round(it["fat"] * ratio, 1)
        self._update_totals_banner()
        if self.tbl.item(row_idx, 2):
            self.tbl.item(row_idx, 2).setText(f"{it['kcal']:.0f} kcal")
        if self.tbl.item(row_idx, 3):
            self.tbl.item(row_idx, 3).setText(f"{it['protein']:.1f}g / {it['carbs']:.1f}g / {it['fat']:.1f}g")

    def _remove_ingredient(self, row_idx: int):
        if 0 <= row_idx < len(self.items):
            self.items.pop(row_idx)
            self._refresh_table()

    def _update_totals_banner(self):
        tot_kcal = sum(x["kcal"] for x in self.items)
        tot_p = sum(x["protein"] for x in self.items)
        tot_c = sum(x["carbs"] for x in self.items)
        tot_f = sum(x["fat"] for x in self.items)
        tot_g = sum(x["grams"] for x in self.items)
        self.total_lbl.setText(
            f"Total Meal ({len(self.items)} item{'s' if len(self.items) != 1 else ''}, {tot_g:.0f}g): "
            f"{tot_kcal:.0f} kcal  |  Protein: {tot_p:.1f}g  •  Carbs: {tot_c:.1f}g  •  Fat: {tot_f:.1f}g"
        )

    def _refresh_table(self):
        self.tbl.setRowCount(len(self.items))
        for idx, it in enumerate(self.items):
            name_item = QTableWidgetItem(it["food_name"])
            self.tbl.setItem(idx, 0, name_item)

            g_spin = QDoubleSpinBox()
            g_spin.setRange(1.0, 5000.0)
            g_spin.setValue(float(it["grams"]))
            g_spin.setSuffix(" g")
            g_spin.setStyleSheet("padding: 3px 6px; font-size: 14px;")
            g_spin.valueChanged.connect(lambda val, r=idx: self._on_grams_changed(r, val))
            self.tbl.setCellWidget(idx, 1, g_spin)

            k_item = QTableWidgetItem(f"{it['kcal']:.0f} kcal")
            k_item.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(idx, 2, k_item)

            m_item = QTableWidgetItem(f"{it['protein']:.1f}g / {it['carbs']:.1f}g / {it['fat']:.1f}g")
            m_item.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(idx, 3, m_item)

            btn_rm = QPushButton("✕")
            btn_rm.setObjectName("rmBtn")
            btn_rm.clicked.connect(lambda _, r=idx: self._remove_ingredient(r))
            self.tbl.setCellWidget(idx, 4, btn_rm)

        self._update_totals_banner()

    def _delete_entire_meal(self):
        if self.existing_meal and self.existing_meal.get("id"):
            with get_conn() as c:
                c.execute("DELETE FROM meals_log WHERE id=?", (self.existing_meal["id"],))
        self.accept()

    def _save_meal(self):
        if not self.items:
            return
        d_str = self.date_in.date().toString("yyyy-MM-dd")
        tm_str = self.time_in.time().toString("HH:mm:00")
        ts = f"{d_str} {tm_str}"
        title = self.title_in.text().strip() or "Meal"

        tot_grams = round(sum(x["grams"] for x in self.items), 1)
        tot_kcal = round(sum(x["kcal"] for x in self.items), 1)
        tot_p = round(sum(x["protein"] for x in self.items), 1)
        tot_c = round(sum(x["carbs"] for x in self.items), 1)
        tot_f = round(sum(x["fat"] for x in self.items), 1)

        comp_summary = " + ".join(f"{x['food_name'].split('(')[0].strip()} ({x['grams']:.0f}g)" for x in self.items)
        display_name = f"{title}: {comp_summary}"
        comp_json = json.dumps(self.items)

        with get_conn() as c:
            if self.existing_meal and self.existing_meal.get("id"):
                c.execute(
                    """UPDATE meals_log
                       SET timestamp=?, food_name=?, grams=?, kcal=?, protein=?, carbs=?, fat=?, meal_title=?, composition_json=?
                       WHERE id=?""",
                    (ts, display_name, tot_grams, tot_kcal, tot_p, tot_c, tot_f, title, comp_json, self.existing_meal["id"])
                )
            else:
                c.execute(
                    """INSERT INTO meals_log (timestamp, food_name, grams, kcal, protein, carbs, fat, meal_title, composition_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (ts, display_name, tot_grams, tot_kcal, tot_p, tot_c, tot_f, title, comp_json)
                )
        self.accept()
