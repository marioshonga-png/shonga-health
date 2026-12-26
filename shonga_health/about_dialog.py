from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt
from shonga_health.database import APP_VERSION

class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About Shonga Health — v{APP_VERSION}")
        self.setFixedSize(640, 520)
        self.setStyleSheet("""
            QDialog { background-color: #141821; color: #f8fafc; border: 1px solid #334155; }
            QLabel { color: #e2e8f0; background: transparent; }
            QPushButton {
                background-color: #d50000; color: #ffffff;
                font-weight: bold; font-size: 18px;
                border-radius: 8px; padding: 10px 24px;
            }
            QPushButton:hover { background-color: #ff1744; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)

        title = QLabel(f"Shonga Health — Version {APP_VERSION}")
        title.setStyleSheet("font-size: 26px; font-weight: bold; color: #ff1744;")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)

        sub = QLabel("Offline-First Personal Health, Exercise & Vitals Suite")
        sub.setStyleSheet("font-size: 16px; font-weight: bold; color: #00e5ff;")
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(sub)

        bio = QLabel(
            "About the Developer — Dr M Shonga:\n\n"
            "Dr M Shonga is a South African General Practitioner working for a large emergency "
            "medical company. He graduated with an MBChB from the University of Pretoria and a "
            "BSc Hons (Human Biology) from Wits University.\n\n"
            "Frustrated with commercial smartwatch and health apps that fail to let users import "
            "all their data into a private, non-internet-dependent PC application, he built Shonga "
            "Health so anyone can own, log, and analyze their vitals and workouts offline.\n\n"
            "Outside of emergency medicine, he is an avid, slightly wacky anime lover who blasts "
            "Dubstep and Heavy Metal, occasionally spins Hip-Hop, and unwinds with smooth Jazz to "
            "keep his cortisol levels down.\n\n"
            "Enjoy the App!"
        )
        bio.setWordWrap(True)
        bio.setStyleSheet("font-size: 16px; line-height: 1.4; color: #f1f5f9;")
        lay.addWidget(bio, 1)

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignCenter)
