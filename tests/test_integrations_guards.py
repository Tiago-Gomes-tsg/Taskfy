from __future__ import annotations

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError


def test_google_features_are_guarded_without_login(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    task = services.task_service.create_task({"title": "Google guard"})

    assert not services.google_auth.is_connected()
    with pytest.raises(IntegrationUnavailableError):
        services.google_calendar.sync_task(task.id)
    with pytest.raises(IntegrationUnavailableError):
        services.google_drive.upload_backup(tmp_path / "missing.zip")


def test_gemini_is_optional_without_key(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))

    assert services.gemini.status() == "not_configured"
    with pytest.raises(IntegrationUnavailableError):
        services.gemini.ask("resumo")
