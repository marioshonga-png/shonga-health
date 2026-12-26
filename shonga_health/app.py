import sys
sys.path.insert(0, "/opt/shonga-health/vendor")
from PySide6.QtWidgets import QApplication
from shonga_health.database import init_db
from shonga_health.settings_dialog import apply_saved_font_to_app
from shonga_health.login_window import LoginDialog
from shonga_health.main_window import MainDashboardWindow

def main():
    init_db()
    app = QApplication(sys.argv)
    apply_saved_font_to_app()
    while True:
        login = LoginDialog()
        if login.exec() != LoginDialog.Accepted or not login.user:
            break
        win = MainDashboardWindow(login.user)
        win.showMaximized()
        app.exec()
        if not getattr(win, "logged_out", False):
            break
    sys.exit(0)

if __name__ == "__main__":
    main()
