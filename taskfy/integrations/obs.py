"""OBS Studio, through the WebSocket server that comes with it since version 28.

Protocol 5: github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md
Only the OBS of this computer is reached. No event is asked for, so each answer follows its question.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import socket
import struct
from contextlib import suppress
from uuid import uuid4

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError

HOST = "127.0.0.1"
PORT = 4455
MOST_BYTES = 8_000_000
WRONG_PASSWORD = 4009
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"  # Fixed by the WebSocket standard.


class ObsClosedError(IntegrationUnavailableError):
    """OBS is closed, or its server is off."""


class ObsRefusedError(TaskfyError):
    """OBS did not do what was asked."""


def answer_to(password: str, salt: str, challenge: str) -> str:
    """What proves the password without sending it."""

    def digest(text: str) -> str:
        return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()

    return digest(digest(password + salt) + challenge)


class Client:
    """One connection. It must be used by one thread at a time."""

    def __init__(self, port: int, password: str, wait: float = 4.0):
        try:
            self._socket = socket.create_connection((HOST, port), timeout=1.0)
        except OSError as exc:
            raise ObsClosedError("O OBS está fechado, ou o servidor WebSocket dele está desligado.") from exc
        self._socket.settimeout(wait)
        try:
            self._upgrade(port)
            self._identify(password)
        except (OSError, ValueError, KeyError, struct.error) as exc:
            self.close()
            raise ObsClosedError("Quem respondeu nesta porta não é o OBS. Confira a porta.") from exc
        except TaskfyError:
            self.close()
            raise

    def close(self) -> None:
        with suppress(OSError):
            self._socket.close()

    def ask(self, kind: str, **data) -> dict:
        key = uuid4().hex
        try:
            self._send({"op": 6, "d": {"requestType": kind, "requestId": key, "requestData": data}})
            while True:
                message = self._read()
                if message["op"] == 7 and message["d"].get("requestId") == key:
                    break
        except (OSError, ValueError, KeyError, struct.error) as exc:
            self.close()
            raise ObsClosedError("A conversa com o OBS foi interrompida.") from exc
        status = message["d"]["requestStatus"]
        if not status.get("result"):
            raise ObsRefusedError(f"O OBS recusou ({status.get('comment') or status.get('code')}).")
        return message["d"].get("responseData") or {}

    # Connection

    def _upgrade(self, port: int) -> None:
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        self._socket.sendall(
            f"GET / HTTP/1.1\r\nHost: {HOST}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n".encode()
        )
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            if len(head) > 8000:
                raise ValueError("resposta longa demais")
            head += self._exactly(1)
        wanted = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest())
        if b" 101 " not in head.split(b"\r\n", 1)[0] or wanted not in head:
            raise ValueError("não é um servidor WebSocket")

    def _identify(self, password: str) -> None:
        hello = self._read()["d"]
        reply = {"rpcVersion": 1, "eventSubscriptions": 0}
        if proof := hello.get("authentication"):
            reply["authentication"] = answer_to(password, proof["salt"], proof["challenge"])
        self._send({"op": 1, "d": reply})
        if self._read()["op"] != 2:
            raise ValueError("resposta inesperada")

    # Frames of the WebSocket standard (RFC 6455)

    def _exactly(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            piece = self._socket.recv(size - len(data))
            if not piece:
                raise ConnectionError("fechado")
            data += piece
        return data

    def _write(self, code: int, data: bytes) -> None:
        size = len(data)
        if size < 126:
            head = struct.pack("!BB", 0x80 | code, 0x80 | size)
        elif size < 65536:
            head = struct.pack("!BBH", 0x80 | code, 0x80 | 126, size)
        else:
            head = struct.pack("!BBQ", 0x80 | code, 0x80 | 127, size)
        mask = os.urandom(4)
        self._socket.sendall(head + mask + bytes(byte ^ mask[n % 4] for n, byte in enumerate(data)))

    def _send(self, message: dict) -> None:
        self._write(1, json.dumps(message).encode())

    def _read(self) -> dict:
        whole = b""
        while True:
            first, second = self._exactly(2)
            size = second & 0x7F
            if size == 126:
                (size,) = struct.unpack("!H", self._exactly(2))
            elif size == 127:
                (size,) = struct.unpack("!Q", self._exactly(8))
            if len(whole) + size > MOST_BYTES:
                raise ValueError("mensagem grande demais")
            data, code = self._exactly(size), first & 0x0F
            if code == 8:
                if len(data) >= 2 and struct.unpack("!H", data[:2])[0] == WRONG_PASSWORD:
                    raise ValidationError("O OBS não aceitou a senha do servidor WebSocket. Confira a senha.")
                raise ConnectionError("fechado")
            if code == 9:
                self._write(10, data)
            elif code in (0, 1, 2):
                whole += data
                if first & 0x80:
                    return json.loads(whole)
