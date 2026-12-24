"""Spotify Web API for the person's own app: sign in without a secret (PKCE) and requests.

Rules that shaped this, read in December 2026 at developer.spotify.com:
- The policy forbids AI agents and voice from controlling Spotify, so the agent must not be given this module.
- It also forbids computing statistics from what was played. Rankings and history are shown as Spotify sends them.
- What is shown needs a link to Spotify, and disconnecting must delete what was kept.
- The address of the sign in must be 127.0.0.1, never "localhost". Its port may change.
- A sign in lasts six months. After that the refresh answers `invalid_grant`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from taskfy import __version__
from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError

AUTHORIZE = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
PORT = 47815
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SCOPES = (
    "user-read-playback-state user-modify-playback-state user-read-currently-playing user-read-recently-played "
    "user-top-read playlist-read-private playlist-read-collaborative user-library-read user-library-modify"
)
SIGN_IN_AGAIN = "O acesso ao Spotify venceu ou foi retirado. Conecte de novo."
PAGE = (
    '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Taskfy</title>'
    '<body style="font:18px sans-serif;margin:4rem">{}</body></html>'
)


class NoDeviceError(TaskfyError):
    """No Spotify is open to play the sound."""


class SignedOutError(IntegrationUnavailableError):
    """The person has to sign in again."""


def _send(request: urllib.request.Request) -> tuple[int, dict, dict]:
    """Status, headers and body of the answer, for errors too."""
    request.add_header("User-Agent", f"Taskfy/{__version__}")
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            status, headers, body = answer.status, dict(answer.headers), answer.read(8_000_000)
    except urllib.error.HTTPError as exc:
        status, headers, body = exc.code, dict(exc.headers or {}), exc.read(1_000_000)
    except OSError as exc:
        raise ValidationError("Não foi possível falar com o Spotify. Confira a internet.") from exc
    try:
        data = json.loads(body) if body else {}
    except ValueError:
        data = {}  # Some player commands answer with a text that means nothing.
    return status, headers, data if isinstance(data, dict) else {"items": data}


def _ask_token(fields: dict[str, str]) -> dict:
    status, _headers, data = _send(urllib.request.Request(TOKEN, urlencode(fields).encode()))
    if status == 200 and data.get("access_token"):
        return data
    if data.get("error") == "invalid_grant":
        raise SignedOutError(SIGN_IN_AGAIN)
    if data.get("error") == "invalid_client":
        raise ValidationError("O Spotify não conhece este Client ID. Confira se copiou o código inteiro.")
    raise ValidationError(f"O Spotify não concluiu o acesso ({status}). Tente de novo.")


def _saved(answer: dict, before: dict | None = None) -> dict:
    return {
        "access": answer["access_token"],
        "refresh": answer.get("refresh_token") or (before or {}).get("refresh", ""),
        "expires": time.time() + int(answer.get("expires_in") or 3600) - 60,
    }


def sign_in(client_id: str, stopped: Callable[[], bool] = lambda: False, wait_seconds: int = 300) -> dict:
    """Open the browser and wait for the person to accept. The password is only typed on Spotify's site."""
    verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    answers: list[dict] = []

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parts = urlsplit(self.path)
            query = {name: values[0] for name, values in parse_qs(parts.query).items()}
            # Another page open in the browser could call this address too.
            valid = parts.path == "/callback" and secrets.compare_digest(
                query.get("state", "").encode(), state.encode()
            )
            if valid:
                answers.append(query)
            ready = "Pronto. Pode fechar esta aba e voltar ao Taskfy." if query.get("code") else "O acesso não foi aceito."
            body = PAGE.format(ready if valid else "Página não encontrada.").encode()
            self.send_response(200 if valid else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            """The address has the code of the sign in, which must not go to a log."""

    try:
        server = HTTPServer(("127.0.0.1", PORT), Callback)
    except OSError:
        server = HTTPServer(("127.0.0.1", 0), Callback)
    with server:
        server.timeout = 0.5
        redirect = f"http://127.0.0.1:{server.server_port}/callback"
        query = {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect,
            "state": state,
            "scope": SCOPES,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
        }
        webbrowser.open(f"{AUTHORIZE}?{urlencode(query)}")
        limit = time.monotonic() + wait_seconds
        while not answers:
            if stopped():
                raise ValidationError("A conexão foi cancelada.")
            if time.monotonic() > limit:
                raise ValidationError("O acesso não foi aceito a tempo. Tente de novo.")
            server.handle_request()
    if not answers[0].get("code"):
        raise ValidationError("O acesso não foi aceito no site do Spotify.")
    return _saved(
        _ask_token(
            {
                "grant_type": "authorization_code",
                "code": answers[0]["code"],
                "redirect_uri": redirect,
                "client_id": client_id,
                "code_verifier": verifier,
            }
        )
    )


class Client:
    """Requests with the access of the person, renewed when needed."""

    def __init__(self, client_id: str, tokens: dict, keep: Callable[[dict], None]):
        self.client_id = client_id
        self.tokens = tokens
        self._keep = keep
        self._lock = threading.Lock()
        self._wait_until = 0.0

    def _access(self, refused: str = "") -> str:
        with self._lock:
            if self.tokens["access"] == refused or time.time() >= self.tokens["expires"]:
                fields = {
                    "grant_type": "refresh_token",
                    "refresh_token": self.tokens["refresh"],
                    "client_id": self.client_id,
                }
                self.tokens = _saved(_ask_token(fields), self.tokens)
                self._keep(self.tokens)
            return self.tokens["access"]

    def call(self, method: str, path: str, query: dict | None = None, body: dict | None = None) -> dict:
        if (left := self._wait_until - time.monotonic()) > 0:
            raise ValidationError(f"O Spotify pediu para esperar {round(left) + 1} segundos.")
        query = {name: value for name, value in (query or {}).items() if value not in (None, "")}
        address = f"{API}{path}" + (f"?{urlencode(query)}" if query else "")
        access = self._access()
        for attempt in range(2):
            content = json.dumps(body).encode() if body is not None else None if method == "GET" else b""
            request = urllib.request.Request(address, content, method=method)
            request.add_unredirected_header("Authorization", f"Bearer {access}")
            if body is not None:
                request.add_header("Content-Type", "application/json")
            status, headers, data = _send(request)
            if status != 401 or attempt:
                break
            access = self._access(access)
        if status < 300:
            return data
        self._refuse(status, headers, data)
        raise AssertionError

    def _refuse(self, status: int, headers: dict, data: dict) -> None:
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        reason = error.get("reason", "")
        if status == 401:
            raise SignedOutError(SIGN_IN_AGAIN)
        if status == 429:
            waited = next((value for name, value in headers.items() if name.lower() == "retry-after"), "")
            seconds = int(waited) if waited.isdigit() else 60
            self._wait_until = time.monotonic() + seconds
            raise ValidationError(f"O Spotify pediu para esperar {seconds} segundos.")
        if status == 404 and (reason == "NO_ACTIVE_DEVICE" or "device" in str(error.get("message", "")).lower()):
            raise NoDeviceError("Nenhum Spotify está aberto para tocar.")
        if reason == "PREMIUM_REQUIRED":
            raise ValidationError("O Spotify só aceita este controle em contas Premium.")
        if status == 403:
            raise ValidationError("O Spotify não permite esta ação agora.")
        raise ValidationError(f"O Spotify respondeu com um erro ({status}). Tente de novo.")
