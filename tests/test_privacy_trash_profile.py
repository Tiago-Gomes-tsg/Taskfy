from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError, NotFoundError
from taskfy.core.time_utils import utc_now


def test_profile_photo_is_copied_to_unique_internal_file(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    source = tmp_path / "profile.png"
    image = QImage(256, 256, QImage.Format.Format_RGB32)
    image.fill(QColor("#ff79a8"))
    assert image.save(str(source))

    first = services.profile_service.update_profile(photo_source=source)
    second = services.profile_service.update_profile(photo_source=source)

    first_path = Path(first.photo_path or "")
    second_path = Path(second.photo_path or "")
    assert first_path.parent == services.config.profile_images_dir
    assert second_path.parent == services.config.profile_images_dir
    assert first_path != second_path
    assert first_path.exists()
    assert second_path.exists()


def test_profile_photo_can_be_removed(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    source = tmp_path / "profile.png"
    image = QImage(256, 256, QImage.Format.Format_RGB32)
    image.fill(QColor("#ff79a8"))
    assert image.save(str(source))

    profile = services.profile_service.update_profile(photo_source=source)
    stored = Path(profile.photo_path or "")
    assert stored.exists()

    updated = services.profile_service.remove_profile_photo()
    assert updated.photo_path is None
    assert not stored.exists()


def test_task_trash_permanent_delete(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    task = services.task_service.create_task({"title": "Descartar depois"})

    deleted = services.task_service.delete_task(task.id)
    assert deleted.deleted_at is not None
    assert [item.id for item in services.task_service.list_tasks(only_deleted=True)] == [task.id]

    services.task_service.permanently_delete_task(task.id)
    with pytest.raises(NotFoundError):
        services.task_service.get(task.id)


def test_offline_mode_blocks_optional_online_integrations(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    services.settings_service.set_bool("privacy.offline_mode", True)

    assert not services.google_calendar.available()
    assert not services.google_drive.available()
    assert not services.gmail.available()
    with pytest.raises(IntegrationUnavailableError):
        services.gemini.validate_key("not-a-real-gemini-key")
    with pytest.raises(IntegrationUnavailableError):
        services.google_auth.connect()


def test_deadline_notifications_are_not_duplicated(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    due_soon = (utc_now() + timedelta(minutes=5)).isoformat(timespec="seconds")
    task = services.task_service.create_task(
        {"title": "Entregar trabalho", "due_type": "datetime", "due_datetime": due_soon}
    )

    first_scan = services.notification_service.scan_deadlines()
    second_scan = services.notification_service.scan_deadlines()

    assert [(item.kind, item.task_id) for item in first_scan] == [("deadline", task.id)]
    assert second_scan == []
