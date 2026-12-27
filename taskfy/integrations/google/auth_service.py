from __future__ import annotations

import json
import shutil
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import urlencode

from taskfy import __version__
from taskfy.core.errors import (
    IntegrationUnavailableError,
    NotFoundError,
    SecretStorageError,
    ValidationError,
)
from taskfy.core.security import windows_lock
from taskfy.core.security.secrets import write_private
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.sign_in import ask_browser

AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
PROFILE = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
SCOPES = {
    "calendar": "https://www.googleapis.com/auth/calendar.events.owned",
    "mail": "https://www.googleapis.com/auth/gmail.metadata",
    "drive": "https://www.googleapis.com/auth/drive.file",
}
NAMES = {"calendar": "a Google Agenda", "mail": "o Gmail", "drive": "o Google Drive"}
APIS = {"calendar": "Google Calendar API", "mail": "Gmail API", "drive": "Google Drive API"}
KEPT = "google.tokens"
OLD = "google.token_json"  # Versions before 2.26 kept an access with more permissions here.
PORT = 47816
SIGN_IN_AGAIN = "O acesso ao Google venceu ou foi retirado. Conecte de novo."


class SignedOutError(IntegrationUnavailableError):
    """The person has to sign in again."""


def send(method: str, url: str, headers: dict[str, str], body: bytes | None = None) -> tuple[int, dict]:
    """Status and JSON of the answer, for errors too."""
    request = urllib.request.Request(url, body, {"User-Agent": f"Taskfy/{__version__}"}, method=method)
    for name, value in headers.items():
        request.add_unredirected_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            status, content = answer.status, answer.read(8_000_000)
    except urllib.error.HTTPError as exc:
        status, content = exc.code, exc.read(1_000_000)
    except OSError as exc:
        raise ValidationError("Não foi possível falar com o Google. Confira a internet.") from exc
    try:
        data = json.loads(content) if content else {}
    except ValueError:
        data = {}
    return status, data if isinstance(data, dict) else {}


