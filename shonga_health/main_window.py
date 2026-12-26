import pathlib, datetime, subprocess, threading
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QLineEdit, QComboBox, QDoubleSpinBox,
    QDateEdit, QTimeEdit, QScrollArea, QFrame, QTextEdit, QFileDialog,
    QStackedWidget, QGraphicsOpacityEffect
)
from PySide6.QtCore import Qt, QDate, QTime, Signal, QObject, QEvent, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QPixmap, QColor, QLinearGradient, QImage
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from shonga_health.database import get_conn, APP_VERSION
from shonga_health.goals_widget import GoalsDashboardBar
from shonga_health.settings_dialog import SettingsDialog, apply_saved_font_to_app
from shonga_health.meal_dialog import MealComposerDialog, ensure_meal_group_columns
from shonga_health.bp_photo_dialog import PhotoBloodPressureDialog
from shonga_health.about_dialog import AboutDialog
from shonga_health.log_dialogs import (
    StepsDialog, ExerciseDialog, SleepDialog,
    BloodPressureDialog, VitalsDialog, WeightDialog
)
from shonga_health.nutrition_ai import (
    LOCAL_FOODS, search_local_foods,
    search_open_food_facts_async, get_day_energy_summary, get_food_nutrients
)
from shonga_health.ai_narrator import compute_period_analytics, generate_ai_narratives, DISCLAIMER
from shonga_health.report_exporter import export_word_report, RANGE_DAYS
from shonga_health.ai_importer import import_health_file_async
from shonga_health.detail_pages import PAGE_DEFS, MetricDetailPage
from shonga_health.pa90_ble import sync_pa90_async
from shonga_health.sensors_sync import sync_strava_async
from shonga_health.goals_widget import GoalsDashboardBar, GoalsManagementPage

class _UiBridge(QObject):
    status_sig = Signal(str)
    ai_sig = Signal(str)
    food_sig = Signal(dict, str)

class _WheelForwarder(QObject):
    def __init__(self, target_scroll, parent=None):
        super().__init__(parent)
        self.target_scroll = target_scroll

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            sb = self.target_scroll.verticalScrollBar()
            if sb:
                sb.setValue(sb.value() - event.angleDelta().y())
            return True
        return super().eventFilter(obj, event)

class _CardClickFilter(QObject):
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self.callback = callback

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self.callback()
            return True
        return super().eventFilter(obj, event)

