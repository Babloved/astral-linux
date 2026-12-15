"""Точка входа: python3 -m astral_linux."""

from __future__ import annotations

import signal
import sys

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QApplication

from . import APP_NAME, __version__, util
from .controller import Controller
from .profiles import ProfileStore
from .settings import Settings
from .ui import theme
from .ui.main_window import MainWindow, make_icon


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if "--version" in args[1:]:
        print(f"{APP_NAME} {__version__} (Linux)")
        return 0
    util.ensure_dirs()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("astral-linux")
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(make_icon())
    app.setStyleSheet(theme.QSS)

    settings = Settings()
    store = ProfileStore()
    controller = Controller(settings, store)
    window = MainWindow(controller)
    app.aboutToQuit.connect(controller.shutdown)

    def _quit(*_args) -> None:
        app.quit()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _quit)
        except (OSError, ValueError):
            pass
    heartbeat = QTimer()
    heartbeat.start(400)
    heartbeat.timeout.connect(lambda: None)

    window.show()
    if settings.get("auto_connect", False):
        QTimer.singleShot(600, controller.connect)
    if len(sys.argv) > 1 and "--minimized" in sys.argv[1:] and window._tray is not None:
        window.hide()
    return int(app.exec_())


if __name__ == "__main__":
    sys.exit(main())
