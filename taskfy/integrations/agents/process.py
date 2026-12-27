"""A child program that exchanges one JSON object per line."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Callable

logger = logging.getLogger(__name__)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """This process's environment, without the marks of a Claude Code session it may be running in."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() != "CLAUDECODE" and not key.upper().startswith("CLAUDE_CODE_")
    }
    # The folder PyInstaller unpacks to must not leak into other Python programs.
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if sys.platform.startswith("win"):
        # The launchers that npm writes look for "node" by name, and Windows would take one from the project folder.
        env["NoDefaultCurrentDirectoryInExePath"] = "1"
    return env | (extra or {})


def kill_tree(process: subprocess.Popen) -> None:
    """End the program and what it started. Killing only the parent would leave its commands running."""
    if process.poll() is not None:
        return
    if sys.platform.startswith("win"):
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            creationflags=NO_WINDOW,
            check=False,
        )
    with contextlib.suppress(OSError):
        process.kill()


class JsonProcess:
    def __init__(
        self,
        command: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        received: Callable[[dict], None],
        ended: Callable[[str], None],
    ):
        self._received = received
        self._ended = ended
        self._lock = threading.Lock()
        self._errors: deque[str] = deque(maxlen=20)
        self._closing = False
        self._process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=NO_WINDOW,
        )
        self._stderr = threading.Thread(target=self._read_errors, daemon=True)
        self._stderr.start()
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, message: dict) -> None:
        with self._lock, contextlib.suppress(OSError, ValueError):
            self._process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self._process.stdin.flush()

    def close(self, grace: float = 0) -> None:
        """End the program, first giving it `grace` seconds to save its state, without making the caller wait."""
        self._closing = True
        if not grace:
            kill_tree(self._process)
            return
        # Closing the pipe can block while the program is not reading, so it is not done here.
        threading.Thread(target=self._finish, args=(grace,), daemon=True).start()

    def _finish(self, grace: float) -> None:
        closing = threading.Thread(target=self._close_input, daemon=True)
        closing.start()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(timeout=grace)
        kill_tree(self._process)

    def _close_input(self) -> None:
        with self._lock, contextlib.suppress(OSError, ValueError):
            self._process.stdin.close()

    def _read(self) -> None:
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue  # Not part of the protocol.
            if isinstance(message, dict):
                try:
                    self._received(message)
                except Exception:
                    logger.exception("Mensagem do agente não tratada.")
        self._process.wait()
        self._stderr.join(timeout=2)
        self._ended("" if self._closing else self._reason())

    def _read_errors(self) -> None:
        for line in self._process.stderr:
            if line.strip():
                self._errors.append(line.strip())

    def _reason(self) -> str:
        last = self._errors[-1] if self._errors else f"código {self._process.returncode}"
        return f"O programa do agente fechou: {last[:300]}"
