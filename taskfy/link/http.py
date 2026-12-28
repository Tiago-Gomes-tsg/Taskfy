"""HTTPS between devices, using only the standard library.

Each device has its own certificate. Nobody signs it: the other side compares its fingerprint
with the one learned when the two were paired.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from taskfy.core.errors import TaskfyError
from taskfy.link.errors import LinkError, UnreachableError
from taskfy.link.identity import Identity, fingerprint_of

logger = logging.getLogger(__name__)

MAX_BODY = 32 * 1024 * 1024
MAX_REPLY = 64 * 1024 * 1024  # Read at once. Files are read in pieces.
READ_SECONDS = 120
CHUNK = 256 * 1024
MOST_CONNECTIONS = 48
# Who has not proved to be of the group yet. Without these limits, one device of the network could hold every place.
MOST_STRANGERS = 24
MOST_STRANGERS_EACH = 12
STRANGER_SECONDS = 20
KNOWN_ADDRESSES = 64


@dataclass
class Request:
    method: str
    path: str
    params: dict[str, str]
    query: dict[str, str]
    headers: http.client.HTTPMessage
    body: bytes = b""
    device_id: str = ""  # Empty only on public routes.
    address: str = ""

    def json(self) -> dict:
        try:
            data = json.loads(self.body or b"{}")
        except (ValueError, RecursionError) as exc:
            raise LinkError("Pedido inválido.") from exc
        if not isinstance(data, dict):
            raise LinkError("Pedido inválido.")
        return data


@dataclass
class FileReply:
    path: Path
    content_type: str = "application/octet-stream"


@dataclass
class StreamReply:
    """Reply sent piece by piece, for text that is still being produced."""

    chunks: Iterable[bytes]
    content_type: str = "application/x-ndjson"


Handler = Callable[[Request], "dict | FileReply | StreamReply"]


@dataclass
class Routes:
    """Addresses this device answers. Everything asks for a paired device unless `public`."""

    _routes: list[tuple[str, re.Pattern, Handler, bool]] = field(default_factory=list)

    def add(self, method: str, pattern: str, handler: Handler, *, public: bool = False) -> None:
        parts = re.split(r"<(\w+)>", pattern)
        regex = "".join(
            f"(?P<{part}>[^/]+)" if index % 2 else re.escape(part)
            for index, part in enumerate(parts)
        )
        self._routes.append((method, re.compile(regex), handler, public))

    def find(self, method: str, path: str) -> tuple[Handler, dict[str, str], bool] | None:
        for known, regex, handler, public in self._routes:
            if known == method and (match := regex.fullmatch(path)):
                return handler, {k: unquote(v) for k, v in match.groupdict().items()}, public
        return None


def _cut(connection: socket.socket) -> None:
    with suppress(OSError):
        # The thread that reads it wakes up and closes it.
        socket.socket.shutdown(connection, socket.SHUT_RDWR)


class _Guests:
    """The open connections, and which of them have not proved to be of the group."""

    def __init__(self):
        self._lock = threading.Lock()
        self._open: set[tuple] = set()
        self._strangers: dict[tuple, float] = {}  # Since when each one owes a whole request.
        self._sockets: dict[tuple, socket.socket] = {}
        self._devices: dict[tuple, str] = {}
        self.closed = False
        self._known: dict[str, None] = {}  # Addresses of who already proved it, the latest last.

    def enter(self, client: tuple) -> bool:
        with self._lock:
            if self.closed:
                return False
            address = client[0]
            each = sum(other[0] == address for other in self._strangers)
            if address not in self._known and (
                each >= MOST_STRANGERS_EACH or len(self._strangers) >= MOST_STRANGERS
            ):
                return False
            if len(self._open) >= MOST_CONNECTIONS and not self._make_room(address):
                return False
            self._open.add(client)
            self._strangers[client] = time.monotonic()
            return True

    def _make_room(self, address: str) -> bool:
        """A device of the group takes the place of who has waited the longest without proving anything."""
        if address not in self._known:
            return False
        oldest = next((client for client in self._strangers if client in self._sockets), None)
        if oldest is None:
            return False
        del self._strangers[oldest]
        self._open.discard(oldest)
        _cut(self._sockets.pop(oldest))
        return True

    def follow(self, client: tuple, connection: socket.socket) -> None:
        with self._lock:
            self._sockets[client] = connection

    def trust(self, client: tuple, device_id: str = "") -> None:
        with self._lock:
            self._strangers.pop(client, None)
            self._devices[client] = device_id
        self.expect([client[0]])

    def expect(self, addresses: list[str]) -> None:
        """Where the devices of the group are, which strangers cannot keep out."""
        with self._lock:
            for address in addresses:
                self._known.pop(address, None)
                self._known[address] = None
            while len(self._known) > KNOWN_ADDRESSES:
                del self._known[next(iter(self._known))]

    def answered(self, client: tuple) -> None:
        """A stranger that asks to enter keeps the connection while it finishes its requests."""
        with self._lock:
            if client in self._strangers:
                self._strangers[client] = time.monotonic()

    def leave(self, client: tuple) -> None:
        with self._lock:
            self._open.discard(client)
            self._strangers.pop(client, None)
            self._sockets.pop(client, None)
            self._devices.pop(client, None)

    def cut(self, device_id: str) -> None:
        """End the open connections of a device that left the group."""
        with self._lock:
            open_now = [
                self._sockets[client]
                for client, known in self._devices.items()
                if known == device_id and client in self._sockets
            ]
        for connection in open_now:
            _cut(connection)

    def close(self) -> None:
        with self._lock:
            self.closed = True
            open_now = list(self._sockets.values())
        for connection in open_now:
            _cut(connection)

    def send_away_the_slow(self) -> None:
        limit = time.monotonic() - STRANGER_SECONDS
        with self._lock:
            slow = [
                self._sockets[client]
                for client, since in self._strangers.items()
                if since < limit and client in self._sockets
            ]
        for connection in slow:
            _cut(connection)


class LinkServer:
    def __init__(
        self,
        identity: Identity,
        routes: Routes,
        authorize: Callable[[str, str], bool],
        ports: Iterable[int],
        host: str = "0.0.0.0",
    ):
        """It takes the first of `ports` that is free, or any other one."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(identity.cert_path, identity.key_path, identity.key_password)

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = False
            guests = _Guests()

            def process_request(self, request, client_address):
                if not self.guests.enter(client_address):
                    self.shutdown_request(request)
                    return
                super().process_request(request, client_address)

            def process_request_thread(self, request, client_address):
                # The handshake runs here, so a silent client holds its own thread only.
                try:
                    request.settimeout(30)
                    secure = context.wrap_socket(
                        request, server_side=True, do_handshake_on_connect=False
                    )
                except (OSError, ValueError):
                    self.shutdown_request(request)
                    self.guests.leave(client_address)
                    return
                self.guests.follow(client_address, secure)
                try:
                    secure.do_handshake()
                    super().process_request_thread(secure, client_address)
                except (OSError, ValueError):
                    secure.close()
                finally:
                    self.guests.leave(client_address)

            def service_actions(self):
                self.guests.send_away_the_slow()

            def handle_error(self, request, client_address):
                logger.debug("Conexão encerrada por %s", client_address, exc_info=True)

        handler = type(
            "BoundHandler", (_Handler,), {"routes": routes, "authorize": staticmethod(authorize)}
        )
        for port in ports:
            with suppress(OSError):
                self._server = Server((host, port), handler)
                break
        else:
            self._server = Server((host, 0), handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(0.05,), name="taskfy-link", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def expect(self, addresses: list[str]) -> None:
        self._server.guests.expect(addresses)

    def cut(self, device_id: str) -> None:
        self._server.guests.cut(device_id)

    def stop(self) -> None:
        self._server.guests.closed = True
        self._server.shutdown()
        self._server.server_close()
        self._server.guests.close()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Taskfy"
    sys_version = ""
    # On a connection that stays open, small answers would wait 40 ms for the other side.
    disable_nagle_algorithm = True
    routes: Routes
    authorize: Callable[[str, str], bool]

    def do_GET(self) -> None:  # noqa: N802
        self._answer()

    def do_POST(self) -> None:  # noqa: N802
        self._answer()

    def do_DELETE(self) -> None:  # noqa: N802
        self._answer()

    def log_message(self, *_args) -> None:
        pass

    def _answer(self) -> None:
        self._started = False
        try:
            self._dispatch()
            self.server.guests.answered(self.client_address)
        except LinkError as exc:
            self._fail(exc.status, str(exc))
        except TaskfyError as exc:
            self._fail(400, str(exc))
        except (ConnectionError, TimeoutError, ssl.SSLError):
            self.close_connection = True
        except Exception:
            logger.exception("Falha ao atender %s", urlsplit(self.path).path)
            self._fail(500, "O outro aparelho encontrou uma falha.")

    def _fail(self, status: int, message: str) -> None:
        self.close_connection = True
        if not self._started:
            with suppress(OSError):
                self._send_json(status, {"error": message})

    def _dispatch(self) -> None:
        if self.server.guests.closed:
            raise LinkError("A conexão foi desligada neste computador.", 503)
        url = urlsplit(self.path)
        found = self.routes.find(self.command, url.path)
        device_id = self.headers.get("X-Taskfy-Device", "")
        scheme, _space, token = self.headers.get("Authorization", "").partition(" ")
        trusted = scheme == "Bearer" and self.authorize(device_id, token)
        if trusted:
            self.server.guests.trust(self.client_address, device_id)
        # Strangers get the same answer for every address, known or not.
        if not trusted and not (found and found[2]):
            raise LinkError("Este aparelho não está autorizado.", 401)
        if not found:
            raise LinkError(
                "Endereço desconhecido. O outro Taskfy pode estar em outra versão.", 404
            )
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise LinkError("Pedido inválido.") from exc
        if not 0 <= length <= (MAX_BODY if trusted else 16 * 1024):
            raise LinkError("Pedido grande demais.", 413)
        handler, params, _public = found
        body = self.rfile.read(length) if length else b""
        # The body can take long to arrive, and the device may have been removed while it did.
        if body and trusted and (self.server.guests.closed or not self.authorize(device_id, token)):
            raise LinkError("Este aparelho não está autorizado.", 401)
        request = Request(
            self.command,
            url.path,
            params,
            dict(parse_qsl(url.query)),
            self.headers,
            body,
            device_id if trusted else "",
            self.client_address[0],
        )
        reply = handler(request)
        if isinstance(reply, FileReply):
            self._send_file(reply)
        elif isinstance(reply, StreamReply):
            self._send_stream(reply)
        else:
            self._send_json(200, reply)

    def _head(self, status: int, headers: dict[str, object]) -> None:
        self._started = True
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, str(value))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self._head(
            status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": len(body)}
        )
        self.wfile.write(body)

    def _send_stream(self, reply: StreamReply) -> None:
        self._head(200, {"Content-Type": reply.content_type, "Transfer-Encoding": "chunked"})
        for chunk in reply.chunks:
            if chunk:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")

    def _send_file(self, reply: FileReply) -> None:
        try:
            file = reply.path.open("rb")
        except OSError as exc:
            raise LinkError("O arquivo não está mais neste aparelho.", 404) from exc
        with file:
            size = file.seek(0, 2)
            headers: dict[str, object] = {
                "Content-Type": reply.content_type,
                "Accept-Ranges": "bytes",
            }
            wanted = self.headers.get("Range")
            span = parse_range(wanted, size) if wanted else (0, size)
            if span is None:
                self._head(416, {"Content-Range": f"bytes */{size}", "Content-Length": 0})
                return
            start, end = span
            if wanted:
                headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
            headers["Content-Length"] = end - start
            self._head(206 if wanted else 200, headers)
            file.seek(start)
            left = end - start
            while left:
                chunk = file.read(min(CHUNK, left))
                if not chunk:
                    self.close_connection = True
                    return
                self.wfile.write(chunk)
                left -= len(chunk)


