from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QPushButton,
    QCalendarWidget, QMenu, QWidgetAction
)
from PySide6.QtCore import Qt, QDate, Signal

class DateMenuSelector(QWidget):
    dateChanged = Signal(QDate)

    def __init__(self, initial_date: QDate = None, font_size: int = 16, pad_v: int = 7, parent=None):
        super().__init__(parent)
        self._date = initial_date if (initial_date and initial_date.isValid()) else QDate.currentDate()
        self._fmt = "yyyy-MM-dd"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        side_pad_h = 14 if font_size <= 18 else 18
        center_min_w = 175 if font_size <= 18 else 235

        btn_style_side = f"""
            QPushButton {{
                background-color: rgba(30, 38, 52, 235);
                color: #00e5ff; font-weight: bold; font-size: {font_size}px;
                border: 1px solid rgba(0, 229, 255, 95);
                border-radius: 7px; padding: {pad_v}px {side_pad_h}px;
            }}
            QPushButton:hover {{ background-color: rgba(0, 172, 193, 215); color: #ffffff; }}
        """
        btn_style_center = f"""
            QPushButton {{
                background-color: rgba(24, 30, 42, 240);
                color: #ffffff; font-weight: bold; font-size: {font_size}px;
                border: 1px solid rgba(0, 229, 255, 135);
                border-radius: 7px; padding: {pad_v}px 18px; min-width: {center_min_w}px;
            }}
            QPushButton:hover {{ background-color: rgba(0, 172, 193, 215); }}
        """

        self.btn_prev = QPushButton("◀")
        self.btn_prev.setToolTip("Previous Day")
        self.btn_prev.setStyleSheet(btn_style_side)
        self.btn_prev.clicked.connect(lambda: self.setDate(self._date.addDays(-1)))

        self.btn_center = QPushButton()
        self.btn_center.setToolTip("Click to open Month & Year Calendar")
        self.btn_center.setStyleSheet(btn_style_center)
        self.btn_center.clicked.connect(self._show_calendar_popup)

        self.btn_next = QPushButton("▶")
        self.btn_next.setToolTip("Next Day")
        self.btn_next.setStyleSheet(btn_style_side)
        self.btn_next.clicked.connect(lambda: self.setDate(self._date.addDays(1)))

        lay.addWidget(self.btn_prev)
        lay.addWidget(self.btn_center, 1)
        lay.addWidget(self.btn_next)
        self._sync_label()

    def date(self) -> QDate:
        return self._date

    def setDate(self, d: QDate):
        if d and d.isValid() and d != self._date:
            self._date = d
            self._sync_label()
            self.dateChanged.emit(self._date)

    def setDisplayFormat(self, fmt: str):
        self._fmt = fmt or "yyyy-MM-dd"
        self._sync_label()

    def setCalendarPopup(self, enabled: bool):
        pass

    def _sync_label(self):
        self.btn_center.setText(f"📅  {self._date.toString(self._fmt)}  ▾")

    def _show_calendar_popup(self):
        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background-color: #141a24; border: 1px solid #00e5ff; border-radius: 8px; padding: 6px; }")
        container = QWidget(menu)
        c_lay = QVBoxLayout(container)
        c_lay.setContentsMargins(4, 4, 4, 4)
        c_lay.setSpacing(6)

        cal = QCalendarWidget(container)
        cal.setSelectedDate(self._date)
        cal.setGridVisible(True)
        cal.setNavigationBarVisible(True)
        cal.setMinimumSize(360, 275)
        cal.setStyleSheet("""
            QCalendarWidget QWidget { alternate-background-color: #1c2433; background-color: #141a24; color: #f8fafc; }
            QCalendarWidget QToolButton {
                color: #00e5ff; font-weight: bold; font-size: 16px;
                background-color: #1e293b; border-radius: 5px; padding: 6px 10px; margin: 2px;
            }
            QCalendarWidget QToolButton:hover { background-color: #00acc1; color: #ffffff; }
            QCalendarWidget QMenu { background-color: #1e293b; color: #ffffff; font-size: 15px; }
            QCalendarWidget QSpinBox {
                background-color: #1e293b; color: #00e5ff; font-weight: bold;
                font-size: 16px; border: 1px solid #334155; border-radius: 4px; padding: 3px 6px;
            }
            QCalendarWidget QAbstractItemView:enabled {
                color: #f8fafc; selection-background-color: #00acc1; selection-color: #ffffff; font-size: 15px;
            }
        """)

        def _on_picked(qdate):
            self.setDate(qdate)
            menu.close()

        cal.clicked.connect(_on_picked)
        c_lay.addWidget(cal)

        btn_today = QPushButton("Jump to Today")
        btn_today.setStyleSheet("""
            QPushButton {
                background-color: #00acc1; color: #ffffff; font-weight: bold;
                font-size: 15px; border-radius: 6px; padding: 7px 12px;
            }
            QPushButton:hover { background-color: #26c6da; }
        """)
        btn_today.clicked.connect(lambda: _on_picked(QDate.currentDate()))
        c_lay.addWidget(btn_today)

        act = QWidgetAction(menu)
        act.setDefaultWidget(container)
        menu.addAction(act)
        menu.exec(self.btn_center.mapToGlobal(self.btn_center.rect().bottomLeft()))
