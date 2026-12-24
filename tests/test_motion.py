"""Feedback of the buttons, animations and lists that only redraw what changed."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.ui import motion
from taskfy.ui.components.toast import Toast
from taskfy.ui.components.widgets import button, confirm, filling, label
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.windows.main_window import MainWindow


def wait(milliseconds: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    services = build_services(AppConfig.for_testing(tmp_path))
    created = MainWindow(services)
    created.resize(1100, 720)
    created.show()
    app.processEvents()
    motion._state.update(on=True)
    motion._slow.clear()
    yield created
    motion._state.update(on=True)
    motion._slow.clear()
    created.close()
    created.deleteLater()
    app.processEvents()
    close_connections()


@pytest.fixture()
def place():
    app = QApplication.instance() or QApplication([])
    motion._state.update(on=True)
    motion._slow.clear()
    widget = QWidget()
    QVBoxLayout(widget)
    widget.show()
    yield widget
    widget.deleteLater()
    app.processEvents()


def curtains(window) -> list:
    return [item for item in window.findChildren(QWidget) if isinstance(item, motion._Curtain) and item.isVisible()]


@pytest.mark.parametrize("fails", [False, True])
def test_the_button_shows_the_work_it_started_and_how_it_ended(place, fails):
    ended = []

    def work():
        if fails:
            raise ValueError("não deu")

    start = button("Começar", lambda: run_in_background(place, work, ended.append, ended.append))
    place.layout().addWidget(start)
    QTest.mouseClick(start, Qt.MouseButton.LeftButton)
    assert start.busy() and start._pulse < 1
    start._waited = lambda: True  # As if it had taken long enough to be shown.
    loop = QEventLoop()
    watch = QTimer(interval=5)
    watch.timeout.connect(lambda: loop.quit() if ended else None)
    watch.start()
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    assert not start.busy() and start._result is (not fails)
    start.grab()
    wait(motion.RESULT_MS + 200)
    assert start._result is None


def test_work_that_no_button_started_marks_no_button(place):
    other = button("Outro", lambda: None)
    place.layout().addWidget(other)
    other.click()
    run_in_background(place, lambda: None)
    assert not other.busy()


def test_a_button_deleted_during_its_work_is_forgotten(place):
    start = button("Começar", lambda: None)
    ended = []
    start.answer(lambda: ended.append(motion.track_work()))
    start.deleteLater()
    QApplication.sendPostedEvents(None, 52)
    ended[0](True)


def test_the_page_animation_ends_and_never_holds_the_mouse(window):
    window.show_page("tasks")
    (curtain,) = curtains(window)
    assert curtain.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    window.show_page("calendar")
    assert len(curtains(window)) == 1
    wait(motion.PAGE_MS + 150)
    assert not curtains(window)


def test_the_same_page_again_does_not_move(window):
    window.show_page("dashboard")
    wait(motion.PAGE_MS + 150)
    window.show_page("dashboard")
    assert not curtains(window)


def test_without_animations_nothing_moves(window):
    motion.use(False)
    window.show_page("tasks")
    confirm(window, "Excluir?", "Não dá para desfazer.", "Excluir", lambda: None)
    assert not curtains(window)


def test_a_page_that_is_slow_to_draw_opens_without_animation(window, monkeypatch):
    monkeypatch.setattr(motion, "SLOW_PICTURE_MS", -1)
    for key in ("tasks", "calendar", "tasks", "calendar"):
        window.show_page(key)
    wait(motion.PAGE_MS + 150)
    window.show_page("tasks")
    assert not curtains(window)


def test_the_setting_turns_animations_off(window):
    window.show_page("settings")
    page = window.pages["settings"]
    box = next(box for box, key, _default in page._switches if key == motion.SETTING)
    box.setChecked(False)
    assert not motion.on()
    assert window.services.settings_service.get_bool(motion.SETTING, True) is False


def test_the_dialog_answers_while_it_appears(window):
    done = []
    confirm(window, "Excluir?", "Não dá para desfazer.", "Excluir", lambda: done.append(True))
    assert curtains(window)
    accept = next(item for item in window.findChildren(motion.Button) if item.text() == "Excluir")
    QTest.mouseClick(accept, Qt.MouseButton.LeftButton)
    assert done


def test_the_notice_ends_in_its_place(place):
    place.resize(600, 400)
    toast = Toast(place)
    toast.show_message("Pronto")
    start = toast.y()
    toast.show_message("Um texto bem mais comprido que o anterior")
    wait(350)
    assert toast.y() < start and toast.y() == 400 - toast.height() - 22
    assert toast.x() == (600 - toast.width()) // 2


def test_filling_shows_the_new_items_and_keeps_hidden_ones(place):
    holder = QWidget()
    column = QVBoxLayout(holder)
    place.layout().addWidget(holder)
    holder.show()
    hidden = label("escondido")
    hidden.hide()
    with filling(column):
        column.addWidget(shown := label("à vista"))
        column.addWidget(hidden)
    assert shown.isVisible() and not hidden.isVisible() and holder.isVisible()


def test_only_the_changed_card_is_made_again(window):
    services = window.services
    for number in range(3):
        services.task_service.create_task({"title": f"Tarefa {number}"})
    window.show_page("tasks")
    page = window.pages["tasks"]
    cards = page.list._cards if hasattr(page, "list") else page.views["list"].list._cards
    before = dict(cards)
    changed = next(iter(before))
    services.task_service.update_task(changed, {"title": "Outro nome"})
    page.refresh()
    after = page.list._cards if hasattr(page, "list") else page.views["list"].list._cards
    assert {key for key in before if after[key] is not before[key]} == {changed}


def test_the_pages_are_read_ahead_without_the_camera():
    import subprocess
    import sys

    code = (
        "import sys; from taskfy.ui.windows.pages import load_modules; load_modules();"
        "print('taskfy.ui.pages.settings_page' in sys.modules, 'cv2' in sys.modules)"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert result.stdout.split() == ["True", "False"], result.stderr