class TrendChartCanvas(FigureCanvasQTAgg):
    def __init__(self, color_a="#ff5252", color_b="#448aff", mode="line"):
        self.fig = Figure(figsize=(4.4, 2.0), dpi=100)
        self.fig.patch.set_alpha(0.0)
        super().__init__(self.fig)
        self.setStyleSheet("background: transparent;")
        self.ax = self.fig.add_subplot(111)
        self.color_a = color_a
        self.color_b = color_b
        self.mode = mode
        self.setMinimumHeight(175)

    def plot_series(self, labels, series_a, series_b=None, label_a="Systolic", label_b="Diastolic"):
        self.ax.clear()
        self.ax.set_facecolor((0.08, 0.10, 0.14, 0.50))
        self.ax.tick_params(colors="#cbd5e1", labelsize=10)
        for sp in self.ax.spines.values():
            sp.set_color((0.35, 0.42, 0.52, 0.45))
        self.ax.grid(True, color=(0.35, 0.42, 0.52, 0.25), linestyle="--", linewidth=0.7)
        if series_a:
            x = list(range(len(series_a)))
            if self.mode == "bar":
                w = 0.36
                self.ax.bar([i - w/2 for i in x], series_a, width=w, color=self.color_a, alpha=0.85, label=label_a)
                if series_b and len(series_b) == len(series_a):
                    self.ax.bar([i + w/2 for i in x], series_b, width=w, color=self.color_b, alpha=0.85, label=label_b)
                    self.ax.legend(facecolor=(0.08, 0.10, 0.14, 0.7), edgecolor="none", labelcolor="#f0f4f8", fontsize=9)
            else:
                self.ax.plot(x, series_a, marker="o", color=self.color_a, linewidth=2.2, label=label_a)
                if series_b is None:
                    self.ax.fill_between(x, series_a, min(series_a) * 0.95, color=self.color_a, alpha=0.18)
                elif len(series_b) == len(series_a):
                    self.ax.plot(x, series_b, marker="s", color=self.color_b, linewidth=2.2, label=label_b)
                    self.ax.legend(facecolor=(0.08, 0.10, 0.14, 0.7), edgecolor="none", labelcolor="#f0f4f8", fontsize=9)
            if labels and len(labels) == len(series_a):
                step = max(1, len(labels) // 8)
                self.ax.set_xticks(x[::step])
                self.ax.set_xticklabels(labels[::step], rotation=20, ha="right")
        self.fig.tight_layout()
        self.draw()
class _CollageBackdrop(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        cpath = pathlib.Path(__file__).resolve().parent / "assets" / "dashboard_collage.png"
        self._pix = QPixmap(str(cpath)) if cpath.exists() else QPixmap()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self._pix.isNull():
            scaled = self._pix.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            ox = (scaled.width() - self.width()) // 2
            oy = (scaled.height() - self.height()) // 2
            p.drawPixmap(0, 0, scaled, ox, oy, self.width(), self.height())
            p.fillRect(self.rect(), QColor(10, 14, 22, 130))
        else:
            p.fillRect(self.rect(), QColor("#10141d"))

class _FadedCard(QFrame):
    def __init__(self, is_ai: bool = False, parent=None):
        super().__init__(parent)
        self.is_ai = is_ai
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        r, g, b, max_a = (32, 42, 58, 196) if self.is_ai else (36, 40, 48, 192)
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        ip = QPainter(img)

        hg = QLinearGradient(0, 0, w, 0)
        hg.setColorAt(0.0, QColor(r, g, b, 0))
        hg.setColorAt(0.035, QColor(r, g, b, max_a))
        hg.setColorAt(0.965, QColor(r, g, b, max_a))
        hg.setColorAt(1.0, QColor(r, g, b, 0))
        ip.fillRect(0, 0, w, h, hg)

        ip.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        vg = QLinearGradient(0, 0, 0, h)
        vg.setColorAt(0.0, QColor(0, 0, 0, 0))
        vg.setColorAt(0.06, QColor(0, 0, 0, 255))
        vg.setColorAt(0.94, QColor(0, 0, 0, 255))
        vg.setColorAt(1.0, QColor(0, 0, 0, 0))
        ip.fillRect(0, 0, w, h, vg)
        ip.end()

        p = QPainter(self)
        p.drawImage(0, 0, img)

class MainDashboardWindow(QMainWindow):
    def __init__(self, user: dict):
        super().__init__()
        self.user = user
        self.logged_out = False
        self.online_foods = {}
        self._click_filters = []
        self.bridge = _UiBridge()
        self.bridge.ai_sig.connect(lambda t: self.ai_box.setPlainText(t))
        self.bridge.food_sig.connect(self._on_online_foods)

        disp_name = user.get("full_name") or user["username"].title()
        self.setWindowTitle(f"Shonga Health v{APP_VERSION} — {disp_name}")
        self.resize(1520, 1020)
        self.setStyleSheet("""
            QMainWindow { background-color: #0e121a; color: #ffffff; }
            QLabel { color: #ffffff; background: transparent; }
            QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit, QTimeEdit {
                background-color: rgba(24, 28, 36, 215); color: #ffffff;
                border: 1px solid rgba(255, 255, 255, 55);
                border-radius: 7px; padding: 7px 10px; font-size: 16px;
            }
            QPushButton {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0.0 rgba(70, 78, 92, 0),
                    stop:0.14 rgba(70, 78, 92, 235),
                    stop:0.86 rgba(70, 78, 92, 235),
                    stop:1.0 rgba(70, 78, 92, 0)
                );
                color: #ffffff; font-weight: bold; border: none;
                border-radius: 6px; padding: 9px 18px; font-size: 16px;
            }
            QPushButton:hover {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0.0 rgba(0, 172, 193, 0),
                    stop:0.12 rgba(0, 172, 193, 240),
                    stop:0.88 rgba(0, 172, 193, 240),
                    stop:1.0 rgba(0, 172, 193, 0)
                );
            }
            QPushButton#exBtn { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(230,115,0,0), stop:0.14 rgba(230,115,0,235), stop:0.86 rgba(230,115,0,235), stop:1 rgba(230,115,0,0)); }
            QPushButton#bpBtn { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(211,47,47,0), stop:0.14 rgba(211,47,47,235), stop:0.86 rgba(211,47,47,235), stop:1 rgba(211,47,47,0)); }
            QPushButton#docBtn { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(46,125,50,0), stop:0.12 rgba(46,125,50,240), stop:0.88 rgba(46,125,50,240), stop:1 rgba(46,125,50,0)); }
            QPushButton#impBtn { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(123,31,162,0), stop:0.12 rgba(123,31,162,240), stop:0.88 rgba(123,31,162,240), stop:1 rgba(123,31,162,0)); }
            QPushButton#aiBtn { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(30,136,229,0), stop:0.12 rgba(30,136,229,240), stop:0.88 rgba(30,136,229,240), stop:1 rgba(30,136,229,0)); font-size: 17px; padding: 10px 20px; }
        """)

        backdrop = _CollageBackdrop(self)
        self.setCentralWidget(backdrop)
        outer_lay = QVBoxLayout(backdrop)
        outer_lay.setContentsMargins(14, 12, 14, 10)
        outer_lay.setSpacing(8)

        top_bar = QHBoxLayout()
        hdr = QLabel(f"Shonga Health v{APP_VERSION}  •  {disp_name}")
        hdr.setStyleSheet("font-size: 24px; font-weight: bold; color: #00e5ff;")
        top_bar.addWidget(hdr)
        top_bar.addStretch()

        self.range_box = QComboBox()
        self.range_box.addItems(list(RANGE_DAYS.keys()))
        self.range_box.setCurrentText("1 Month")
        top_bar.addWidget(self.range_box)

        btn_doc = QPushButton("EXPORT WORD REPORT")
        btn_doc.setObjectName("docBtn")
        btn_doc.clicked.connect(self.do_export_docx)
        top_bar.addWidget(btn_doc)

        btn_imp = QPushButton("IMPORT (CSV / DOCX)")
        btn_imp.setObjectName("impBtn")
        btn_imp.clicked.connect(self.do_import_file)
        top_bar.addWidget(btn_imp)

        self.btn_sync_watch = QPushButton("⌚ SYNC WATCH")
        self.btn_sync_watch.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0,151,167,0), stop:0.12 rgba(0,151,167,240), stop:0.88 rgba(0,151,167,240), stop:1 rgba(0,151,167,0));")
        self.btn_sync_watch.clicked.connect(self.do_sync_watch)
        top_bar.addWidget(self.btn_sync_watch)

        self.btn_sync_strava = QPushButton("🟠 SYNC STRAVA")
        self.btn_sync_strava.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(252,76,2,0), stop:0.12 rgba(252,76,2,240), stop:0.88 rgba(252,76,2,240), stop:1 rgba(252,76,2,0));")
        self.btn_sync_strava.clicked.connect(self.do_sync_strava)
        top_bar.addWidget(self.btn_sync_strava)

        btn_settings = QPushButton("⚙ Settings")
        btn_settings.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(2,132,199,0), stop:0.14 rgba(2,132,199,235), stop:0.86 rgba(2,132,199,235), stop:1 rgba(2,132,199,0));")
        btn_settings.clicked.connect(self.show_settings)
        top_bar.addWidget(btn_settings)

        btn_about = QPushButton("About")
        btn_about.clicked.connect(self.show_about)
        top_bar.addWidget(btn_about)

        btn_logout = QPushButton("Logout")
        btn_logout.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(183,28,28,0), stop:0.14 rgba(183,28,28,235), stop:0.86 rgba(183,28,28,235), stop:1 rgba(183,28,28,0));")
        btn_logout.clicked.connect(self.do_logout)
        top_bar.addWidget(btn_logout)

        self.page_combo = QComboBox()
        self.page_combo.setMinimumWidth(195)
        self.page_combo.setStyleSheet("background-color: #d50000; color: #ffffff; font-weight: bold; font-size: 16px; padding: 8px 12px; border-radius: 7px;")
        self.page_combo.addItem("Dashboard")
        self.page_combo.addItem("Goals")
        for p_key, _, _, _, _ in PAGE_DEFS:
            self.page_combo.addItem(p_key)
        self.page_combo.setCurrentText("Dashboard")
        self.page_combo.currentTextChanged.connect(self.switch_page_by_name)
        top_bar.addWidget(self.page_combo)
        outer_lay.addLayout(top_bar)
        self.status_lbl = QLabel("Ready — Click any widget card or use the top-right menu to open dedicated metric pages.")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet("color: #00e5ff; font-size: 15px;")
        self.bridge.status_sig.connect(self._on_import_done)
        outer_lay.addWidget(self.status_lbl)

        self.page_stack = QStackedWidget(backdrop)
        self.page_stack.setStyleSheet("background: transparent;")
        outer_lay.addWidget(self.page_stack, 1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("background: transparent;")
        self.page_stack.addWidget(self.scroll)

        root = QWidget()
        root.setStyleSheet("background: transparent;")
        self.scroll.setWidget(root)
        self.main_lay = QVBoxLayout(root)
        self.main_lay.setSpacing(12)
        self.main_lay.setContentsMargins(4, 4, 4, 18)

        self.goals_bar = GoalsDashboardBar(self)
        self.goals_bar.manageRequested.connect(lambda: self.page_combo.setCurrentText("Goals"))
        self.main_lay.addWidget(self.goals_bar)

        splash_card = _FadedCard(is_ai=True)
        sp_lay = QHBoxLayout(splash_card)
        sp_lay.setContentsMargins(18, 12, 18, 12)
        sp_txt_col = QVBoxLayout()
        sp_title = QLabel(f"Welcome back, {disp_name}!")
        sp_title.setStyleSheet("font-size: 26px; font-weight: bold; color: #00e5ff;")
        sp_sub = QLabel(f"Today is {QDate.currentDate().toString('dddd, dd MMMM yyyy')}  •  Click any widget card to view its full history & graph.")
        sp_sub.setStyleSheet("font-size: 17px; color: #e2e8f0;")
        sp_sub.setWordWrap(True)
        sp_txt_col.addWidget(sp_title); sp_txt_col.addWidget(sp_sub)
        sp_lay.addLayout(sp_txt_col); sp_lay.addStretch()
        sp_badge = QLabel("Shonga Health Suite")
        sp_badge.setStyleSheet("background-color: rgba(15, 23, 38, 165); color: #64b5f6; font-weight: bold; font-size: 16px; padding: 10px 16px; border-radius: 10px;")
        sp_lay.addWidget(sp_badge)
        self.main_lay.addWidget(splash_card)

        day_card = _FadedCard()
        day_lay = QVBoxLayout(day_card)
        d_top = QHBoxLayout()
        d_lbl = QLabel("Daily Metrics Summary (Select Date)")
        d_lbl.setStyleSheet("font-size: 20px; font-weight: bold; color: #00e5ff;")
        d_top.addWidget(d_lbl); d_top.addStretch()

        b_prev = QPushButton("< Prev"); b_prev.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(-1)))
        self.date_edit = QDateEdit(QDate.currentDate()); self.date_edit.setCalendarPopup(True); self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.dateChanged.connect(self.refresh_all)
        b_next = QPushButton("Next >"); b_next.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(1)))
        b_today = QPushButton("Today"); b_today.clicked.connect(lambda: self.date_edit.setDate(QDate.currentDate()))
        for w in (b_prev, self.date_edit, b_next, b_today): d_top.addWidget(w)
        day_lay.addLayout(d_top)

        self.daily_summary_lbl = QLabel("")
        self.daily_summary_lbl.setWordWrap(True)
        self.daily_summary_lbl.setStyleSheet("font-size: 17px; font-weight: bold; color: #f8fafc;")
        day_lay.addWidget(self.daily_summary_lbl)
        self.main_lay.addWidget(day_card)

        grid = QGridLayout(); grid.setSpacing(12)
        self.card_steps = self._stat_card(grid, 0, 0, "DAILY STEPS", "#00e5ff", "+ Log Steps", lambda: self._open_dlg(StepsDialog), "Steps")
        self.card_sleep = self._stat_card(grid, 0, 1, "SLEEP RECOVERY", "#b388ff", "+ Log Sleep", lambda: self._open_dlg(SleepDialog), "Sleep")
        self.card_ex = self._stat_card(grid, 0, 2, "EXERCISE BURN", "#ff9100", "+ Log Workout", lambda: self._open_dlg(ExerciseDialog), "Workouts")
        self.card_bp = self._stat_card(grid, 0, 3, "AVG BP (mmHg)", "#ff5252", "+ Log BP", lambda: self._open_dlg(PhotoBloodPressureDialog), "Blood Pressure")
        self.card_spo2 = self._stat_card(grid, 0, 4, "HR & SpO2", "#1de9b6", "+ Log HR/SpO2", lambda: self._open_dlg(VitalsDialog), "Heart Rate & SpO2")
        self.main_lay.addLayout(grid)

        mid_row = QHBoxLayout(); mid_row.setSpacing(12)

        ex_card = _FadedCard()
        ex_lay = QVBoxLayout(ex_card)
        ex_top = QHBoxLayout()
        ex_t = QLabel("Polaroid Boost Workouts (Daily Log)")
        ex_t.setStyleSheet("font-size: 20px; font-weight: bold; color: #ff9100;")
        b_ex = QPushButton("+ LOG EXERCISE"); b_ex.setObjectName("exBtn"); b_ex.clicked.connect(lambda: self._open_dlg(ExerciseDialog))
        ex_top.addWidget(ex_t); ex_top.addStretch(); ex_top.addWidget(b_ex)
        ex_lay.addLayout(ex_top)
        self.ex_box = QTextEdit(); self.ex_box.setReadOnly(True); self.ex_box.setMinimumHeight(175)
        self.ex_box.setStyleSheet("background-color: rgba(22, 25, 32, 192); color: #ffe0b2; font-size: 16px; border-radius: 8px; border: none; padding: 8px;")
        ex_lay.addWidget(self.ex_box)
        self._make_clickable(ex_card, [ex_t, self.ex_box.viewport()], "Workouts")
        mid_row.addWidget(ex_card, 1)

        nut_card = _FadedCard()
        nut_lay = QVBoxLayout(nut_card)
        nut_top = QHBoxLayout()
        nut_t = QLabel("Nutrition & Daily Calorie Intake")
        nut_t.setStyleSheet("font-size: 20px; font-weight: bold; color: #ffd54f;")
        btn_compose = QPushButton("+ Compose Meal")
        btn_compose.setStyleSheet("padding: 6px 12px; font-size: 14px;")
        btn_compose.clicked.connect(lambda: self._open_dlg(MealComposerDialog))
        nut_top.addWidget(nut_t); nut_top.addStretch(); nut_top.addWidget(btn_compose)
        nut_lay.addLayout(nut_top)

        food_search_row = QHBoxLayout()
        self.food_search = QLineEdit()
        self.food_search.setPlaceholderText("Search local foods or online OpenFoodFacts...")
        self.food_search.textChanged.connect(self._filter_foods)
        btn_web_food = QPushButton("Search Online")
        btn_web_food.clicked.connect(self._search_online_foods)
        food_search_row.addWidget(self.food_search, 1)
        food_search_row.addWidget(btn_web_food)
        nut_lay.addLayout(food_search_row)

        food_add_row = QHBoxLayout()
        self.food_combo = QComboBox()
        self.food_combo.addItems(search_local_foods(""))
        self.food_grams = QDoubleSpinBox()
        self.food_grams.setRange(1.0, 5000.0)
        self.food_grams.setValue(100.0)
        self.food_grams.setSuffix(" g")
        btn_add_food = QPushButton("+ Add Meal")
        btn_add_food.clicked.connect(self._add_meal)
        food_add_row.addWidget(self.food_combo, 2)
        food_add_row.addWidget(self.food_grams, 1)
        food_add_row.addWidget(btn_add_food)
        nut_lay.addLayout(food_add_row)

        self.nut_box = QTextEdit()
        self.nut_box.setReadOnly(True)
        self.nut_box.setMinimumHeight(115)
        self.nut_box.setStyleSheet("background-color: rgba(22, 25, 32, 192); color: #fff8e1; font-size: 16px; border-radius: 8px; border: none; padding: 8px;")
        nut_lay.addWidget(self.nut_box)
        self._make_clickable(nut_card, [nut_t, self.nut_box.viewport()], "Nutrition")
        mid_row.addWidget(nut_card, 1)
        self.main_lay.addLayout(mid_row)

        chart_row = QHBoxLayout(); chart_row.setSpacing(12)

        bp_chart_card = _FadedCard()
        bp_c_lay = QVBoxLayout(bp_chart_card)
        bp_c_hdr = QHBoxLayout()
        bp_c_lbl = QLabel("Blood Pressure Trend")
        bp_c_lbl.setStyleSheet("font-size: 18px; font-weight: bold; color: #ff5252;")
        self.bp_chart_range = QComboBox()
        self.bp_chart_range.addItems(["Day", "Week", "Month", "6 Months", "Year"])
        self.bp_chart_range.setCurrentText("Day")
        self.bp_chart_range.setStyleSheet("padding: 4px 10px; font-size: 14px;")
        self.bp_chart_range.currentTextChanged.connect(self.refresh_all)
        bp_c_hdr.addWidget(bp_c_lbl); bp_c_hdr.addStretch(); bp_c_hdr.addWidget(self.bp_chart_range)
        bp_c_lay.addLayout(bp_c_hdr)
        self.bp_chart = TrendChartCanvas("#ff5252", "#448aff", mode="line")
        bp_c_lay.addWidget(self.bp_chart)
        chart_row.addWidget(bp_chart_card, 1)

        step_chart_card = _FadedCard()
        st_c_lay = QVBoxLayout(step_chart_card)
        st_c_hdr = QHBoxLayout()
        st_c_lbl = QLabel("Daily Steps Trajectory")
        st_c_lbl.setStyleSheet("font-size: 18px; font-weight: bold; color: #00e5ff;")
        self.st_chart_range = QComboBox()
        self.st_chart_range.addItems(["Day", "Week", "Month", "6 Months", "Year"])
        self.st_chart_range.setCurrentText("Day")
        self.st_chart_range.setStyleSheet("padding: 4px 10px; font-size: 14px;")
        self.st_chart_range.currentTextChanged.connect(self.refresh_all)
        st_c_hdr.addWidget(st_c_lbl); st_c_hdr.addStretch(); st_c_hdr.addWidget(self.st_chart_range)
        st_c_lay.addLayout(st_c_hdr)
        self.steps_chart = TrendChartCanvas("#00e5ff", "#69f0ae", mode="bar")
        st_c_lay.addWidget(self.steps_chart)
        chart_row.addWidget(step_chart_card, 1)
        self.main_lay.addLayout(chart_row)
        ai_card = _FadedCard(is_ai=True)
        ai_lay = QVBoxLayout(ai_card)
        ai_top = QHBoxLayout()
        ai_t = QLabel("AI Health Insights & Clinical Summary")
        ai_t.setStyleSheet("font-size: 20px; font-weight: bold; color: #64b5f6;")
        btn_ai = QPushButton("GENERATE AI INSIGHTS")
        btn_ai.setObjectName("aiBtn")
        btn_ai.clicked.connect(self.run_ai_narrator)
        btn_wt = QPushButton("+ Log Weight")
        btn_wt.clicked.connect(lambda: self._open_dlg(WeightDialog))
        ai_top.addWidget(ai_t); ai_top.addStretch(); ai_top.addWidget(btn_wt); ai_top.addWidget(btn_ai)
        ai_lay.addLayout(ai_top)

        self.ai_box = QTextEdit()
        self.ai_box.setReadOnly(True)
        self.ai_box.setMinimumHeight(140)
        self.ai_box.setPlainText("Click 'GENERATE AI INSIGHTS' to analyze your metrics for the selected time range.")
        self.ai_box.setStyleSheet("background-color: rgba(18, 24, 34, 200); color: #e2e8f0; font-size: 16px; border-radius: 8px; border: none; padding: 10px;")
        ai_lay.addWidget(self.ai_box)
        self.main_lay.addWidget(ai_card)

        self.goals_page = GoalsManagementPage(on_back=lambda: self.page_combo.setCurrentText("Dashboard"), on_goals_changed=self.refresh_all, parent=self)
        self.page_stack.addWidget(self.goals_page)

        self.detail_pages = {}
        for p_key, p_title, p_accent, p_btn, p_dlg in PAGE_DEFS:
            page = MetricDetailPage(
                p_key, p_title, p_accent, p_btn, p_dlg,
                on_back=lambda: self.page_combo.setCurrentText("Dashboard"),
                on_data_changed=self.refresh_all,
                parent=self
            )
            self.detail_pages[p_key] = page
            self.page_stack.addWidget(page)

        self.refresh_all()

    def _stat_card(self, grid, row, col, title, color, btn_text, btn_cb, page_key):
        card = _FadedCard()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {color};")
        v_lbl = QLabel("--")
        v_lbl.setStyleSheet("font-size: 24px; font-weight: bold; color: #ffffff;")
        s_lbl = QLabel("")
        s_lbl.setStyleSheet("font-size: 14px; color: #cbd5e1;")
        btn = QPushButton(btn_text)
        btn.clicked.connect(btn_cb)
        lay.addWidget(t_lbl); lay.addWidget(v_lbl); lay.addWidget(s_lbl); lay.addWidget(btn)
        grid.addWidget(card, row, col)
        self._make_clickable(card, [t_lbl, v_lbl, s_lbl], page_key)
        return {"val": v_lbl, "sub": s_lbl}

    def _make_clickable(self, card, widgets, page_key):
        card.setCursor(Qt.PointingHandCursor)
        flt = _CardClickFilter(lambda: self.page_combo.setCurrentText(page_key), self)
        self._click_filters.append(flt)
        card.installEventFilter(flt)
        for w in widgets:
            w.setCursor(Qt.PointingHandCursor)
            w.installEventFilter(flt)

    def switch_page_by_name(self, name: str):
        if name == "Dashboard":
            self.page_stack.setCurrentWidget(self.scroll)
            self.refresh_all()
        elif name == "Goals":
            self.goals_page.reload()
            self.page_stack.setCurrentWidget(self.goals_page)
        elif name in self.detail_pages:
            page = self.detail_pages[name]
            if hasattr(page, "page_date"): page.page_date.setDate(self.date_edit.date())
            if hasattr(page, "reload"):
                page.reload()
            self.page_stack.setCurrentWidget(page)

    def _open_dlg(self, dlg_cls):
        dlg = dlg_cls(self.date_edit.date(), self)
        if dlg.exec():
            self.refresh_all()

    def show_settings(self):
        dlg = SettingsDialog(self)
        dlg.dataSynced.connect(self.refresh_all)
        dlg.exec()
        self.refresh_all()

    def show_about(self):
        AboutDialog(self).exec()

    def do_logout(self):
        self.logged_out = True
        self.close()

    def _filter_foods(self, text: str):
        matches = search_local_foods(text)
        for k in self.online_foods:
            if not text or text.lower() in k.lower():
                if k not in matches:
                    matches.append(k)
        self.food_combo.clear()
        self.food_combo.addItems(matches)

    def _search_online_foods(self):
        q = self.food_search.text().strip()
        if not q:
            self.status_lbl.setText("Enter a food name first to search OpenFoodFacts.")
            return
        self.status_lbl.setText(f"Searching online nutrition database for '{q}'...")
        search_open_food_facts_async(q, lambda res, err: self.bridge.food_sig.emit(res or {}, err or ""))

    def _on_online_foods(self, results: dict, err: str):
        if err:
            self.status_lbl.setText(f"Online food lookup note: {err}")
            return
        self.online_foods.update(results)
        self._filter_foods(self.food_search.text())
        self.status_lbl.setText(f"Saved {len(results)} online food items to offline database.")

    def _add_meal(self):
        name = self.food_combo.currentText().strip()
        grams = self.food_grams.value()
        if not name:
            return
        info = get_food_nutrients(name)
        if not info:
            return
        factor = grams / 100.0
        kcal = round(info.get("kcal", 0.0) * factor, 1)
        prot = round(info.get("protein", 0.0) * factor, 1)
        carb = round(info.get("carbs", 0.0) * factor, 1)
        fat = round(info.get("fat", 0.0) * factor, 1)
        d_str = self.date_edit.date().toString("yyyy-MM-dd")
        ts = f"{d_str} {QTime.currentTime().toString('HH:mm:ss')}"
        ensure_meal_group_columns()
        import json as _json
        with get_conn() as c:
            existing = c.execute(
                "SELECT * FROM meals_log WHERE substr(timestamp, 1, 16) = ? ORDER BY id DESC LIMIT 1",
                (ts[:16],)
            ).fetchone()
            new_item = {"food_name": name, "grams": grams, "kcal": kcal, "protein": prot, "carbs": carb, "fat": fat}
            if existing:
                try:
                    comp = _json.loads(existing["composition_json"] or "[]")
                except Exception:
                    comp = []
                if not comp:
                    comp = [{
                        "food_name": existing["food_name"],
                        "grams": float(existing["grams"] or 100),
                        "kcal": float(existing["kcal"] or 0),
                        "protein": float(existing["protein"] or 0),
                        "carbs": float(existing["carbs"] or 0),
                        "fat": float(existing["fat"] or 0),
                    }]
                comp.append(new_item)
                m_title = existing["meal_title"] or "Meal"
                tot_g = round(sum(x["grams"] for x in comp), 1)
                tot_k = round(sum(x["kcal"] for x in comp), 1)
                tot_p = round(sum(x["protein"] for x in comp), 1)
                tot_c = round(sum(x["carbs"] for x in comp), 1)
                tot_f = round(sum(x["fat"] for x in comp), 1)
                summary = " + ".join(f"{x['food_name'].split('(')[0].strip()} ({x['grams']:.0f}g)" for x in comp)
                disp = f"{m_title}: {summary}"
                c.execute(
                    "UPDATE meals_log SET food_name=?, grams=?, kcal=?, protein=?, carbs=?, fat=?, meal_title=?, composition_json=? WHERE id=?",
                    (disp, tot_g, tot_k, tot_p, tot_c, tot_f, m_title, _json.dumps(comp), existing["id"])
                )
            else:
                summary = f"{name.split('(')[0].strip()} ({grams:.0f}g)"
                disp = f"Meal: {summary}"
                c.execute(
                    "INSERT INTO meals_log (timestamp, food_name, grams, kcal, protein, carbs, fat, meal_title, composition_json) VALUES (?, ?, ?, ?, ?, ?, ?, 'Meal', ?)",
                    (ts, disp, grams, kcal, prot, carb, fat, _json.dumps([new_item]))
                )
        self.status_lbl.setText(f"Logged {grams:.0f}g {name} ({kcal:.0f} kcal).")
        self.refresh_all()

    def do_export_docx(self):
        rng = self.range_box.currentText()
        self.status_lbl.setText(f"Generating Word report for {rng}...")
        try:
            out_path = export_word_report(self.user, rng)
            self.status_lbl.setText(f"Word report exported: {out_path}")
        except Exception as e:
            self.status_lbl.setText(f"Export failed: {e}")

    def do_import_file(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self, "Import Health Data (CSV / DOCX)", str(pathlib.Path.home()),
            "Health Files (*.csv *.docx *.txt);;All Files (*)"
        )
        if not fpath:
            return
        self.status_lbl.setText(f"Importing {pathlib.Path(fpath).name}...")
        import_health_file_async(fpath, lambda msg: self.bridge.status_sig.emit(str(msg)))

    def _on_import_done(self, msg: str):
        self.status_lbl.setText(msg)
        self.refresh_all()

    def do_sync_strava(self):
        self.btn_sync_strava.setEnabled(False)
        self.status_lbl.setText("Uploading workouts to Strava for Discovery Vitality...")
        def _cb(msg: str):
            self.bridge.status_sig.emit(msg)
            self.btn_sync_strava.setEnabled(True)
        sync_strava_async(_cb)

    def do_sync_watch(self):
        self.btn_sync_watch.setEnabled(False)
        self.status_lbl.setText("Syncing PA90 smartwatch over Bluetooth LE...")
        def _cb(msg: str):
            self.bridge.status_sig.emit(msg)
            if not msg.startswith("Scanning"):
                self.btn_sync_watch.setEnabled(True)
        sync_pa90_async(_cb)
    def run_ai_narrator(self):
        days = RANGE_DAYS.get(self.range_box.currentText(), 30)
        self.ai_box.setPlainText("Analyzing health metrics and generating clinical narrative...")
        def _worker():
            try:
                stats = compute_period_analytics(self.user, days=days)
                narr = generate_ai_narratives(stats)
                parts = []
                for k, v in narr.items():
                    if v:
                        parts.append(f"=== {k.upper()} ===\n{v}")
                parts.append(f"\n{DISCLAIMER}")
                self.bridge.ai_sig.emit("\n\n".join(parts))
            except Exception as e:
                self.bridge.ai_sig.emit(f"AI Narrator error: {e}")
        threading.Thread(target=_worker, daemon=True).start()

    def refresh_all(self):
        d_str = self.date_edit.date().toString("yyyy-MM-dd")
        if hasattr(self, "goals_bar"):
            self.goals_bar.refresh_for_date(d_str)
        cal_goal = float(self.user.get("calorie_goal") or 2000.0)
        with get_conn() as c:
            act = c.execute("SELECT steps, kcal_burned, dist_km FROM daily_activity WHERE date_str=?", (d_str,)).fetchone()
            steps = act["steps"] if act else 0
            dist = act["dist_km"] if act else 0.0
            act_kcal = act["kcal_burned"] if act else 0.0

            slp = c.execute("SELECT * FROM sleep_log WHERE date_str=?", (d_str,)).fetchone()
            sleep_hrs = slp["sleep_hrs"] if slp else 0.0
            if slp:
                sk = slp.keys()
                dh = float(slp["deep_hrs"] or 0.0) if "deep_hrs" in sk else 0.0
                lh = float(slp["light_hrs"] or 0.0) if "light_hrs" in sk else 0.0
                rh = float(slp["rem_hrs"] or 0.0) if "rem_hrs" in sk else 0.0
                sleep_q = f"D:{dh:.1f}h L:{lh:.1f}h R:{rh:.1f}h" if (dh + lh + rh) > 0 else slp["quality"]
            else:
                sleep_q = "No entry"

            w_rows = c.execute(
                "SELECT exercise_type, duration_min, calories, steps FROM workouts_log WHERE date_str=?", (d_str,)
            ).fetchall()
            ex_kcal = sum(r["calories"] for r in w_rows)
            ex_mins = sum(r["duration_min"] for r in w_rows)

            bp_rows = c.execute(
                "SELECT systolic, diastolic, pulse FROM blood_pressure WHERE timestamp LIKE ? ORDER BY timestamp DESC",
                (f"{d_str}%",)
            ).fetchall()
            if bp_rows:
                avg_sys = round(sum(r["systolic"] for r in bp_rows) / len(bp_rows))
                avg_dia = round(sum(r["diastolic"] for r in bp_rows) / len(bp_rows))
                bp_txt = f"{avg_sys}/{avg_dia}"
                bp_sub = f"{len(bp_rows)} reading(s)"
            else:
                bp_txt = "--/--"
                bp_sub = "No readings"

            hr_row = c.execute(
                "SELECT value FROM vitals_log WHERE metric_type='Heart Rate' AND timestamp LIKE ? ORDER BY timestamp DESC LIMIT 1",
                (f"{d_str}%",)
            ).fetchone()
            spo2_row = c.execute(
                "SELECT value FROM vitals_log WHERE metric_type='SpO2' AND timestamp LIKE ? ORDER BY timestamp DESC LIMIT 1",
                (f"{d_str}%",)
            ).fetchone()
            wt_row = c.execute(
                "SELECT value FROM vitals_log WHERE metric_type='Weight' ORDER BY timestamp DESC LIMIT 1"
            ).fetchone()

            meals = c.execute(
                "SELECT food_name, grams, kcal FROM meals_log WHERE timestamp LIKE ? ORDER BY id DESC",
                (f"{d_str}%",)
            ).fetchall()

            span_map = {"Day": 0, "Week": 7, "Month": 30, "6 Months": 180, "Year": 365}
            sel_qdate = self.date_edit.date()

            bp_span = self.bp_chart_range.currentText() if hasattr(self, "bp_chart_range") else "Month"
            if bp_span == "Day":
                bp_hist = c.execute(
                    "SELECT substr(timestamp, 12, 5) AS d, substr(timestamp, 1, 10) AS full_d, systolic, diastolic FROM blood_pressure WHERE timestamp LIKE ? ORDER BY timestamp ASC",
                    (f"{d_str}%",)
                ).fetchall()
            else:
                bp_cut = sel_qdate.addDays(-span_map.get(bp_span, 30)).toString("yyyy-MM-dd")
                bp_hist = c.execute(
                    "SELECT substr(timestamp, 6, 5) AS d, substr(timestamp, 1, 10) AS full_d, systolic, diastolic FROM blood_pressure WHERE substr(timestamp, 1, 10) >= ? AND substr(timestamp, 1, 10) <= ? ORDER BY timestamp ASC",
                    (bp_cut, d_str)
                ).fetchall()

            st_span = self.st_chart_range.currentText() if hasattr(self, "st_chart_range") else "Month"
            if st_span == "Day":
                st_hist = c.execute(
                    "SELECT substr(timestamp, 12, 5) AS d, steps FROM steps_log WHERE timestamp LIKE ? ORDER BY timestamp ASC",
                    (f"{d_str}%",)
                ).fetchall()
            else:
                st_cut = sel_qdate.addDays(-span_map.get(st_span, 30)).toString("yyyy-MM-dd")
                st_hist = c.execute(
                    "SELECT substr(date_str, 6, 5) AS d, steps FROM daily_activity WHERE date_str >= ? AND date_str <= ? ORDER BY date_str ASC",
                    (st_cut, d_str)
                ).fetchall()

        self.card_steps["val"].setText(f"{steps:,}")
        self.card_steps["sub"].setText(f"{dist:.2f} km • {act_kcal:.0f} kcal")

        self.card_sleep["val"].setText(f"{sleep_hrs:.1f} hrs")
        self.card_sleep["sub"].setText(sleep_q)

        self.card_ex["val"].setText(f"{ex_kcal:.0f} kcal")
        self.card_ex["sub"].setText(f"{len(w_rows)} session(s) • {ex_mins:.0f} min")

        self.card_bp["val"].setText(bp_txt)
        self.card_bp["sub"].setText(bp_sub)

        hr_val = f"{int(hr_row['value'])} bpm" if hr_row else "-- bpm"
        spo2_val = f"{spo2_row['value']:.0f}%" if spo2_row else "--%"
        wt_val = f"Latest Wt: {wt_row['value']:.1f} kg" if wt_row else "No weight logged"
        self.card_spo2["val"].setText(f"{hr_val} | {spo2_val}")
        self.card_spo2["sub"].setText(wt_val)

        energy = get_day_energy_summary(d_str, cal_goal)
        intake = energy.get("intake_kcal", sum(m["kcal"] for m in meals))
        burned = energy.get("burned_kcal", act_kcal + ex_kcal)
        self.daily_summary_lbl.setText(
            f"Date: {d_str}   |   Intake: {intake:.0f} / {cal_goal:.0f} kcal   |   "
            f"Active Burn: {burned:.0f} kcal   |   Net: {intake - burned:+.0f} kcal"
        )

        if w_rows:
            self.ex_box.setPlainText("\n".join(
                f"• {r['exercise_type']}: {r['duration_min']:.0f} min | {r['calories']:.0f} kcal | {r['steps']} steps"
                for r in w_rows
            ))
        else:
            self.ex_box.setPlainText("No workouts logged for this date.")

        if meals:
            self.nut_box.setPlainText("\n".join(
                f"• {m['food_name']} ({m['grams']:.0f}g) — {m['kcal']:.0f} kcal"
                for m in meals
            ))
        else:
            self.nut_box.setPlainText("No meals logged for this date.")

        self.bp_chart.plot_series(
            [r["d"] for r in bp_hist],
            [r["systolic"] for r in bp_hist],
            [r["diastolic"] for r in bp_hist],
            "Systolic", "Diastolic"
        )
        self.steps_chart.plot_series(
            [r["d"] for r in st_hist],
            [r["steps"] for r in st_hist],
            None,
            "Steps"
        )
