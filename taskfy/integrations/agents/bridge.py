"""How the tools of an agent, which run in their own process, ask the open Taskfy to act.

A local pipe with a secret that changes each time Taskfy opens. Only text goes through it.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Connection, Listener

from taskfy.core.errors import TaskfyError

logger = logging.getLogger(__name__)
WINDOW = "TASKFY_WINDOW"  # Does what was asked in the open window.
QUESTIONS = "TASKFY_QUESTIONS"  # Asks the person first, for agents that do not ask by themselves.
LIMIT = 256 * 1024


class Bridge:
    """Open side. `act` receives the action and its fields in a thread, and gives back the text of the answer."""

    def __init__(self, act: Callable[[str, dict], str], name: str = WINDOW):
        self._name = name
        self._act = act
        self._key = secrets.token_bytes(32)
        self._listener = Listener(family="AF_PIPE" if sys.platform == "win32" else "AF_UNIX", authkey=self._key)
        self._closed = False
        threading.Thread(target=self._listen, name="agent-bridge", daemon=True).start()

    def env(self) -> dict[str, str]:
        return {self._name: str(self._listener.address), f"{self._name}_KEY": self._key.hex()}

    def close(self) -> None:
        self._closed = True
        with suppress(OSError):
            self._listener.close()

    def _listen(self) -> None:
        while not self._closed:
            try:
                connection = self._listener.accept()
            except (AuthenticationError, EOFError, ConnectionError):
                continue  # Someone without the secret, or who gave up.
            except OSError:
                if not self._closed:
                    logger.warning("As ferramentas do agente pararam de responder.", exc_info=True)
                return
            if self._closed:  # On Windows, closing does not end a wait already started.
                connection.close()
                return
            threading.Thread(target=self._serve, args=(connection,), daemon=True).start()

    def _serve(self, connection: Connection) -> None:
        with connection, suppress(EOFError, OSError):
            try:
                asked = json.loads(connection.recv_bytes(LIMIT))
                answer = {"text": self._act(str(asked["action"]), dict(asked["fields"]))}
            except (TaskfyError, KeyError, TypeError, ValueError) as exc:
                answer = {"error": str(exc) or "Pedido inválido."}
            except EOFError:
                return
            except Exception:
                logger.exception("Uma ação pedida pelo agente falhou")
                answer = {"error": "O Taskfy não conseguiu fazer isto."}
            connection.send_bytes(json.dumps(answer, ensure_ascii=False).encode())


def ask(action: str, fields: dict, name: str = WINDOW) -> str:
    """Side of the tools."""
    address, key = os.environ.get(name), os.environ.get(f"{name}_KEY")
    if not address or not key:
        raise TaskfyError("Isto só funciona com o Taskfy aberto.")
    try:
        with Client(address, authkey=bytes.fromhex(key)) as connection:
            connection.send_bytes(json.dumps({"action": action, "fields": fields}, ensure_ascii=False).encode())
            answer = json.loads(connection.recv_bytes())
    except (AuthenticationError, EOFError, OSError, ValueError) as exc:
        raise TaskfyError("O Taskfy foi fechado ou não respondeu.") from exc
    if "error" in answer:
        raise TaskfyError(answer["error"])
    return str(answer["text"])
