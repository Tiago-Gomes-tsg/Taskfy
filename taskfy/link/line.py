"""One connection kept open to another computer, for many small requests in a row."""

from __future__ import annotations

import http.client
import json
import time

from taskfy.link.errors import LinkError, UnreachableError
from taskfy.link.http import read_all

REST_SECONDS = 20  # The other side closes a silent connection after 30.


class Line:
    """Used by one thread at a time. `LinkService.request` finds the address and proves who answers."""

    def __init__(self, link, device_id: str):
        self._link = link
        self._device_id = device_id
        self._open = None
        self._used = 0.0

    def ask(self, method: str, path: str, data: dict | None = None, *, timeout: float = 8) -> bytes:
        if self._open and time.monotonic() - self._used < REST_SECONDS:
            connection, headers = self._open
            body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
            try:
                connection.request(method, path, body=body, headers=headers)
                raw = connection.getresponse()
                answer, status = read_all(raw), raw.status
            except http.client.NotConnected:
                self.close()  # The other side had closed it, and nothing was sent.
            except (OSError, http.client.HTTPException) as exc:
                self.close()
                # A click that may have arrived is not repeated.
                raise UnreachableError("A conexão com o outro aparelho caiu.") from exc
            except LinkError:
                self.close()
                raise
            else:
                self._used = time.monotonic()
                if status >= 400:
                    raise LinkError(_reason(answer), status)
                return answer
        self.close()
        response = self._link.request(self._device_id, method, path, data, timeout=timeout)
        try:
            answer = response.read()
        except LinkError:
            response.close()
            raise
        self._open, self._used = response.keep(), time.monotonic()
        return answer

    def close(self) -> None:
        if self._open:
            self._open[0].close()
            self._open = None


def _reason(answer: bytes) -> str:
    try:
        return str(json.loads(answer)["error"])
    except (ValueError, KeyError, TypeError):
        return "O outro aparelho recusou o pedido."
