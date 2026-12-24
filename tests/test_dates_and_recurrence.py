from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.quick_add import parse_quick_task
from taskfy.core.recurrence import next_occurrence
from taskfy.core.time_utils import end_of_day, format_moment, local_now, local_today, utc_now_iso

# Wednesday
NOW = datetime(2026, 3, 4, 10, 0).astimezone()


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


def _due(services, title, hours, **extra):
    due = (local_now() + timedelta(hours=hours)).isoformat(timespec="seconds")
    return services.task_service.create_task(
        {"title": title, "due_type": "datetime", "due_datetime": due, **extra}
    )


@pytest.mark.parametrize(
    ("due", "rule", "now", "expected"),
    [
        ((2026, 3, 4, 9), "diaria", NOW, (2026, 3, 5, 9)),
        ((2026, 3, 6, 9), "dias_uteis", NOW, (2026, 3, 9, 9)),
        ((2026, 3, 4, 18), "semanal", NOW, (2026, 3, 11, 18)),
        ((2026, 3, 4, 18), "quinzenal", NOW, (2026, 3, 18, 18)),
        ((2026, 1, 31, 8), "mensal", datetime(2026, 2, 1).astimezone(), (2026, 2, 28, 8)),
        ((2026, 1, 31, 8), "mensal", datetime(2026, 3, 1).astimezone(), (2026, 3, 31, 8)),
        ((2024, 2, 29, 8), "anual", datetime(2024, 3, 1).astimezone(), (2025, 2, 28, 8)),
        # Very late: skips the dates that already passed.
        ((2026, 1, 5, 9), "semanal", NOW, (2026, 3, 9, 9)),
    ],
)
def test_next_occurrence(due, rule, now, expected):
    result = next_occurrence(datetime(*due).astimezone(), rule, now)
    assert result.replace(tzinfo=None) == datetime(*expected)


CATEGORIES = [SimpleNamespace(id=1, name="Casa"), SimpleNamespace(id=2, name="Saúde")]
PRIORITIES = [SimpleNamespace(id=7, name="Alta"), SimpleNamespace(id=8, name="Sem prioridade")]


@pytest.mark.parametrize(
    ("text", "title", "due", "extra"),
    [
        ("Pagar luz amanhã 18h #casa !alta", "Pagar luz", (2026, 3, 5, 18, 0), {"category_id": 1, "priority_id": 7}),
        ("Reunião hoje às 14:30", "Reunião", (2026, 3, 4, 14, 30), {}),
        ("Remédio 8h", "Remédio", (2026, 3, 5, 8, 0), {}),
        ("Dentista sexta 9h30 #saude", "Dentista", (2026, 3, 6, 9, 30), {"category_id": 2}),
        ("Entregar projeto na segunda-feira", "Entregar projeto", (2026, 3, 9, 23, 59), {}),
        ("Viagem 25/12", "Viagem", (2026, 12, 25, 23, 59), {}),
        ("IPVA dia 10/01", "IPVA", (2027, 1, 10, 23, 59), {}),
        ("Estudar em 3 dias 45min", "Estudar", (2026, 3, 7, 23, 59), {"estimated_minutes": 45}),
        ("Ler 2h", "Ler", None, {"estimated_minutes": 120}),
        ("Lixo toda terça 20h", "Lixo", (2026, 3, 10, 20, 0), {"recurrence_rule": "semanal"}),
        ("Ponto todo dia útil 9h", "Ponto", (2026, 3, 5, 9, 0), {"recurrence_rule": "dias_uteis"}),
        ("Aluguel todo mês", "Aluguel", (2026, 3, 4, 23, 59), {"recurrence_rule": "mensal"}),
        # Nothing here is a date, a time or a known name.
        ("Ler a segunda parte do livro #novo", "Ler a segunda parte do livro #novo", None, {}),
        ("Resolver 31/02", "Resolver 31/02", None, {}),
        ("Comprar 2 pães", "Comprar 2 pães", None, {}),
    ],
)
def test_quick_add(text, title, due, extra):
    task = parse_quick_task(text, categories=CATEGORIES, priorities=PRIORITIES, now=NOW)
    assert task.title == title
    assert (task.due.replace(tzinfo=None) if task.due else None) == (datetime(*due) if due else None)
    values = {name: getattr(task, name) for name in extra}
    assert values == extra


