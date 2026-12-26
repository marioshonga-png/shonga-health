import pathlib
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QPushButton, QDoubleSpinBox, QComboBox, QFrame, QWidget, QGraphicsDropShadowEffect
)
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import (
    QPainter, QColor, QLinearGradient, QFontDatabase,
    QFont, QFontMetrics, QMovie
)
from shonga_health.database import register_user, verify_user

def _load_custom_font_family() -> str:
    fdir = pathlib.Path(__file__).resolve().parent / "fonts"
    for ext in ("*.ttf", "*.otf", "*.TTF", "*.OTF"):
        for fpath in sorted(fdir.glob(ext)):
            fid = QFontDatabase.addApplicationFont(str(fpath))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                return fams[0]
    return "Sans Serif"

BASE_STYLE = """
    QLabel { color: #f8fafc; background: transparent; }
    QLineEdit {
        background: transparent;
        color: #f8fafc;
        border: none;
        padding: 14px 22px;
        font-size: 22px;
    }
    QDoubleSpinBox, QComboBox {
        background-color: rgba(54, 60, 70, 220);
        color: #f8fafc;
        border: none;
        border-radius: 6px;
        padding: 14px 16px;
        font-size: 22px;
    }
    QPushButton {
        background: transparent;
        color: #ffffff;
        font-weight: bold;
        font-size: 22px;
        border: none;
        padding: 15px 24px;
    }
    QPushButton#regBtn {
        background: transparent;
        color: #ffffff;
        border: none;
    }
"""

