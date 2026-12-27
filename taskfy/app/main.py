from __future__ import annotations

import logging
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv

from taskfy import __version__
from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig, project_root
from taskfy.app.logging_config import log_unhandled


def main() -> int:
    if "--agent-tools" in sys.argv[1:]:
        # An agent started this copy to use the Taskfy tools. No window opens.
        from taskfy.integrations.agents.tools_server import main as serve_tools

        return serve_tools()
    load_dotenv(project_root() / ".env")
    sys.excepthook = log_unhandled
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        from taskfy.app.single_instance import SingleInstance
        from taskfy.core.one_thread import open_numpy
        from taskfy.integrations.system import startup
        from taskfy.ui.fonts import app_font
        from taskfy.ui.windows.main_window import MainWindow
    except ImportError as exc:
        print(f"Falta uma dependência ({exc}). Rode: pip install -r requirements.txt")
        return 2

    app = QApplication(sys.argv)
    app.setApplicationName("Taskfy")
    app.setOrganizationName("Taskfy")
    app.setStyle("Fusion")
    app.setFont(app_font(10))

    config = AppConfig.load()
    instance = SingleInstance(config.data_dir)
    if not instance.acquire():
        if startup.FLAG in sys.argv[1:] or not instance.running.should_give_way(__version__):
            return 0
        from taskfy.ui.old_version import OldVersion

        if not OldVersion(instance.running, __version__, config.db_path).exec() or not instance.acquire():
            return 0

    services = build_services(config)
    services.reading_service.add_ready_catalogs()
    window = MainWindow(services)
    if services.link.enabled():
        window.prepare_agent()  # The other devices may ask for it right away.
        try:
            services.link.start()
        except OSError:
            logging.getLogger(__name__).exception("A conexão com os outros aparelhos não pôde ser ligada")
    instance.activated.connect(window.open_by_person)
    if startup.FLAG in sys.argv[1:]:
        window.start_with_windows()
    elif window.should_start_minimized():
        window.hide()
    else:
        window.show()
    open_numpy()  # The eye needs it to draw the first picture. Not earlier, so that the window comes first.
    QTimer.singleShot(1500, window.prepare_agent)
    QTimer.singleShot(1800, window.day_teller.open_day)
    QTimer.singleShot(2500, window.prepare_pages)
    QTimer.singleShot(3000, window.make_daily_copy)
    QTimer.singleShot(4000, window.scan_local_notifications)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