def test_format_moment():
    assert format_moment("2026-03-04T18:30:00", now=NOW) == "hoje, 18:30"
    assert format_moment("2026-03-05T23:59:00", now=NOW) == "amanhã"
    assert format_moment(None, fallback="sem prazo") == "sem prazo"


def test_overdue_compares_moments_and_not_text(services):
    _due(services, "futura", 1)
    _due(services, "passada", -1)
    assert [task.title for task in services.task_service.tasks.overdue_tasks(utc_now_iso())] == ["passada"]


def test_deadline_notifications_skip_done_and_follow_reschedule(services):
    done = _due(services, "feita", -2)
    services.task_service.complete_task(done.id)
    late = _due(services, "atrasada", -1)
    assert [n.kind for n in services.notification_service.scan_deadlines()] == ["overdue"]
    assert services.notification_service.scan_deadlines() == []

    earlier = (local_now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    services.task_service.update_task(late.id, {"due_type": "datetime", "due_datetime": earlier})
    assert len(services.notification_service.scan_deadlines()) == 1


def test_completing_a_repeating_task_creates_the_next_one(services):
    task = _due(services, "regar", 1, recurrence_rule="semanal", subtasks=["sala", "varanda"])
    services.task_service.set_subtask_completed(services.task_service.list_subtasks(task.id)[0].id, True)

    services.task_service.complete_task(task.id)
    services.task_service.reopen_task(task.id)
    services.task_service.complete_task(task.id)

    tasks = [item for item in services.task_service.list_tasks() if item.title == "regar"]
    following = next(item for item in tasks if item.id != task.id)
    assert len(tasks) == 2
    assert following.status == "todo"
    assert following.recurrence_rule == "semanal"
    assert following.subtask_count == 2 and following.completed_subtask_count == 0
    assert datetime.fromisoformat(following.due_datetime) > local_now() + timedelta(days=6)


def test_saving_as_done_in_the_form_counts_as_completed(services):
    task = services.task_service.create_task({"title": "via formulário"})
    saved = services.task_service.update_task(task.id, {"title": "via formulário", "status": "done"})
    assert saved.status == "done" and saved.completed_at
    created = services.task_service.create_task({"title": "já feita", "status": "done"})
    assert created.completed_at


def test_restoring_from_trash_keeps_status(services):
    task = services.task_service.create_task({"title": "feita"})
    services.task_service.complete_task(task.id)
    services.task_service.delete_task(task.id)
    assert services.task_service.restore_task(task.id).status == "done"


def test_day_totals_use_the_local_day(services):
    midnight = datetime.combine(local_today(), datetime.min.time()).astimezone()
    session = services.focus_service.start(None, 25)
    services.focus_service.focus.update(
        session.id,
        {
            "state": "completed",
            "elapsed_seconds": 600,
            "started_at": (midnight + timedelta(minutes=1)).astimezone(UTC).isoformat(),
        },
    )
    services.task_service.create_task(
        {"title": "hoje", "due_type": "datetime", "due_datetime": end_of_day(local_today()).isoformat()}
    )
    summary = services.analytics_service.dashboard()
    assert summary["focus_today_seconds"] == 600
    assert summary["today"] == 1


def test_search_ignores_accents(services):
    services.task_service.create_task({"title": "Reunião de orçamento"})
    assert len(services.task_service.list_tasks(search="REUNIAO")) == 1


def test_duplicate_names_give_a_readable_error(services):
    name = services.category_service.list_categories()[0].name
    with pytest.raises(ValidationError, match="Já existe"):
        services.category_service.create_category(name, "#FFFFFF")
    services.flashcard_service.create_deck("Redes")
    with pytest.raises(ValidationError, match="Já existe"):
        services.flashcard_service.create_deck("Redes")
