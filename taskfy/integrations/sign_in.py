"""Waits for the browser to come back from a site where the person signed in. Only this computer reaches the address."""

from __future__ import annotations

import base64
import hashlib
import secrets
import sys
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from taskfy.core.errors import ValidationError

PAGE = (
    '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Taskfy</title>'
    '<body style="font:18px sans-serif;margin:4rem">{}</body></html>'
)


class _Server(ThreadingHTTPServer):
    """One thread for each visit, so that a silent one does not keep the browser of the person waiting."""

    daemon_threads = True
    # On Windows, reusing the address would let another program share the port.
    allow_reuse_address = not sys.platform.startswith("win")


def ask_browser(
    site: str, fields: dict[str, str], port: int, stopped: Callable[[], bool] = lambda: False, wait_seconds: int = 300
) -> tuple[dict[str, str], str, str]:
    """Open `site` and wait. Gives what the site answered, the address it came back to, and the PKCE verifier."""
    verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    answers: list[dict] = []

    class Callback(BaseHTTPRequestHandler):
        timeout = 5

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
        server = _Server(("127.0.0.1", port), Callback)
    except OSError:
        server = _Server(("127.0.0.1", 0), Callback)
    with server:
        server.timeout = 0.5
        redirect = f"http://127.0.0.1:{server.server_port}/callback"
        query = {
            "response_type": "code",
            "redirect_uri": redirect,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
        }
        webbrowser.open(f"{site}?{urlencode(fields | query)}")
        limit = time.monotonic() + wait_seconds
        while not answers:
            if stopped():
                raise ValidationError("A conexão foi cancelada.")
            if time.monotonic() > limit:
                raise ValidationError("O acesso não foi aceito a tempo. Tente de novo.")
            server.handle_request()
    return answers[0], redirect, verifier
