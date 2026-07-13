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


def test_google_oauth_client_json_is_imported_locally(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    source = tmp_path / "client_secret.json"
    source.write_text(
        """
        {
          "installed": {
            "client_id": "local-client.apps.googleusercontent.com",
            "project_id": "taskfy-local",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token"
          }
        }
        """,
        encoding="utf-8",
    )

    target = services.google_auth.configure_client_secret(source)

    assert target.parent == services.config.secrets_dir
    assert target.exists()
    assert services.google_auth.has_client_secret()


def test_gemini_is_optional_without_key(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))

    assert services.gemini.status() == "not_configured"
    with pytest.raises(IntegrationUnavailableError):
        services.gemini.ask("resumo")
