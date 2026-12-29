from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import format_due, local_today


def test_task_crud_lifecycle(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    category = services.category_service.list_categories()[0]
    priority = services.priority_service.list_priorities()[0]
    assert services.task_template_service.list_templates()

    task = services.task_service.create_task(
        {
            "title": "Preparar proposta",
            "description": "Escrever escopo e enviar ao cliente.",
            "category_id": category.id,
            "priority_id": priority.id,
            "estimated_minutes": 50,
            "timer_enabled": True,
            "subtasks": ["Definir escopo", "Enviar ao cliente"],
        }
    )

    assert task.id > 0
    assert task.status == "todo"
    assert task.subtask_count == 2
    assert services.task_service.get(task.id).title == "Preparar proposta"
    assert [item.title for item in services.task_service.list_subtasks(task.id)] == [
        "Definir escopo",
        "Enviar ao cliente",
    ]
    first_subtask = services.task_service.list_subtasks(task.id)[0]
    services.task_service.set_subtask_completed(first_subtask.id, True)
    assert services.task_service.get(task.id).completed_subtask_count == 1

    updated = services.task_service.update_task(
        task.id,
        {"title": "Preparar proposta final", "subtasks": ["Definir escopo", "Revisar contrato"]},
    )
    assert updated.title == "Preparar proposta final"
    assert updated.subtask_count == 2
    assert updated.completed_subtask_count == 1

    duplicate = services.task_service.duplicate_task(task.id)
    assert duplicate.subtask_count == 2
    services.task_service.permanently_delete_task(duplicate.id)

    completed = services.task_service.complete_task(task.id)
    assert completed.status == "done"
    assert completed.completed_at is not None

    reopened = services.task_service.reopen_task(task.id)
    assert reopened.status == "todo"
    assert reopened.completed_at is None

    completed = services.task_service.complete_task(task.id)
    assert completed.status == "done"

    archived = services.task_service.archive_task(task.id)
    assert archived.status == "archived"
    assert archived.archived_at is not None
    assert archived.completed_at == completed.completed_at

    deleted = services.task_service.delete_task(task.id)
    assert deleted.deleted_at is not None
    assert services.task_service.list_tasks() == []

    restored = services.task_service.restore_task(task.id)
    assert restored.deleted_at is None
    assert restored.status == "todo"


def test_task_priority_sort_and_file_extension_guard(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    low, medium, high = services.priority_service.list_priorities()[-1], services.priority_service.list_priorities()[1], services.priority_service.list_priorities()[0]

    low_task = services.task_service.create_task({"title": "bbb", "priority_id": low.id})
    high_task = services.task_service.create_task({"title": "aaa", "priority_id": high.id})
    medium_task = services.task_service.create_task({"title": "ccc", "priority_id": medium.id})

    by_priority = services.task_service.list_tasks(sort_by="priority")
    assert [task.id for task in by_priority[:3]] == [high_task.id, medium_task.id, low_task.id]

    by_title = services.task_service.list_tasks(sort_by="title")
    assert [task.title for task in by_title[:3]] == ["aaa", "bbb", "ccc"]

    bad_file = tmp_path / "anexo.exe"
    bad_file.write_text("não é imagem", encoding="utf-8")
    try:
        services.task_service.create_task({"title": "arquivo ruim", "image_path": str(bad_file)})
    except ValidationError as exc:
        assert "Imagem da tarefa" in str(exc)
    else:
        raise AssertionError("Extensão inválida deveria ser recusada.")

    bad_photo = tmp_path / "perfil.txt"
    bad_photo.write_text("não é foto", encoding="utf-8")
    try:
        services.profile_service.update_profile(photo_source=bad_photo)
    except ValidationError as exc:
        assert "Foto de perfil" in str(exc)
    else:
        raise AssertionError("Foto com extensão inválida deveria ser recusada.")

def test_tasks_are_in_the_order_of_the_time_they_show(tmp_path):
    """The same tasks as in celular/testes/tarefas.test.js."""
    services = build_services(AppConfig.for_testing(tmp_path))
    day = local_today() + timedelta(days=3)

    def at(hour, minute=0, ahead=0):
        return datetime(day.year, day.month, day.day, hour, minute).astimezone() + timedelta(days=ahead)

    def add(title, due=None, start=None, priority=None):
        fields = {"title": title, "priority_id": priority}
        if due:
            fields |= {"due_type": "datetime", "due_datetime": due.isoformat(timespec="seconds")}
        if start:
            fields["start_datetime"] = start.isoformat(timespec="seconds")
        services.task_service.create_task(fields)

    heavy = services.priority_service.list_priorities()[0].id
    add("Estudo da noite", at(23, 59), at(20))
    add("Entregar", at(15))
    add("Estudo da manhã", at(23, 59), at(8))
    add("Dia inteiro", at(23, 59), priority=heavy)
    add("Sem prazo")
    add("Amanhã", at(7, ahead=1))
    add("Almoço", at(12), priority=heavy)
    order = ["Estudo da manhã", "Almoço", "Entregar", "Estudo da noite", "Dia inteiro", "Amanhã", "Sem prazo"]
    found = services.task_service.list_tasks(sort_by="due")
    assert [task.title for task in found] == order
    assert format_due(found[0]).endswith("08:00")
    assert [task.title for task in services.task_service.upcoming(10)] == order


def test_task_page_starts_in_the_order_of_time_and_keeps_the_choice(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from taskfy.ui.pages.task_workspace_page import TaskWorkspacePage
    from taskfy.ui.task_actions import TaskActions

    _app = widgets.QApplication.instance() or widgets.QApplication([])
    services = build_services(AppConfig.for_testing(tmp_path))
    window = widgets.QWidget()
    actions = TaskActions(services, window)
    page = TaskWorkspacePage(services, actions, window)
    assert page.sort_filter.currentData() == "due"
    page.sort_filter.setCurrentIndex(page.sort_filter.findData("title"))
    page.sort_filter.activated.emit(page.sort_filter.currentIndex())
    assert TaskWorkspacePage(services, actions, window).sort_filter.currentData() == "title"
