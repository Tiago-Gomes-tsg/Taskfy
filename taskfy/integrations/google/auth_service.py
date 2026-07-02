from __future__ import annotations

import json
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError
from taskfy.core.services.settings_service import SettingsService


class GoogleAuthService:
    SCOPES = [
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/gmail.send",
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    ]

    def __init__(self, settings: SettingsService, client_secret_path: Path | None):
        self.settings = settings
        self.client_secret_path = client_secret_path

    def status(self) -> str:
        return self.settings.get("google.status", "disconnected") or "disconnected"

    def is_connected(self) -> bool:
        return self.status() == "connected" and bool(self.settings.get_secret("google.token_json"))

    def connected_email(self) -> str | None:
        return self.settings.get("google.email")

    def connect(self) -> dict:
        if not self.client_secret_path or not self.client_secret_path.exists():
            raise IntegrationUnavailableError(
                "Configure TASKFY_GOOGLE_CLIENT_SECRET apontando para o OAuth Client desktop."
            )
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise IntegrationUnavailableError(
                "Instale google-auth-oauthlib e google-api-python-client."
            ) from exc

        flow = InstalledAppFlow.from_client_secrets_file(str(self.client_secret_path), self.SCOPES)
        credentials = flow.run_local_server(port=0)
        self.settings.set_secret("google.token_json", credentials.to_json())

        email = None
        display_name = None
        try:
            oauth2 = build("oauth2", "v2", credentials=credentials)
            user_info = oauth2.userinfo().get().execute()
            email = user_info.get("email")
            display_name = user_info.get("name")
        except Exception:
            pass

        self.settings.set("google.status", "connected")
        if email:
            self.settings.set("google.email", email)
        if display_name:
            self.settings.set("google.display_name", display_name)
        return {"email": email, "display_name": display_name, "status": "connected"}

    def disconnect(self) -> None:
        self.settings.delete_secret("google.token_json")
        self.settings.set("google.status", "disconnected")
        self.settings.set("google.email", "")

    def credentials(self):
        token_json = self.settings.get_secret("google.token_json")
        if not token_json:
            raise IntegrationUnavailableError("Google não está conectado.")
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
        except ImportError as exc:
            raise IntegrationUnavailableError("Bibliotecas Google não estão instaladas.") from exc

        credentials = Credentials.from_authorized_user_info(json.loads(token_json), self.SCOPES)
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            self.settings.set_secret("google.token_json", credentials.to_json())
        if not credentials.valid:
            self.settings.set("google.status", "error")
            raise IntegrationUnavailableError("Credenciais Google invalidas ou expiradas.")
        return credentials