def parse_range(value: str, size: int) -> tuple[int, int] | None:
    """Start and end (exclusive) of a single byte range, or None when it cannot be served."""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value.strip())
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        start, end = max(0, size - int(last)), size
    else:
        start, end = int(first), min(size, int(last) + 1) if last else size
    return (start, end) if start < end else None


def read_all(raw: http.client.HTTPResponse) -> bytes:
    """A whole reply, unless it is too big or too slow."""
    parts, size, until = [], 0, time.monotonic() + READ_SECONDS
    while part := raw.read1(CHUNK):
        parts.append(part)
        size += len(part)
        if size > MAX_REPLY:
            raise LinkError("O outro aparelho enviou uma resposta grande demais.")
        if time.monotonic() > until:
            raise UnreachableError("O outro aparelho está demorando demais para responder.")
    raw.read()  # Tells the connection that the reply ended, so it can be used again.
    return b"".join(parts)


class Response:
    """Open reply of another device. Close it, or use it in a `with`."""

    def __init__(
        self, connection: http.client.HTTPSConnection, raw: http.client.HTTPResponse, sent: dict[str, str] | None = None
    ):
        self._connection = connection
        self._sent = sent or {}
        self._raw = raw
        self.status = raw.status
        self.headers = raw.headers

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def close(self) -> None:
        self._connection.close()

    def cut(self) -> None:
        """End it from another thread, waking up the one that is reading."""
        if connection := self._connection.sock:
            _cut(connection)

    def keep(self) -> tuple[http.client.HTTPSConnection, dict[str, str]]:
        """The connection and what identified this device in it, for other requests. See `line.py`."""
        # By itself it would connect again without looking at the certificate.
        self._connection.auto_open = 0
        return self._connection, self._sent

    def read(self, size: int | None = None) -> bytes:
        try:
            return self._raw.read(size) if size is not None else read_all(self._raw)
        except (OSError, http.client.HTTPException) as exc:
            raise UnreachableError("A conexão com o outro aparelho caiu.") from exc

    def lines(self) -> Iterator[bytes]:
        try:
            yield from self._raw
        except (OSError, http.client.HTTPException) as exc:
            raise UnreachableError("A conexão com o outro aparelho caiu.") from exc


