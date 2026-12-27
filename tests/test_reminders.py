"""What a phone with the app closed learns of the tasks of this computer."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.time_utils import local_now, local_today
from taskfy.link.phones import Phones
from taskfy.link.reminders import Reminders

PHONE = "a" * 32


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


def due(hours: int):
    return local_now().replace(second=0, microsecond=0) + timedelta(hours=hours)


def millis(moment) -> int:
    return int(moment.timestamp() * 1000)


def test_open_tasks_go_with_the_version_of_the_sync_and_a_finished_one_says_so(services):
    reminders = Reminders(services.link.sync, services.schedule_service)
    task = services.task_service.create_task({"title": "Pagar luz", "due_datetime": due(3).isoformat()})
    services.task_service.create_task({"title": "Sem prazo"})
    first = reminders.read()
    [item] = [item for item in first["items"] if item["at"]]
    assert (item["kind"], item["title"], item["at"]) == ("task", "Pagar luz", millis(due(3)))
    records, *_ = services.link.sync.changes_since(0)
    assert item["version"] == next(record["version"] for record in records if record["uid"] == item["id"])
    assert reminders.read() is first  # Nothing changed, so nothing is compared again.
    services.task_service.complete_task(task.id)
    second = reminders.read()
    [after] = [other for other in second["items"] if other["id"] == item["id"]]
    assert after["at"] == 0 and after["version"] > item["version"] and second["mark"] != first["mark"]
    assert "Pagar luz" not in str(after)


def test_a_study_tells_its_beginning_and_not_the_end_of_the_day(services):
    schedule = services.schedule_service
    schedule.save_subject({"name": "Física"})
    [subject] = schedule.subjects()
    day = local_today() + timedelta(days=1)
    schedule.save_block({"kind": "study", "subject_id": subject.id, "weekday": day.weekday(), "start": 600, "minutes": 50})
    schedule.refresh()
    start = local_now().replace(year=day.year, month=day.month, day=day.day, hour=10, minute=0, second=0, microsecond=0)
    # The subject alone already filled the rest of the week.
    [item] = [item for item in Reminders(services.link.sync, schedule).read()["items"] if item["at"] == millis(start)]
    assert (item["kind"], item["title"], item["minutes"], item["at"]) == ("study", "Estudar Física", 50, millis(start))
    schedule.skip(next(one.mark for one in schedule.agenda(day) if one.start == 600))
    items = Reminders(services.link.sync, schedule).read()["items"]
    assert items and not [item for item in items if item["at"] == millis(start)]


def test_only_a_phone_that_asks_hears_of_the_tasks_and_only_when_they_change():
    phones = Phones(lambda: {}, lambda *_news: None)
    known = {"line": phones.id, "wants": {}}
    phones.set_tasks({"mark": "m1", "items": [], "fires": []})
    assert "tasks" not in phones.answer(PHONE, known, 0)
    assert not phones.wants_tasks()
    assert phones.answer(PHONE, known | {"tasks": ""}, 10)["tasks"]["mark"] == "m1"
    assert phones.wants_tasks()
    assert "tasks" not in phones.answer(PHONE, known | {"tasks": "m1"}, 0)
    with ThreadPoolExecutor() as pool:
        waiting = pool.submit(phones.answer, PHONE, known | {"tasks": "m1"}, 10)
        time.sleep(0.1)
        phones.set_tasks({"mark": "m2", "items": [], "fires": []})
        assert waiting.result(3)["tasks"]["mark"] == "m2"
