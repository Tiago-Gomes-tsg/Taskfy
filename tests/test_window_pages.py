from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.sidebar import NAVIGATION
from taskfy.ui.components.widgets import button, page_layout, tab_bar
from taskfy.ui.windows.main_window import MainWindow
from taskfy.ui.windows.pages import PAGES


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.resize(window.minimumSize())
    window.show()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def test_only_the_first_page_is_built_at_the_start(window):
    assert [key for key in PAGES if window.pages.open(key)] == ["dashboard"]
    window.show_page("reports")
    assert window.pages.open("reports") is window.stack.currentWidget()
    assert window.pages["reports"] is window.pages.open("reports")


def test_the_start_does_not_load_the_camera_libraries():
    code = "import sys, taskfy.app.bootstrap, taskfy.ui.windows.main_window; sys.exit('cv2' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], timeout=60).returncode == 0


def test_closing_does_not_build_the_agent_page(window):
    window.force_quit = True
    window.close()
    assert window.pages.open("agent") is None


def test_news_from_another_device_do_not_build_pages(window):
    window._link_changed("devices")
    window._link_changed("data")
    assert window.pages.open("devices") is None and window.pages.open("files") is None


def test_every_page_is_in_the_menu_and_in_the_executable():
    in_menu = [key for _title, entries in NAVIGATION for key, _text, _icon in entries]
    assert sorted(in_menu) == sorted(PAGES)
    for module, _name in PAGES.values():
        # packaging/pyinstaller_taskfy.spec looks for this name.
        assert module.endswith("_page") and Path(f"taskfy/ui/pages/{module}.py").is_file()


def test_the_menu_shows_the_open_page(window):
    for key in PAGES:
        window.show_page(key)
        QApplication.processEvents()
        entry, view = window.sidebar.buttons[key], window.sidebar.navigation.viewport()
        top = entry.mapTo(view, QPoint(0, 0)).y()
        assert entry.isChecked() and top >= 0 and top + entry.height() <= view.height(), key


@pytest.fixture()
def real_font():
    """Without a screen Qt has no fonts, and its replacement is wider than the one people see."""
    app = QApplication.instance() or QApplication([])
    fonts = [Path(os.environ.get("WINDIR", "")) / "Fonts" / name for name in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf")]
    if not all(font.is_file() for font in fonts):
        pytest.skip("Needs the Windows fonts.")
    loaded = [QFontDatabase.addApplicationFont(str(font)) for font in fonts]
    yield app
    for font in loaded:
        QFontDatabase.removeApplicationFont(font)


def test_every_page_fits_the_smallest_window(real_font, window):
    room = window.minimumWidth() - window.sidebar.width()
    too_wide = {}
    for key in PAGES:
        window.show_page(key)
        QApplication.processEvents()
        if (needed := window.pages[key].minimumSizeHint().width()) > room:
            too_wide[key] = needed
    assert not too_wide, room


def test_the_player_only_takes_room_when_there_is_music(window, tmp_path):
    assert window.sidebar.ambient_player.isHidden()
    track = tmp_path / "musica.mp3"
    track.write_bytes(b"ID3" + b"0" * 64)
    window.audio_controller.enqueue([track])
    assert window.sidebar.ambient_player.isVisible()


def test_tabs_stay_by_the_title_and_actions_on_the_other_side(window):
    page = window.pages["reports"].__class__.__base__()
    tabs = tab_bar([("a", "Um", "list"), ("b", "Dois", "list")], lambda _key: None)
    action = button("Criar", lambda: None, primary=True)
    page_layout(page, "Teste", *tabs.values(), action).addStretch(1)
    page.resize(900, 300)
    page.show()
    QApplication.processEvents()
    assert tabs["a"].x() < tabs["b"].x() < 450 < action.x()
    page.close()


def test_an_empty_page_keeps_its_texts_together(window):
    empty = EmptyState("Nada", "Explicação")
    empty.resize(500, 600)
    empty.show()
    QApplication.processEvents()
    title, text = empty.title, empty.description
    assert text.y() - title.geometry().bottom() < 20
    empty.close()
