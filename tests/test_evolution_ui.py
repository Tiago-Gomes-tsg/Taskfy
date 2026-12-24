from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QPushButton

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.ui import evolution_watch
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.show()
    window.show_page("evolution")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def texts(page) -> list[str]:
    return [item.text() for item in page.findChildren(QPushButton) if item.isVisible() and item.isEnabled()]


def add(engine, **values) -> int:
    number = engine.add_idea("Botão maior")
    engine._edit(number, **values)
    return number


def test_the_free_mode_needs_confirmation(window):
    page, engine = window.pages["evolution"], window.services.evolution
    page.set_mode("settings")
    page.free.click()
    assert not engine.state()["settings"]["free"] and not page.free.isChecked()
    window.findChild(ConfirmDialog).confirmed.emit()
    assert engine.state()["settings"]["free"] and page.free.isChecked()
    page.stop_all.click()
    assert not engine.state()["settings"]["free"] and not page.free.isChecked()


def test_an_idea_is_kept_while_something_is_missing(window):
    page, engine = window.pages["evolution"], window.services.evolution
    assert page.missing.isVisible()  # No Claude Code in the tests.
    page.idea.setText("Deixar o botão maior")
    page.add_idea()
    assert engine.state()["items"][0]["title"] == "Deixar o botão maior" and engine.work is None
    assert page.idea.text() == ""


def test_a_waiting_change_shows_why_it_asks_and_can_be_discarded_and_restored(window):
    page, engine = window.pages["evolution"], window.services.evolution
    number = add(engine, status="waiting", commit="c", reasons=["apaga arquivos"], tested=False, added=2, removed=1)
    page.refresh()
    QApplication.processEvents()
    assert {"Aprovar", "Ver"} <= set(texts(page))
    assert any("apaga arquivos" in item.text() for item in page.findChildren(evolution_watch.QObject) if hasattr(item, "text"))
    item = engine.state()["items"][0]
    page.show_change(item)
    page.discard(item)
    assert engine.state()["items"][0]["status"] == "refused"
    window._toast.findChild(QPushButton).click()
    assert engine.state()["items"][0]["status"] == "waiting" and number == item["id"]


def test_the_free_mode_restarts_only_when_nobody_is_there(window, monkeypatch):
    engine, done = window.services.evolution, []
    monkeypatch.setattr(window.evolution_watch, "restart", lambda: done.append(1))
    monkeypatch.setattr(engine, "restart_pending", lambda: True)
    monkeypatch.setattr(evolution_watch, "seconds_away", lambda: 3600)
    window.evolution_watch.every_minute()
    assert not done  # Only in the free mode.
    engine.set_free(True)
    monkeypatch.setattr(evolution_watch, "seconds_away", lambda: 5)
    window.evolution_watch.every_minute()
    assert not done
    monkeypatch.setattr(evolution_watch, "seconds_away", lambda: 3600)
    window.evolution_watch.every_minute()
    assert done == [1]


def test_the_copy_before_an_improvement_shows_in_the_backup_page(window):
    copy = window.services.evolution.host.copy_data()
    assert copy.name.startswith("antes-de-melhorar-") and copy in window.services.backup_service.list_automatic_copies()
