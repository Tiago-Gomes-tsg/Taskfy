"""Downloads for the globe. The addresses are fixed in the code, never typed by the user."""

from __future__ import annotations

import gzip
import http.client
import urllib.error
import urllib.request
import zlib

from taskfy import __version__
from taskfy.core.errors import TaskfyError, ValidationError

TIMEOUT_SECONDS = 20
MAX_BYTES = 25 * 1024 * 1024


class OfflineError(TaskfyError):
    """The computer has no internet, or the site is not answering."""


class MissingError(TaskfyError):
    """The site answered that this address does not exist, such as a forecast not published yet."""


def get(url: str, headers: dict[str, str] | None = None, body: bytes | None = None) -> bytes:
    request = urllib.request.Request(
        url, body, headers={"User-Agent": f"Taskfy/{__version__}", "Accept-Encoding": "gzip", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = response.read(MAX_BYTES + 1)
            packed = response.headers.get("Content-Encoding", "") == "gzip"
        if packed:
            data = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(data, MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValidationError("A resposta do site é grande demais.")
        return data
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise MissingError("O site não tem este dado agora.") from exc
        if exc.code == 429:
            raise ValidationError("O site pediu para esperar um pouco.") from exc
        if exc.code in {400, 401, 403}:
            raise ValidationError("O site recusou o acesso.") from exc
        raise ValidationError(f"O site está com problema (erro {exc.code}).") from exc
    except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
        raise OfflineError("Sem conexão com o site.") from exc
    except (zlib.error, gzip.BadGzipFile) as exc:
        raise ValidationError("A resposta do site veio incompleta.") from exc
