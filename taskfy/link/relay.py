from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote

from taskfy.link.errors import LinkError
from taskfy.link.http import CHUNK, Response

logger = logging.getLogger(__name__)

PASSED_ON = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")
PDF = "application/pdf"


def _shown_as(kind: str) -> str:
    """A page saved on another device must not run as a page of this computer. Only what cannot run keeps its kind."""
    kind = kind.partition(";")[0].strip().lower()
    if kind == PDF or (kind.startswith(("image/", "audio/", "video/")) and not kind.endswith("xml")):
        return kind
    return "text/plain; charset=utf-8" if kind.startswith("text/") or "xml" in kind else "application/octet-stream"


class Relay:
    """Lets the player and the browser of this computer read files that are on other devices.

    They cannot check the certificate of the other device, so they talk to an address of this
    computer. It listens only on 127.0.0.1, and the address has a random part.
    """

    def __init__(self, open_remote: Callable[[str, dict[str, str]], Response]):
        self._open_remote = open_remote
        self._server: ThreadingHTTPServer | None = None
        self._lock = threading.Lock()
        self._secret = secrets.token_urlsafe(24)

    def url(self, sha256: str, name: str) -> str:
        with self._lock:
            if not self._server:
                handler = type(
                    "BoundRelay",
                    (_RelayHandler,),
                    {"open_remote": staticmethod(self._open_remote), "secret": self._secret},
                )
                self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
                self._server.daemon_threads = True
                threading.Thread(
                    target=self._server.serve_forever,
                    args=(0.05,),
                    name="taskfy-relay",
                    daemon=True,
                ).start()
            port = self._server.server_address[1]
        return f"http://127.0.0.1:{port}/{self._secret}/{sha256}/{quote(name)}"

    def stop(self) -> None:
        with self._lock:
            if self._server:
                self._server.shutdown()
                self._server.server_close()
                self._server = None


class _RelayHandler(BaseHTTPRequestHandler):
    open_remote: Callable[[str, dict[str, str]], Response]
    secret: str

    def log_message(self, *_args) -> None:
        pass

    def do_HEAD(self) -> None:  # noqa: N802
        self._pass_on(with_body=False)

    def do_GET(self) -> None:  # noqa: N802
        self._pass_on(with_body=True)

    def _pass_on(self, *, with_body: bool) -> None:
        parts = unquote(self.path).split("/")
        if len(parts) != 4 or not secrets.compare_digest(parts[1].encode(), self.secret.encode()):
            self.send_error(404)
            return
        wanted = self.headers.get("Range")
        try:
            response = self.open_remote(parts[2], {"Range": wanted} if wanted else {})
        except LinkError as exc:
            self.send_error(404 if exc.status == 404 else 502)
            return
        try:
            with response:
                self.send_response(response.status)
                for name in PASSED_ON:
                    if value := response.headers.get(name):
                        if name == "Content-Type":
                            value = _shown_as(value)
                        self.send_header(name, value)
                self.send_header("X-Content-Type-Options", "nosniff")
                if _shown_as(response.headers.get("Content-Type") or "") != PDF:  # The reader of the browser needs it off.
                    self.send_header("Content-Security-Policy", "sandbox")
                self.end_headers()
                while with_body and (chunk := response.read(CHUNK)):
                    self.wfile.write(chunk)
        except (OSError, LinkError):
            logger.debug("A leitura à distância foi interrompida", exc_info=True)