class GoogleAuthService:
    def __init__(self, settings: SettingsService, client_secret_path: Path | None, secrets_dir: Path):
        self.settings = settings
        self.default_client_secret_path = client_secret_path
        self.secrets_dir = secrets_dir
        self._lock = threading.Lock()
        self._wait_until = 0.0

    # The person's app

    def client_secret_file(self) -> Path | None:
        configured = self.settings.get("google.client_secret_path")
        if configured and Path(configured).exists():
            return Path(configured)
        if self.default_client_secret_path and self.default_client_secret_path.exists():
            return self.default_client_secret_path
        return None

    def has_client_secret(self) -> bool:
        return self.client_secret_file() is not None

    def configure_client_secret(self, source: Path) -> Path:
        source = Path(source).expanduser()
        if not source.exists() or source.suffix.lower() != ".json":
            raise ValidationError("Selecione o arquivo JSON que o Google entregou.")
        self._read_client(source)
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        target = self.secrets_dir / "google-oauth-client.json"
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        self.settings.set("google.client_secret_path", str(target))
        return target

    @staticmethod
    def _read_client(path: Path) -> dict[str, str]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValidationError("Este arquivo não abriu. Baixe o JSON de novo no site do Google.") from exc
        client = data.get("installed") if isinstance(data, dict) else None
        if not isinstance(client, dict) or not client.get("client_id"):
            raise ValidationError("Este JSON não é de um cliente do tipo App para computador. Crie um desse tipo e baixe o JSON.")
        return {"client_id": str(client["client_id"]), "client_secret": str(client.get("client_secret") or "")}

    def client(self) -> dict[str, str] | None:
        """The registration of the app of the person. It opens no account without a sign in."""
        path = self.client_secret_file()
        return self._read_client(path) if path else None

    def keep_client(self, client_id: str, client_secret: str) -> None:
        target = self.secrets_dir / "google-oauth-client.json"
        write_private(target, json.dumps({"installed": {"client_id": client_id, "client_secret": client_secret}}).encode())
        self.settings.set("google.client_secret_path", str(target))

    def changed(self) -> None:
        """Something here changed, in this program or in the one that serves the agents. The summary looks again."""
        self.settings.set("google.changed", str(time.time()))

    # Account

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

    def _load(self) -> dict:
        try:
            kept = json.loads(windows_lock.unlock(self.settings.get_secret(KEPT) or "") or "{}")
        except (ValueError, SecretStorageError):
            return {}
        return kept if isinstance(kept, dict) else {}

    def _keep(self, tokens: dict) -> None:
        self.settings.set_secret(KEPT, windows_lock.lock(json.dumps(tokens)))
        self.settings.set("google.parts", " ".join(tokens["parts"]))

    def parts(self) -> list[str]:
        """What the person allowed. Kept apart from the access, so that the screens do not open the locked file."""
        return [part for part in (self.settings.get("google.parts") or "").split() if part in SCOPES]

    def can(self, part: str) -> bool:
        return part in self.parts()

    def is_connected(self) -> bool:
        return bool(self.parts())

    def connected_email(self) -> str | None:
        return self.settings.get("google.email") or None

    def connect(self, parts: Iterable[str] = ("calendar", "mail"), stopped: Callable[[], bool] = lambda: False) -> list[str]:
        """Opens the browser and waits, so it must run outside the interface. Gives the parts that were allowed."""
        self.ensure_online_allowed()
        path = self.client_secret_file()
        if not path:
            raise IntegrationUnavailableError("Escolha primeiro o arquivo JSON que o Google entregou.")
        wanted = [part for part in SCOPES if part in set(parts)]
        if not wanted:
            raise ValidationError("Escolha pelo menos uma parte do Google para conectar.")
        client = self._read_client(path)
        # Without asking for consent again, a second sign in would come without the lasting access.
        fields = {"client_id": client["client_id"], "scope": " ".join(SCOPES[part] for part in wanted)}
        answer, redirect, verifier = ask_browser(
            AUTHORIZE, fields | {"access_type": "offline", "prompt": "consent"}, PORT, stopped
        )
        if not answer.get("code"):
            raise ValidationError("O acesso não foi aceito no site do Google.")
        tokens = self._ask_token(
            client
            | {
                "grant_type": "authorization_code",
                "code": answer["code"],
                "redirect_uri": redirect,
                "code_verifier": verifier,
            }
        )
        granted = str(tokens.pop("scope")).split()
        allowed = [part for part in wanted if SCOPES[part] in granted]
        if not allowed:
            raise ValidationError("Nenhum acesso foi marcado na página do Google. Conecte de novo e marque as caixas.")
        if not tokens["refresh"]:
            raise ValidationError("O Google não entregou um acesso que dure. Tente conectar de novo.")
        # Changing the agenda without asking was said about the account of before.
        self.settings.set("google.free", "false")
        with self._lock:
            self._keep(tokens | {"parts": allowed})
            self.settings.delete_secret(OLD)
        self.settings.set("google.email", "")
        self.changed()
        self._learn_email(allowed)
        return allowed

    def _learn_email(self, allowed: list[str]) -> None:
        """Which account it is, without asking for one more access. Only shown to the person."""
        try:
            if "mail" in allowed:
                email = self.call("mail", "GET", PROFILE).get("emailAddress")
            elif "calendar" in allowed:
                email = self.call("calendar", "GET", CALENDAR, {"maxResults": 1, "fields": "summary"}).get("summary")
            else:
                return
        except (ValidationError, IntegrationUnavailableError, NotFoundError):
            return  # The first real use tells the problem.
        self.settings.set("google.email", str(email or ""))

    def disconnect(self) -> None:
        with self._lock:
            self._forget()
        self.settings.set("google.email", "")

    def _forget(self) -> None:
        self.settings.set("google.parts", "")
        self.settings.set("google.free", "false")
        self.settings.delete_secret(KEPT)
        self.settings.delete_secret(OLD)

    def _ask_token(self, fields: dict[str, str]) -> dict:
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        status, data = send("POST", TOKEN, headers, urlencode(fields).encode())
        if status == 200 and data.get("access_token"):
            return {
                "access": data["access_token"],
                "refresh": data.get("refresh_token") or fields.get("refresh_token", ""),
                "expires": time.time() + int(data.get("expires_in") or 3600) - 60,
                "scope": data.get("scope", ""),
            }
        if data.get("error") == "invalid_grant":
            raise SignedOutError(SIGN_IN_AGAIN)
        if data.get("error") in ("invalid_client", "unauthorized_client", "deleted_client"):
            raise ValidationError("O Google não conhece esta credencial. Baixe o JSON de novo e escolha o arquivo.")
        raise ValidationError(f"O Google não concluiu o acesso ({status}). Tente de novo.")

    def access(self, part: str, refused: str = "") -> str:
        """A key that is good now. One renewal at a time."""
        self.ensure_online_allowed()
        with self._lock:
            tokens = self._load()
            if not tokens.get("refresh") or part not in tokens.get("parts", []):
                if not tokens:
                    self._forget()
                raise SignedOutError(f"Conecte {NAMES[part]} em Agenda e e-mails.")
            if tokens["access"] == refused or time.time() >= tokens["expires"]:
                path = self.client_secret_file()
                if not path:
                    raise SignedOutError("O arquivo JSON do Google não está mais neste computador. Escolha de novo.")
                try:
                    fresh = self._ask_token(
                        self._read_client(path) | {"grant_type": "refresh_token", "refresh_token": tokens["refresh"]}
                    )
                except SignedOutError:
                    self._forget()
                    raise
                fresh.pop("scope")
                # The tools of an agent run in another process. The person may have disconnected while this one waited.
                if self._load().get("refresh") != tokens["refresh"]:
                    raise SignedOutError(SIGN_IN_AGAIN)
                tokens |= fresh
                self._keep(tokens)
            return tokens["access"]

    def call(self, part: str, method: str, url: str, query: dict | None = None, body: dict | None = None) -> dict:
        if (left := self._wait_until - time.monotonic()) > 0:
            raise ValidationError(f"O Google pediu para esperar {round(left) + 1} segundos.")
        address = f"{url}?{urlencode(query, doseq=True)}" if query else url
        content = json.dumps(body).encode() if body is not None else None
        key = self.access(part)
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {key}"}
            if content is not None:
                headers["Content-Type"] = "application/json"
            status, data = send(method, address, headers, content)
            if status != 401 or attempt:
                break
            key = self.access(part, key)
        if status < 300:
            return data
        raise self._problem(part, status, data)

    def _problem(self, part: str, status: int, data: dict) -> Exception:
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        reasons = {str(item.get("reason")) for item in (error.get("errors") or []) + (error.get("details") or []) if isinstance(item, dict)}
        if status == 401:
            return SignedOutError(SIGN_IN_AGAIN)
        if reasons & {"accessNotConfigured", "SERVICE_DISABLED"}:
            return ValidationError(f"Ative a {APIS[part]} no seu projeto do Google, espere uns minutos e tente de novo.")
        if status == 429 or reasons & {"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED"}:
            self._wait_until = time.monotonic() + 60
            return ValidationError("O Google pediu para esperar um minuto.")
        if status in (404, 410):
            return NotFoundError("O Google não encontrou este item. Ele pode ter sido apagado.")
        if status == 403:
            return IntegrationUnavailableError(f"O Google não deixou usar {NAMES[part]}. Conecte de novo e marque esta caixa.")
        return ValidationError(f"O Google respondeu com um erro ({status}). Tente de novo.")
