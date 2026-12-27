"""The microphone of the person's own Discord program, through the official local RPC.

What shaped this, read on 24/12/2026 at docs.discord.com/developers/topics/rpc and /oauth2:
- The program only answers an app that Discord approved, or one whose list of testers has the person. So the
  person registers an app of their own, and accepts it inside Discord. No account is ever automated.
- The code is exchanged with PKCE, without a client secret. Renewing without it needs "Public Client" on.
- When the app that changed the voice settings disconnects, Discord puts them back as they were.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import struct
import sys
import time
import urllib.error
import urllib.request
from contextlib import suppress
from urllib.parse import urlencode
from uuid import uuid4

from taskfy import __version__
from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError

PIPE = r"\\.\pipe\discord-ipc-{}"
TOKEN = "https://discord.com/api/v10/oauth2/token"
REDIRECT = "http://127.0.0.1"
SCOPES = ("rpc", "rpc.voice.read", "rpc.voice.write")
HANDSHAKE, FRAME, CLOSE, PING, PONG = range(5)
MOST_BYTES = 4_000_000
SIGN_IN_AGAIN = "O acesso ao Discord venceu ou foi retirado. Conecte de novo."


class DiscordClosedError(IntegrationUnavailableError):
    """The Discord program is closed."""


class SignedOutError(IntegrationUnavailableError):
    """The person has to accept again."""


class DiscordRefusedError(TaskfyError):
    """Discord did not do what was asked."""


def _waiting(number: int) -> int:
    """How many bytes can be read now. Reading an empty pipe would stop the thread for good."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    handle = msvcrt.get_osfhandle(number)
    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID]
    ready = wintypes.DWORD()
    if not peek(handle, None, 0, None, ctypes.byref(ready), None):
        raise ConnectionError("fechado")
    return ready.value


def _open_pipe(number: int):
    """The pipe, when who made it is in the session of this person. Another account of the computer could be first."""
    import _winapi
    import ctypes
    import msvcrt
    from ctypes import wintypes

    # Whoever is on the other side may know who is asking, and may not act in the name of the person.
    flags = 0x100000 | 0x10000  # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION
    access = _winapi.GENERIC_READ | _winapi.GENERIC_WRITE
    handle = _winapi.CreateFile(PIPE.format(number), access, 0, 0, _winapi.OPEN_EXISTING, flags, 0)
    pipe = open(msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY), "r+b", buffering=0)  # noqa: SIM115
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetNamedPipeServerProcessId.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
    server, theirs, ours = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    known = kernel.GetNamedPipeServerProcessId(handle, ctypes.byref(server))
    known = known and kernel.ProcessIdToSessionId(server.value, ctypes.byref(theirs))
    known = known and kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(ours))
    if not known or theirs.value != ours.value:
        pipe.close()
        raise ConnectionError("not of this person")
    return pipe


class Client:
    """One connection. It must be used by one thread at a time."""

    def __init__(self, client_id: str):
        self._pipe = self._open()
        self.client_id = client_id
        try:
            self._write(HANDSHAKE, {"v": 1, "client_id": client_id})
            self._read(time.monotonic() + 8)
        except (OSError, ValueError, struct.error) as exc:
            self.close()
            raise DiscordClosedError("O Discord não respondeu. Espere ele terminar de abrir.") from exc
        except TaskfyError:
            self.close()
            raise

    @staticmethod
    def _open():
        if sys.platform == "win32":
            for number in range(10):
                with suppress(OSError):
                    return _open_pipe(number)
        raise DiscordClosedError("O Discord está fechado neste computador.")

    def close(self) -> None:
        with suppress(OSError):
            self._pipe.close()

    def ask(self, command: str, args: dict | None = None, wait: float = 6.0) -> dict:
        key = uuid4().hex
        end = time.monotonic() + wait
        try:
            self._write(FRAME, {"cmd": command, "args": args or {}, "nonce": key})
            while (message := self._read(end)).get("nonce") != key:
                pass
        except (OSError, ValueError, struct.error) as exc:
            self.close()
            raise DiscordClosedError("A conversa com o Discord foi interrompida.") from exc
        data = message.get("data") or {}
        if message.get("evt") == "ERROR":
            raise DiscordRefusedError(f"O Discord recusou ({data.get('message') or data.get('code')}).")
        return data

    def authorize(self) -> dict:
        """Discord shows its own window, and the person accepts there. Then the code becomes an access."""
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        asked = {
            "client_id": self.client_id,
            "scopes": list(SCOPES),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        code = self.ask("AUTHORIZE", asked, wait=180).get("code")
        if not code:
            raise DiscordRefusedError("O acesso não foi aceito no Discord.")
        fields = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT}
        return _ask_token(fields | {"code_verifier": verifier, "client_id": self.client_id})

    # Frames

    def _write(self, code: int, message: dict) -> None:
        data = json.dumps(message).encode()
        self._pipe.write(struct.pack("<II", code, len(data)) + data)

    def _exactly(self, size: int, end: float) -> bytes:
        data = b""
        while len(data) < size:
            if ready := _waiting(self._pipe.fileno()):
                data += os.read(self._pipe.fileno(), min(ready, size - len(data)))
            elif time.monotonic() > end:
                raise TimeoutError("sem resposta")
            else:
                time.sleep(0.01)
        return data

    def _read(self, end: float) -> dict:
        while True:
            code, size = struct.unpack("<II", self._exactly(8, end))
            if size > MOST_BYTES:
                raise ValueError("mensagem grande demais")
            message = json.loads(self._exactly(size, end) or b"{}")
            if code == CLOSE:
                if message.get("code") == 4000:
                    raise ValidationError("O Discord não conhece este Application ID. Confira se copiou o número inteiro.")
                raise DiscordRefusedError(f"O Discord fechou a conversa ({message.get('message') or 'sem motivo'}).")
            if code == PING:
                self._write(PONG, message)
            elif code == FRAME:
                return message


def renew(client_id: str, refresh: str) -> dict:
    return _ask_token({"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id})


def _ask_token(fields: dict[str, str]) -> dict:
    request = urllib.request.Request(TOKEN, urlencode(fields).encode())
    request.add_header("User-Agent", f"Taskfy/{__version__}")
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            data = json.loads(answer.read(1_000_000))
        return {
            "access": data["access_token"],
            "refresh": data.get("refresh_token") or "",
            "expires": time.time() + int(data.get("expires_in") or 3600) - 60,
        }
    except urllib.error.HTTPError as exc:
        try:
            reason = json.loads(exc.read(100_000)).get("error")
        except (ValueError, AttributeError):
            reason = ""
        if fields["grant_type"] == "refresh_token" and exc.code in (400, 401):
            raise SignedOutError(SIGN_IN_AGAIN) from exc
        raise ValidationError(
            f"O Discord não concluiu o acesso ({reason or exc.code}). Confira o endereço em Redirects e o Public Client."
        ) from exc
    except (OSError, ValueError, KeyError) as exc:
        raise IntegrationUnavailableError("Não foi possível falar com o site do Discord. Confira a internet.") from exc
