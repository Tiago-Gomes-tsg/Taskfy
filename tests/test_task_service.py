from __future__ import annotations

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError


def test_task_crud_lifecycle(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    category = services.category_service.list_categories()[0]
    priority = services.priority_service.list_priorities()[0]

    task = services.task_service.create_task(
        {
            "title": "Preparar proposta",
            "description": "Escrever escopo e enviar ao cliente.",
            "category_id": category.id,
            "priority_id": priority.id,
            "estimated_minutes": 50,
            "timer_enabled": True,
        }
    )

    assert task.id > 0
    assert task.status == "todo"
    assert services.task_service.get(task.id).title == "Preparar proposta"

    updated = services.task_service.update_task(task.id, {"title": "Preparar proposta final"})
    assert updated.title == "Preparar proposta final"

    completed = services.task_service.complete_task(task.id)
    assert completed.status == "done"
    assert completed.completed_at is not None

    archived = services.task_service.archive_task(task.id)
    assert archived.status == "archived"
    assert archived.archived_at is not None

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
