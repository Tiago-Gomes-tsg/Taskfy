"""Small HTTP client for catalogs. It only opens http and https addresses."""

from __future__ import annotations

import base64
import http.client
import ipaddress
import re
import socket
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote_to_bytes, urlsplit

from taskfy import __version__
from taskfy.core.errors import ValidationError

TIMEOUT_SECONDS = 15
MAX_FEED_BYTES = 10 * 1024 * 1024
MAX_IMAGE_BYTES = 60 * 1024 * 1024
MAX_BOOK_BYTES = 2 * 1024 * 1024 * 1024
CHUNK = 256 * 1024


@dataclass(frozen=True)
class Login:
    """A password, and the only server that may receive it."""

    url: str
    username: str
    password: str

    def header_for(self, url: str) -> str:
        ours, other = urlsplit(self.url), urlsplit(url)
        same = (ours.scheme, ours.hostname, _port(ours)) == (other.scheme, other.hostname, _port(other))
        upgraded = (ours.scheme, other.scheme) == ("http", "https") and ours.hostname == other.hostname
        if not (same or upgraded):
            return ""
        pair = f"{self.username}:{self.password}".encode()
        return "Basic " + base64.b64encode(pair).decode("ascii")


def _port(parts) -> int:
    return parts.port or (443 if parts.scheme == "https" else 80)


class _Guard:
    """Which computers an address may lead to.

    A site of the internet can send Taskfy to any address, also with a redirect or a name that points to the home
    network. Only the computer that the person typed may be a private one.
    """

    def __init__(self, home: str):
        # A proxy is a choice of the owner of the computer.
        self.ours = {_host(home), *(_host(url if "://" in url else f"//{url}") for url in urllib.request.getproxies().values())}

    def check(self, host: str, connection: socket.socket) -> None:
        if host.strip("[]").lower() in self.ours:
            return
        reached = ipaddress.ip_address(connection.getpeername()[0].split("%")[0])
        reached = getattr(reached, "ipv4_mapped", None) or reached
        if not reached.is_global:
            connection.close()
            raise ValidationError("O site apontou para um endereço da sua rede, e o Taskfy não abriu.")


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _guarded(guard: _Guard) -> list[urllib.request.BaseHandler]:
    """The address is looked at after connecting and before anything is sent, so the name cannot change in between."""

    class Open(http.client.HTTPConnection):
        def connect(self) -> None:
            super().connect()
            guard.check(self.host, self.sock)

    class Closed(http.client.HTTPSConnection, Open):
        pass

    class Http(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(Open, req)

    class Https(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Closed, req)

    return [Http(), Https()]


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, login: Login | None):
        self.login = login

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check(newurl)
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        # The password is an unredirected header, so it is added again only for its own server.
        if request and self.login and (value := self.login.header_for(newurl)):
            request.add_unredirected_header("Authorization", value)
        return request


def get(
    url: str,
    login: Login | None = None,
    limit: int = MAX_FEED_BYTES,
    *,
    authorization: str = "",
    body: bytes | None = None,
    home: str = "",
) -> tuple[bytes, str]:
    """The content of an address, and the address it came from after redirects.

    `home` is the address that the person chose, when this one came from its answers. Without it, it is this one.

    With a `body`, JSON is sent. `authorization` is not repeated when the server redirects.
    """
    if url.startswith("data:"):
        return _data_url(url), url
    with _open(url, login, authorization, body, home) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValidationError("A resposta do repositório é grande demais.")
        return data, response.geturl()


def download(
    url: str,
    target: Path,
    login: Login | None = None,
    progress: Callable[[int], object] | None = None,
    *,
    home: str = "",
    resume: bool = False,
) -> None:
    """Save an address to a file. `progress` receives the percentage, when the server tells the size.

    With `resume`, what the file already has is kept, if the server can send only the rest.
    """
    size = target.stat().st_size if resume and target.exists() else 0
    with _open(url, login, home=home, start=size) as response:
        if response.status != 206:
            size = 0
        _save(response, target, size, progress)


def _save(response: http.client.HTTPResponse, target: Path, size: int, progress: Callable[[int], object] | None) -> None:
    with target.open("ab" if size else "wb") as file:
        expected = response.headers.get("Content-Length", "")
        total = size + int(expected) if expected.isdecimal() else 0
        while chunk := response.read(CHUNK):
            size += len(chunk)
            if size > MAX_BOOK_BYTES:
                raise ValidationError("O arquivo é grande demais (limite de 2 GB).")
            file.write(chunk)
            if progress and total:
                progress(size * 100 // total)
    if expected.isdecimal() and total != size:
        raise ValidationError("O download foi interrompido. Tente de novo.")


@contextmanager
def _open(
    url: str, login: Login | None, authorization: str = "", body: bytes | None = None, home: str = "", start: int = 0
) -> Iterator[http.client.HTTPResponse]:
    _check(url)
    request = urllib.request.Request(
        quote(url, safe="%/:=&?~#+!$,;'@()*[]"), body, headers={"User-Agent": f"Taskfy/{__version__}"}
    )
    if body is not None:
        request.add_header("Content-Type", "application/json")
    if start:
        request.add_header("Range", f"bytes={start}-")
    if authorization:
        request.add_unredirected_header("Authorization", authorization)
    if login and (value := login.header_for(url)):
        request.add_unredirected_header("Authorization", value)
    try:
        opener = urllib.request.build_opener(_Redirects(login), *_guarded(_Guard(home or url)))
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            yield response
    except urllib.error.HTTPError as exc:
        raise ValidationError(_status_message(exc.code)) from exc
    except TimeoutError as exc:
        raise ValidationError("O site demorou demais para responder.") from exc
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError, ValueError) as exc:
        if isinstance(getattr(exc, "reason", None), TimeoutError):
            raise ValidationError("O site demorou demais para responder.") from exc
        raise ValidationError("Não foi possível conectar ao site. Confira o endereço e a internet.") from exc


def _check(url: str) -> None:
    try:
        parts = urlsplit(url)
        valid = parts.scheme in {"http", "https"} and bool(parts.hostname) and _port(parts) > 0
    except ValueError:
        valid = False
    if not valid:
        raise ValidationError("O endereço precisa começar com http:// ou https://.")


def _status_message(code: int) -> str:
    if code in {401, 403}:
        return "O site recusou o acesso. Confira o usuário e a senha."
    if code == 404:
        return "O site não encontrou esta página."
    if code == 429:
        return "O site pediu para esperar um pouco. Tente de novo em alguns minutos."
    return f"O site respondeu com um erro ({code})."


def _data_url(url: str) -> bytes:
    match = re.match(r"data:[^,]*?(;base64)?,", url)
    if not match or len(url) > MAX_FEED_BYTES:
        return b""
    content = unquote_to_bytes(url[match.end() :])
    try:
        return base64.b64decode(content) if match.group(1) else content
    except ValueError:
        return b""