class _FadedEdgeInput(QWidget):
    def __init__(self, placeholder: str, is_password: bool = False, on_enter=None, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(placeholder)
        if is_password:
            self.edit.setEchoMode(QLineEdit.Password)
        if on_enter:
            self.edit.returnPressed.connect(on_enter)
        lay.addWidget(self.edit)

    def text(self) -> str:
        return self.edit.text()

    def setText(self, val: str):
        self.edit.setText(val)

    def paintEvent(self, event):
        from PySide6.QtGui import QImage
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        focused = self.edit.hasFocus()
        r, g, b, max_a = (72, 80, 94, 165) if focused else (48, 54, 64, 135)

        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        ip = QPainter(img)

        # Horizontal fade (left & right edges)
        hg = QLinearGradient(0, 0, w, 0)
        hg.setColorAt(0.0, QColor(r, g, b, 0))
        hg.setColorAt(0.11, QColor(r, g, b, max_a))
        hg.setColorAt(0.89, QColor(r, g, b, max_a))
        hg.setColorAt(1.0, QColor(r, g, b, 0))
        ip.fillRect(0, 0, w, h, hg)

        # Vertical alpha mask (top & bottom edges) using DestinationIn composition
        ip.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        vg = QLinearGradient(0, 0, 0, h)
        vg.setColorAt(0.0, QColor(0, 0, 0, 0))
        vg.setColorAt(0.24, QColor(0, 0, 0, 255))
        vg.setColorAt(0.76, QColor(0, 0, 0, 255))
        vg.setColorAt(1.0, QColor(0, 0, 0, 0))
        ip.fillRect(0, 0, w, h, vg)
        ip.end()

        p = QPainter(self)
        p.drawImage(0, 0, img)

class _FadedEdgeButton(QPushButton):
    def __init__(self, text: str, rgb=(225, 23, 58), hover_rgb=(255, 55, 85), parent=None):
        super().__init__(text, parent)
        self.rgb = rgb
        self.hover_rgb = hover_rgb
        self._hovered = False
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        from PySide6.QtGui import QImage
        w, h = self.width(), self.height()
        if w > 0 and h > 0:
            r, g, b = self.hover_rgb if self._hovered else self.rgb
            max_a = 185 if self._hovered else 150
            img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            ip = QPainter(img)

            hg = QLinearGradient(0, 0, w, 0)
            hg.setColorAt(0.0, QColor(r, g, b, 0))
            hg.setColorAt(0.14, QColor(r, g, b, max_a))
            hg.setColorAt(0.86, QColor(r, g, b, max_a))
            hg.setColorAt(1.0, QColor(r, g, b, 0))
            ip.fillRect(0, 0, w, h, hg)

            ip.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            vg = QLinearGradient(0, 0, 0, h)
            vg.setColorAt(0.0, QColor(0, 0, 0, 0))
            vg.setColorAt(0.24, QColor(0, 0, 0, 255))
            vg.setColorAt(0.76, QColor(0, 0, 0, 255))
            vg.setColorAt(1.0, QColor(0, 0, 0, 0))
            ip.fillRect(0, 0, w, h, vg)
            ip.end()

            p = QPainter(self)
            p.drawImage(0, 0, img)
        super().paintEvent(event)

class AngledTitleBanner(QWidget):
    def __init__(self, font_family: str, parent=None):
        super().__init__(parent)
        self.font_family = font_family
        self.setMinimumHeight(130)
        self.setStyleSheet("background: transparent;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        font = QFont(self.font_family, 54)
        p.setFont(font)
        fm = QFontMetrics(font)

        w1 = "Shonga "
        w2 = "Health"
        total_w = fm.horizontalAdvance(w1 + w2)
        w1_w = fm.horizontalAdvance(w1)
        h_ascent = fm.ascent()

        p.translate(self.width() / 2.0, self.height() / 2.0)
        p.rotate(-5.0)
        start_x = -total_w / 2.0
        draw_y = h_ascent / 3.0

        # Multi-layered deep drop shadow for crisp readability over the GIF
        for dx, dy, alpha in [(7, 9, 235), (4, 5, 200), (2, 2, 160)]:
            p.setPen(QColor(0, 0, 0, alpha))
            p.drawText(QPointF(start_x + dx, draw_y + dy), w1 + w2)

        # Red "Shonga" + Crisp White "Health"
        p.setPen(QColor("#ff1744"))
        p.drawText(QPointF(start_x, draw_y), w1)
        p.setPen(QColor("#ffffff"))
        p.drawText(QPointF(start_x + w1_w, draw_y), w2)

class ShongaGifPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent; border: none;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        self.gif_lbl = QLabel(self)
        self.gif_lbl.setAlignment(Qt.AlignCenter)
        self.gif_lbl.setStyleSheet("background: transparent; border: none;")

        adir = pathlib.Path(__file__).resolve().parent / "assets"
        gpath = adir / "shonga.gif"
        if not gpath.exists():
            gpath = adir / "shonga_health.gif"
        self.movie = QMovie(str(gpath))
        self.movie.setScaledSize(self.sizeHint())
        self.gif_lbl.setMovie(self.movie)
        self.movie.start()
        lay.addWidget(self.gif_lbl)

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(1138, 640)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.movie.setScaledSize(self.size())

class _ArtisticDarkDialog(QDialog):
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0.0, QColor("#0a0b0f"))
        grad.setColorAt(0.5, QColor("#14151c"))
        grad.setColorAt(1.0, QColor("#0c0d12"))
        p.fillRect(self.rect(), grad)

class CreateAccountDialog(_ArtisticDarkDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.created_creds = None
        self.setWindowTitle("Shonga Health — Create Account")
        self.setFixedSize(720, 760)
        self.setStyleSheet(BASE_STYLE)

        lay = QVBoxLayout(self)
        lay.setSpacing(16)
        lay.setContentsMargins(42, 32, 42, 32)

        title = QLabel("Create Your Profile")
        title.setStyleSheet("font-size: 36px; font-weight: bold; color: #ff1744;")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)

        card = QFrame()
        card.setStyleSheet("QFrame { background-color: rgba(18, 20, 26, 230); border: 1px solid rgba(255, 23, 68, 110); border-radius: 16px; }")
        form = QFormLayout(card)
        form.setSpacing(15)
        form.setContentsMargins(24, 22, 24, 22)

        self.name_in = QLineEdit(); self.name_in.setPlaceholderText("e.g. Dr Mario Shonga")
        self.sex_in = QComboBox(); self.sex_in.addItems(["Male", "Female"])
        self.height_in = QDoubleSpinBox(); self.height_in.setRange(100.0, 230.0); self.height_in.setValue(175.0); self.height_in.setSuffix(" cm")
        self.user_in = QLineEdit(); self.user_in.setPlaceholderText("Choose username")
        self.pass_in = QLineEdit(); self.pass_in.setPlaceholderText("Choose password"); self.pass_in.setEchoMode(QLineEdit.Password)

        for lbl_txt, widget in [
            ("Full Name:", self.name_in),
            ("Sex:", self.sex_in),
            ("Height:", self.height_in),
            ("Username:", self.user_in),
            ("Password:", self.pass_in),
        ]:
            lbl = QLabel(lbl_txt)
            lbl.setStyleSheet("font-size: 21px; font-weight: bold; color: #f8fafc;")
            form.addRow(lbl, widget)

        lay.addWidget(card)

        self.err_lbl = QLabel("")
        self.err_lbl.setStyleSheet("color: #ff8a80; font-size: 20px;")
        self.err_lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.err_lbl)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("Back to Sign In"); cancel_btn.setObjectName("regBtn"); cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save & Sign In"); save_btn.clicked.connect(self._create)
        btn_row.addWidget(cancel_btn); btn_row.addWidget(save_btn)
        lay.addLayout(btn_row)

    def _create(self):
        uname = self.user_in.text().strip()
        pw = self.pass_in.text()
        fname = self.name_in.text().strip()
        if not fname:
            self.err_lbl.setText("Please enter your full name.")
            return
        ok, msg = register_user(uname, pw, fname, self.sex_in.currentText(), self.height_in.value())
        if ok:
            self.created_creds = (uname, pw)
            self.accept()
        else:
            self.err_lbl.setText(msg)

