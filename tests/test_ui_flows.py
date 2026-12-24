from __future__ import annotations

import os
import time
from datetime import timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.app.single_instance import SingleInstance
from taskfy.core.time_utils import local_day, local_today
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def window(app, tmp_path):
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.resize(1280, 760)
    window.show()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    app.processEvents()


def modals(window) -> list[ModalOverlay]:
    QApplication.processEvents()
    return [item for item in window.findChildren(ModalOverlay) if item.isVisible()]


def test_quick_add_creates_the_task_and_shows_it(window):
    window.show_page("tasks")
    line = window.pages["tasks"].quick_add
    line.input.setText("Pagar luz amanhã 18h")
    QTest.keyClick(line.input, Qt.Key.Key_Return)

    task = next(t for t in window.services.task_service.list_tasks() if t.title == "Pagar luz")
    assert local_day(task.due_datetime) == local_today() + timedelta(days=1)
    assert line.input.text() == ""


def test_completing_a_task_can_be_undone(window):
    service = window.services.task_service
    task = service.create_task({"title": "Regar plantas"})
    window.actions.run("complete", task.id)
    assert service.tasks.get(task.id).status == "done"

    window._toast.action.click()
    assert service.tasks.get(task.id).status == "todo"


def test_escape_closes_a_clean_dialog(window):
    window.actions.create()
    assert len(modals(window)) == 1
    QTest.keyClick(modals(window)[0], Qt.Key.Key_Escape)
    assert modals(window) == []


def test_calendar_day_is_the_deadline_of_a_new_task(window):
    day = local_today() + timedelta(days=9)
    window.actions.create(day)
    dialog = modals(window)[0].content
    assert dialog.due_enabled.isChecked()
    assert dialog.due_date.date().toPython() == day


def test_every_page_opens_in_both_themes(window):
    for theme in ("light", "dark"):
        window.services.profile_service.update_profile(theme_preference=theme)
        window.apply_theme()
        for key in window.pages:
            window.show_page(key)
            assert not window.grab().isNull()


def test_task_menu_opens(window):
    task = window.services.task_service.create_task({"title": "Com menu"})
    window.actions.show_menu(task.id, QPoint(10, 10))
    texts = [action.text() for menu in window.findChildren(QMenu) for action in menu.actions()]
    assert {"Editar", "Duplicar", "Mover para a lixeira"} <= set(texts)


def test_forms_save_through_the_dialog(window):
    window.show_page("settings")
    window.pages["settings"].edit_category(new=True)
    form = modals(window)[0].content
    form.inputs["name"].setText("Jardim")
    form.submitted.emit()
    assert "Jardim" in {item.name for item in window.services.category_service.list_categories()}
    assert modals(window) == []


def test_icons_survive_copies(app):
    for name in ("tasks", "more", "delete"):
        copy = type(icon(name))(icon(name))
        assert not copy.pixmap(18, 18).isNull()


def test_background_result_arrives_in_the_interface_thread(window, app):
    from PySide6.QtCore import QThread

    seen = []
    run_in_background(window, lambda: 42, lambda value: seen.append((value, QThread.currentThread())), seen.append)
    limit = time.monotonic() + 5
    while not seen and time.monotonic() < limit:
        app.processEvents()
        time.sleep(0.01)
    assert seen == [(42, app.thread())]


def test_second_start_wakes_the_first(app, tmp_path):
    first, second = SingleInstance(tmp_path), SingleInstance(tmp_path)
    woken = []
    first.activated.connect(lambda: woken.append(True))
    assert first.acquire()
    assert not second.acquire()
    limit = time.monotonic() + 5
    while not woken and time.monotonic() < limit:
        app.processEvents()
        time.sleep(0.01)
    assert woken
