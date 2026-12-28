from __future__ import annotations

import os
from datetime import timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QPushButton

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.time_utils import local_today
from taskfy.ui.components.form_dialog import FormDialog
from taskfy.ui.components.schedule_parts import WeekGrid
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.resize(1280, 800)
    window.show()
    window.show_page("schedule")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def fill(schedule):
    schedule.save_items([{"kind": "sleep"}, {"kind": "work"}, {"kind": "lunch", "light": 1}, {"kind": "gym"}])
    schedule.save_subjects([{"name": "História", "focus": 4}, {"name": "Física"}])


def press(place, text):
    found = [item for item in place.findChildren(QPushButton) if item.isVisible() and text in (item.text(), item.toolTip())]
    assert found, [item.text() for item in place.findChildren(QPushButton) if item.isVisible()]
    found[0].click()
    QApplication.processEvents()


def test_the_interview_goes_from_nothing_to_a_week(window):
    page, schedule = window.pages["schedule"], window.services.schedule_service
    press(page, "Começar as perguntas")
    press(page, "Salvar e continuar")  # Sleep
    press(page, "Não tenho")  # Work
    assert [item.kind for item in schedule.items()] == ["sleep"] and "work" in schedule.routine().answered
    while page.form:
        press(page, "Não tenho")
    press(page, "Outra coisa")
    form = window.centralWidget().findChildren(FormDialog)[-1]
    form.inputs["title"].setText("Aula de violão")
    press(form, "Adicionar")
    assert "Aula de violão" in [item.title for item in schedule.items()]
    press(page, "Adicionar matéria")
    form = window.centralWidget().findChildren(FormDialog)[-1]
    form.inputs["name"].setText("Química")
    press(form, "Salvar")
    press(page, "Ver o meu cronograma")
    assert page.view == "week" and page.findChildren(WeekGrid)
    assert schedule.balance()[0][1] > 0


def test_every_tab_opens_and_every_dialog_too(window):
    page, schedule = window.pages["schedule"], window.services.schedule_service
    fill(schedule)
    schedule.record(schedule.subjects()[0].id, 30)
    schedule.record_gym()
    schedule.add_pause(local_today() + timedelta(3), local_today() + timedelta(4))
    for view in ("day", "week", "routine", "subjects", "streaks"):
        page.open_view(view)
        QApplication.processEvents()
    for step in range(-2, 8):
        page.go_to(local_today() + timedelta(step))
    page.go_to(local_today())
    session = next(item for step in range(8) for item in schedule.agenda(local_today() + timedelta(step)) if not item.done_at)
    part = schedule.day_items(local_today())[0]
    block = schedule.blocks()[0]
    for opened in (
        page.add_date,
        page.record,
        page.edit_routine,
        page.add_pause,
        page.edit_subject,
        page.edit_block,
        lambda: page.edit_block(block),
        lambda: page.move(session),
        lambda: page.finish_other(session),
        lambda: page.change_date(part),
        lambda: page.edit_item(schedule.items()[0]),
        lambda: page.add_item("work"),
        page.add_night,
        page.add_day_off,
        lambda: page.edit_options(schedule.items()[0]),
        lambda: page.edit_subject(schedule.subjects()[0]),
        lambda: page.edit_streak(schedule.streaks()[0]),
    ):
        opened()
        form = window.centralWidget().findChildren(FormDialog)[-1]
        assert form.height() <= window.minimumHeight(), form.inputs
        form.cancelled.emit()
        QApplication.processEvents()


def test_a_form_saves_and_the_week_follows(window):
    page, schedule = window.pages["schedule"], window.services.schedule_service
    fill(schedule)
    page.open_view("week")
    page.edit_routine()
    form = window.centralWidget().findChildren(FormDialog)[-1]
    form.inputs["block_minutes"].setValue(30)
    press(form, "Salvar")
    assert {item.minutes for item in schedule.blocks() if item.kind == "study"} <= {25, 30}
    page.edit_streak(schedule.streaks()[0])
    form = window.centralWidget().findChildren(FormDialog)[-1]
    form.inputs["grace"].setValue(3)
    press(form, "Salvar")
    assert schedule.streaks()[0].rule.grace == 3 and schedule.streaks()[0].rule.follows


def test_the_focus_opens_with_the_task_of_the_study(window):
    page, schedule = window.pages["schedule"], window.services.schedule_service
    fill(schedule)
    schedule.save_routine(make_tasks=False)
    schedule.save_block({"weekday": local_today().weekday(), "start": 1430, "minutes": 5, "subject_id": schedule.subjects()[0].id})
    session = next(item for item in schedule.agenda(local_today()) if item.start == 1430)
    page.start_focus(session.mark)
    assert window.stack.currentWidget() is window.pages["focus"]
    task = window.services.task_service.get(schedule.find(session.mark).task_id)
    assert task.title.startswith("Estudar")