class LoginDialog(_ArtisticDarkDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.user = None
        self.setWindowTitle("Shonga Health — Sign In")
        self.setFixedSize(1173, 660)
        self.setStyleSheet(BASE_STYLE)

        # Full-bleed background GIF at exact native aspect ratio
        self.right_panel = ShongaGifPanel(self)
        self.right_panel.setGeometry(0, 0, 1173, 660)

        # Translucent feathered vignette on the left end of the GIF so text & buttons overlap directly onto it
        left_wrap = QWidget(self)
        left_wrap.setGeometry(0, 0, 490, 660)
        left_wrap.setObjectName("leftOverlay")
        left_wrap.setStyleSheet(
            "QWidget#leftOverlay { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            "stop:0 rgba(8,10,14,215), stop:0.75 rgba(10,12,18,150), stop:1 rgba(10,12,18,0)); }"
        )

        left_col = QVBoxLayout(left_wrap)
        left_col.setSpacing(12)
        left_col.setContentsMargins(28, 24, 44, 24)

        fam = _load_custom_font_family()
        left_col.addWidget(AngledTitleBanner(fam, self))

        sub = QLabel("Personal Health, Exercise & Vitals Suite")
        sub.setStyleSheet("font-size: 19px; font-weight: bold; color: #f8fafc; background: transparent;")
        sub.setAlignment(Qt.AlignCenter)
        left_col.addWidget(sub)

        card = QFrame()
        card.setStyleSheet("QFrame { background: transparent; border: none; }")
        c_lay = QVBoxLayout(card)
        c_lay.setSpacing(16)
        c_lay.setContentsMargins(6, 10, 6, 10)

        self.user_in = _FadedEdgeInput("Username", parent=card)
        sh_u = QGraphicsDropShadowEffect(self.user_in)
        sh_u.setBlurRadius(24); sh_u.setOffset(0, 6); sh_u.setColor(QColor(0, 0, 0, 215))
        self.user_in.setGraphicsEffect(sh_u)
        c_lay.addWidget(self.user_in)

        self.pass_in = _FadedEdgeInput("Password", is_password=True, on_enter=self.handle_login, parent=card)
        sh_p = QGraphicsDropShadowEffect(self.pass_in)
        sh_p.setBlurRadius(24); sh_p.setOffset(0, 6); sh_p.setColor(QColor(0, 0, 0, 215))
        self.pass_in.setGraphicsEffect(sh_p)
        c_lay.addWidget(self.pass_in)

        left_col.addWidget(card)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #ff8a80; font-size: 19px; font-weight: bold;")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        left_col.addWidget(self.status_lbl)

        btn_row = QHBoxLayout()
        login_btn = _FadedEdgeButton("Sign In", rgb=(220, 20, 52), hover_rgb=(255, 55, 85), parent=self)
        login_btn.clicked.connect(self.handle_login)
        reg_btn = _FadedEdgeButton("Create Account", rgb=(52, 58, 68), hover_rgb=(78, 86, 100), parent=self)
        reg_btn.setObjectName("regBtn")
        reg_btn.clicked.connect(self.open_register)
        btn_row.addWidget(login_btn); btn_row.addWidget(reg_btn)
        left_col.addLayout(btn_row)

        credit = QLabel("Developed by Dr M Shonga\nVersion 1.0")
        credit.setStyleSheet("font-size: 16px; font-weight: bold; color: #e2e8f0;")
        credit.setAlignment(Qt.AlignCenter)
        left_col.addWidget(credit)

        left_wrap.raise_()

    def handle_login(self):
        u = verify_user(self.user_in.text(), self.pass_in.text())
        if u:
            self.user = u
            self.accept()
        else:
            self.status_lbl.setText("Invalid username or password.")

    def open_register(self):
        dlg = CreateAccountDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.created_creds:
            self.user_in.setText(dlg.created_creds[0])
            self.pass_in.setText(dlg.created_creds[1])
            self.handle_login()