def _connect(address: str, port: int, timeout: float) -> tuple[http.client.HTTPSConnection, str]:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # The caller compares the fingerprint.
    connection = http.client.HTTPSConnection(address, port, timeout=timeout, context=context)
    try:
        connection.connect()
        return connection, fingerprint_of(connection.sock.getpeercert(binary_form=True))
    except (OSError, http.client.HTTPException) as exc:
        connection.close()
        raise UnreachableError() from exc


def see_certificate(address: str, port: int, timeout: float = 5) -> str:
    """Fingerprint of whoever answers. Pairing proves later that it is the right device."""
    connection, seen = _connect(address, port, timeout)
    connection.close()
    return seen


def open_request(
    address: str,
    port: int,
    fingerprint: str,
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    connect_timeout: float = 4,
    timeout: float = 60,
) -> Response:
    """Send a request. Nothing is sent before the certificate matches `fingerprint`."""
    connection, seen = _connect(address, port, connect_timeout)
    if seen != fingerprint:
        connection.close()
        raise UnreachableError("Outro aparelho respondeu neste endereço.")
    # The limit of the socket starts again at each byte, so a device could hold this for hours.
    limit = threading.Timer(timeout * 2, _cut, [connection.sock])
    limit.daemon = True
    limit.start()
    try:
        connection.sock.settimeout(timeout)
        connection.request(method, path, body=body, headers=headers or {})
        response = Response(connection, connection.getresponse(), headers)
    except (OSError, http.client.HTTPException) as exc:
        connection.close()
        raise UnreachableError() from exc
    finally:
        limit.cancel()
    if response.status >= 400:
        with response:
            try:
                message = json.loads(response.read(64 * 1024))["error"]
            except (ValueError, KeyError, TypeError, LinkError):
                message = "O outro aparelho recusou o pedido."
        raise LinkError(str(message), response.status)
    return response
