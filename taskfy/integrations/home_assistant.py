"""Home Assistant, through its REST API: developers.home-assistant.io/docs/api/rest."""

from __future__ import annotations

import ipaddress
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError

LOCAL_NAMES = (".local", ".lan", ".home", ".home.arpa", ".internal")


class HomeAwayError(IntegrationUnavailableError):
    """Home Assistant did not answer."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following one would hand the token to another address."""

    def redirect_request(self, *_args):
        return None


# Without a proxy: the address is of the house.
_opener = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


def is_local(address: str) -> bool:
    host = (urlsplit(address).hostname or "").lower()
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return "." not in host or host.endswith(LOCAL_NAMES)


def clean_address(text: str) -> str:
    text = text.strip().rstrip("/")
    if text and "://" not in text:
        text = f"http://{text}"
    try:
        parts = urlsplit(text)
        parts.port  # noqa: B018  It complains when the port is not a number.
        valid = parts.scheme in ("http", "https") and parts.hostname and not (parts.username or parts.query or parts.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise ValidationError("Escreva o endereço do Home Assistant, como http://homeassistant.local:8123.")
    if parts.scheme == "http" and not is_local(text):
        raise ValidationError("Fora da sua rede, o endereço precisa começar com https, para o token não ir aberto.")
    return f"{parts.scheme}://{parts.netloc}{parts.path}".rstrip("/")


def ask(address: str, token: str, method: str, path: str, body: dict | None = None, wait: float = 6.0) -> object:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"{address}/api/{path}", data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Content-Type", "application/json")
    try:
        with _opener.open(request, timeout=wait) as answer:
            return json.loads(answer.read(20_000_000) or b"null")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ValidationError("O Home Assistant não aceitou o token. Crie outro e conecte de novo.") from exc
        raise TaskfyError(f"O Home Assistant recusou ({exc.code}).") from exc
    except ValueError as exc:
        raise HomeAwayError("Quem respondeu neste endereço não é o Home Assistant.") from exc
    except OSError as exc:
        raise HomeAwayError("O Home Assistant não respondeu. Veja se ele está ligado e na mesma rede.") from exc
