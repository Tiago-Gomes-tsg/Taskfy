from __future__ import annotations

import json
import shutil
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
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

    def __init__(self, settings: SettingsService, client_secret_path: Path | None, secrets_dir: Path):
        self.settings = settings
        self.default_client_secret_path = client_secret_path
        self.secrets_dir = secrets_dir

    def status(self) -> str:
        return self.settings.get("google.status", "disconnected") or "disconnected"

    def is_connected(self) -> bool:
        return self.status() == "connected" and bool(self.settings.get_secret("google.token_json"))

    def connected_email(self) -> str | None:
        return self.settings.get("google.email")

    def client_secret_file(self) -> Path | None:
        configured = self.settings.get("google.client_secret_path")
        if configured and Path(configured).exists():
            return Path(configured)
        if self.default_client_secret_path and self.default_client_secret_path.exists():
            return self.default_client_secret_path
        return None

    def has_client_secret(self) -> bool:
        return self.client_secret_file() is not None

    def client_secret_label(self) -> str:
        path = self.client_secret_file()
        return str(path) if path else "Nenhum OAuth Client JSON importado."

    def configure_client_secret(self, source: Path) -> Path:
        source = Path(source).expanduser()
        if not source.exists() or source.suffix.lower() != ".json":
            raise ValidationError("Selecione um arquivo JSON de OAuth Client do Google.")
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError("OAuth Client JSON inválido.") from exc
        client = data.get("installed") or data.get("web")
        if not isinstance(client, dict) or not client.get("client_id"):
            raise ValidationError("JSON não parece ser um OAuth Client do Google.")
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        target = self.secrets_dir / "google-oauth-client.json"
        shutil.copy2(source, target)
        self.settings.set("google.client_secret_path", str(target))
        if self.status() == "error":
            self.settings.set("google.status", "disconnected")
        return target

    def ensure_online_allowed(self) -> None:
        if self.settings.get_bool("privacy.offline_mode", False):
            raise IntegrationUnavailableError("Modo totalmente offline ativado.")
        if self.settings.get_bool("privacy.block_external", False):
            raise IntegrationUnavailableError("Conexões externas opcionais estão bloqueadas.")

    def online_allowed(self) -> bool:
        try:
            self.ensure_online_allowed()
        except IntegrationUnavailableError:
            return False
        return True

    def connect(self) -> dict:
        self.ensure_online_allowed()
        client_secret_path = self.client_secret_file()
        if not client_secret_path:
            raise IntegrationUnavailableError(
                "Importe seu OAuth Client JSON do Google antes de conectar."
            )
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise IntegrationUnavailableError(
                "Instale google-auth-oauthlib e google-api-python-client."
            ) from exc

        flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path), self.SCOPES)
        credentials = flow.run_local_server(
            port=0,
            authorization_prompt_message="Autorização Google aberta no navegador.",
            success_message="Autorização concluída. Pode fechar esta aba e voltar ao Taskfy.",
            open_browser=True,
            timeout_seconds=300,
        )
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
        self.ensure_online_allowed()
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
