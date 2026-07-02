from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


PySide6 = pytest.importorskip("PySide6")


@pytest.fixture()
def qt_app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture()
def services(tmp_path):
    from taskfy.app.bootstrap import build_services
    from taskfy.app.config import AppConfig

    return build_services(AppConfig.for_testing(tmp_path))


def test_no_native_modal_apis_in_ui_code():
    forbidden = [
        "QMessageBox",
        "QInputDialog",
        "getOpenFileName",
        "getSaveFileName",
        "getExistingDirectory",
        ".exec()",
    ]
    for path in Path("taskfy/ui").rglob("*.py"):
        if path.as_posix().endswith("taskfy/ui/utils/file_picker.py"):
            continue
        text = path.read_text(encoding="utf-8")
        assert not any(token in text for token in forbidden), path


def test_file_dialogs_are_centralized_for_windows_explorer():
    file_picker = Path("taskfy/ui/utils/file_picker.py").read_text(encoding="utf-8")
    assert "QFileDialog" in file_picker
    for path in Path("taskfy/ui").rglob("*.py"):
        if path.as_posix().endswith("taskfy/ui/utils/file_picker.py"):
            continue
        assert "QFileDialog" not in path.read_text(encoding="utf-8"), path


def test_main_window_keeps_views_in_task_tab_and_sidebar_static(qt_app, services):
    from taskfy.ui.windows.main_window import MainWindow

    window = MainWindow(services)
    try:
        task_page = window.pages["tasks"]
        assert set(task_page.mode_buttons) == {"list", "kanban", "table"}
        assert "kanban" not in window.sidebar.buttons
        assert "table" not in window.sidebar.buttons
        assert not hasattr(window.sidebar, "toggle")
    finally:
        window.close()


def test_theme_preference_applies_immediately(qt_app, services):
    from taskfy.ui.windows.main_window import MainWindow

    window = MainWindow(services)
    try:
        settings = window.pages["settings"]
        settings.refresh()
        index = settings.theme_combo.findData("light")
        assert index >= 0
        settings.theme_combo.setCurrentIndex(index)
        qt_app.processEvents()

        assert services.profile_service.get_profile().theme_preference == "light"
        assert "#FFF8E7" in window.styleSheet()
    finally:
        window.close()
