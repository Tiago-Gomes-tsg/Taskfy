from __future__ import annotations

import logging
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from taskfy.app.bootstrap import build_services


def _taskfy_font():
    from taskfy.ui.fonts import app_font

    return app_font(10)


def main() -> int:
    services = build_services()
    try:
        from PySide6.QtWidgets import QApplication

        from taskfy.ui.windows.main_window import MainWindow
    except ImportError as exc:
        logging.getLogger(__name__).error("PySide6 is required to run the desktop app: %s", exc)
        print("PySide6 não está instalado. Rode: pip install -r requirements.txt")
        return 2

    app = QApplication(sys.argv)
    app.setApplicationName("Taskfy")
    app.setOrganizationName("Taskfy")
    app.setStyle("Fusion")
    app.setFont(_taskfy_font())
    window = MainWindow(services)
    if window.should_start_minimized():
        window.start_minimized_to_tray()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
