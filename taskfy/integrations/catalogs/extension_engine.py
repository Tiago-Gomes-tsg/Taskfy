"""The program that runs reading extensions made for Mihon: Suwayomi-Server (MPL 2.0), started and stopped by Taskfy.

Taskfy brings no extension and no repository, and knows none: every link is typed by the person.
An extension is code of somebody else, with the same access as any program of this computer.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.integrations.agents.local_model import _die_together, _free
from taskfy.integrations.agents.process import NO_WINDOW, clean_env
from taskfy.integrations.catalogs import client
from taskfy.integrations.speech.whisper import Package

logger = logging.getLogger(__name__)
# A fixed version, so the file is always the one that was checked.
SERVER = Package(
    "https://github.com/Suwayomi/Suwayomi-Server/releases/download/v2.4.2373/Suwayomi-Server-v2.4.2373.jar",
    182_957_524,
    "dd05d523cc785b7acf90c9feac0bc84c53d5fb3af5ab2a33653646e2076e5217",
)
PROGRAM, DATA, ARGUMENTS, LOG = "suwayomi-server.jar", "dados", "abrir.txt", "registro.txt"
TEMPORARY = "temporarios"  # It leaves files behind each time it closes. Here they do not pile up in the folder of Windows.
JAVA_FROM = 21
JAVA_PAGE = "https://adoptium.net"
MEMORY_MB = 512
OPEN_SECONDS = 120
ANSWER_SECONDS = 90  # A source may be slow, and an extension takes time to be prepared.
IDLE_SECONDS = 10 * 60  # It holds about 400 MB of memory, so it closes when nobody reads.


class Cancelled(Exception):
    pass


def find_java() -> Path | None:
    """The newest Java of this computer that is new enough."""
    name = "java.exe" if sys.platform.startswith("win") else "java"
    places = [Path(home) / "bin" / name] if (home := os.environ.get("JAVA_HOME")) else []
    if found := shutil.which("java"):
        places.append(Path(found))
    for programs in filter(None, (os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA"))):
        for maker in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu", "Programs/Eclipse Adoptium"):
            places += sorted((Path(programs) / maker).glob(f"*/bin/{name}"), reverse=True)
    return next((java for java in dict.fromkeys(places) if java.is_file() and _version(java) >= JAVA_FROM), None)


def _version(java: Path) -> int:
    try:
        shown = subprocess.run(
            [str(java), "-version"], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
            timeout=20, creationflags=NO_WINDOW, check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return 0
    match = re.search(r'version "(\d+)', shown.stderr + shown.stdout)
    return int(match.group(1)) if match else 0


class ExtensionEngine:
    def __init__(self, java: Callable[[], Path | None] = find_java):
        self._find_java = java
        self.progress: int | None = None  # In percent, while it is downloaded.
        self._cancelled = False
        self._lock = threading.Lock()  # One at a time opens or closes it.
        self._process: subprocess.Popen | None = None
        self._job = None
        self._address = self._login = ""
        self._used = 0.0
        self._busy = 0
        self._idle: threading.Timer | None = None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # Files

    @staticmethod
    def ready(folder: Path) -> bool:
        return (folder / PROGRAM).is_file()

    def install(self, folder: Path) -> bool:
        """Download, check and put in place. Returns whether it was installed, and not given up."""
        if not self._find_java():
            raise ValidationError(f"Falta o Java {JAVA_FROM} ou mais novo neste computador. Ele é gratuito: {JAVA_PAGE}")
        if self.progress is not None:
            raise ValidationError("O leitor de extensões já está sendo baixado.")
        if _free(folder) < SERVER.size * 3:
            raise ValidationError(f"Falta espaço em {folder.drive or folder}.")
        self.progress, self._cancelled = 0, False
        part = folder / f"{PROGRAM}.baixando"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            client.download(SERVER.url, part, progress=self._advance)
            with part.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != SERVER.sha256:
                    raise ValidationError("O arquivo baixado não confere com o original. Nada foi instalado.")
            self.close()
            part.replace(folder / PROGRAM)
            return True
        except Cancelled:
            return False
        except OSError as exc:
            raise ValidationError("Não foi possível gravar o leitor de extensões. Confira o espaço em disco.") from exc
        finally:
            self.progress = None
            with suppress(OSError):
                part.unlink(missing_ok=True)

    def _advance(self, percent: int) -> None:
        if self._cancelled:
            raise Cancelled
        self.progress = percent

    def cancel_install(self) -> None:
        self._cancelled = True

    def remove(self, folder: Path, *more: str) -> None:
        """Only what was made here, in case the person keeps something else in the folder."""
        self.close()
        for name in (PROGRAM, ARGUMENTS, LOG, *more):
            _delete(folder / name)
        for name in (DATA, TEMPORARY):
            shutil.rmtree(folder / name, ignore_errors=True)
        with suppress(OSError):
            folder.rmdir()

    # Asking

    def ask(self, folder: Path, query: str, values: dict | None = None) -> dict:
        body = json.dumps({"query": query, "variables": values or {}}).encode()
        data = json.loads(self._send(folder, "/api/graphql", body)[0] or b"{}")
        if errors := data.get("errors"):
            message = str(errors[0].get("message") or "") if isinstance(errors[0], dict) else str(errors[0])
            logger.warning("O leitor de extensões respondeu com erro: %s", message[:300])
            raise ValidationError(f"A fonte não respondeu como esperado. {_plain(message)}".strip())
        return data.get("data") or {}

    def picture(self, folder: Path, path: str) -> tuple[bytes, str]:
        return self._send(folder, path, None)

    def _send(self, folder: Path, path: str, body: bytes | None) -> tuple[bytes, str]:
        if not path.startswith("/api/"):
            raise ValidationError("Endereço inválido.")
        with self._lock:
            self._open(folder)
            self._busy += 1
            address, login = self._address, self._login
        headers = {"Authorization": login} | ({"Content-Type": "application/json"} if body else {})
        try:
            with self._opener.open(urllib.request.Request(address + path, body, headers), timeout=ANSWER_SECONDS) as reply:
                data = reply.read(client.MAX_IMAGE_BYTES + 1)
                if len(data) > client.MAX_IMAGE_BYTES:
                    raise ValidationError("A resposta da fonte é grande demais.")
                return data, reply.headers.get_content_type()
        except TimeoutError as exc:
            raise ValidationError("A fonte demorou demais para responder.") from exc
        except urllib.error.HTTPError as exc:
            raise ValidationError("A fonte não entregou esta página. Tente de novo.") from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError):
                raise ValidationError("A fonte demorou demais para responder.") from exc
            raise ValidationError("O leitor de extensões parou. Tente de novo.") from exc
        finally:
            with self._lock:
                self._busy -= 1
                self._used = time.monotonic()

    # Running

    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _open(self, folder: Path) -> None:
        self._used = time.monotonic()
        if self.running():
            return
        self._stop()
        if not self.ready(folder):
            raise IntegrationUnavailableError("O leitor de extensões não está neste computador. Abra Estante, Repositórios.")
        java = self._find_java()
        if not java:
            raise IntegrationUnavailableError(f"Falta o Java {JAVA_FROM} ou mais novo neste computador: {JAVA_PAGE}")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        password = secrets.token_hex(24)  # So that no other program or page of this computer uses it.
        # The password goes in a file, because the arguments of a program are seen in the list of programs.
        arguments = folder / ARGUMENTS
        shutil.rmtree(folder / TEMPORARY, ignore_errors=True)
        try:
            (folder / TEMPORARY).mkdir(exist_ok=True)
            arguments.write_text("\n".join(_arguments(port, password)), encoding="ascii")
            with (folder / LOG).open("wb") as log:
                self._process = subprocess.Popen(
                    [str(java), f"@{ARGUMENTS}"], cwd=folder, env=clean_env(), stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                )  # fmt: skip
            self._job = _die_together(self._process)
            self._address = f"http://127.0.0.1:{port}"
            self._login = "Basic " + base64.b64encode(f"taskfy:{password}".encode()).decode()
            self._wait()
        except OSError as exc:
            self._stop()
            raise IntegrationUnavailableError("O leitor de extensões não abriu.") from exc
        finally:
            with suppress(OSError):
                arguments.unlink(missing_ok=True)
        self._watch()

    def _wait(self) -> None:
        until = time.monotonic() + OPEN_SECONDS
        body = b'{"query":"{aboutServer{version}}"}'
        headers = {"Authorization": self._login, "Content-Type": "application/json"}
        while time.monotonic() < until and self.running():
            try:
                request = urllib.request.Request(f"{self._address}/api/graphql", body, headers)
                with self._opener.open(request, timeout=5) as reply:
                    if b"aboutServer" in reply.read(10_000):
                        return
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.3)
        self._stop()
        raise IntegrationUnavailableError(
            "O leitor de extensões não abriu. Pode faltar memória: feche alguns programas e tente de novo."
        )

    def _watch(self) -> None:
        self._idle = threading.Timer(60, self._look)
        self._idle.daemon = True
        self._idle.start()

    def _look(self) -> None:
        with self._lock:
            if not self._process:
                return
            if not self._busy and time.monotonic() - self._used > IDLE_SECONDS:
                self._stop()
            else:
                self._watch()

    def close(self) -> None:
        """Does not wait for one that is still opening: without its program, the opening gives up by itself."""
        if process := self._process:
            with suppress(OSError):
                process.kill()
        if self._lock.acquire(timeout=3):
            try:
                self._stop()
            finally:
                self._lock.release()

    def _stop(self) -> None:
        if self._idle:
            self._idle.cancel()
        process, self._process, self._idle, self._job = self._process, None, None, None
        self._address = self._login = ""
        if process and process.poll() is None:
            process.kill()
        if process:
            with suppress(subprocess.TimeoutExpired):
                process.wait(5)


def _delete(file: Path) -> None:
    """Windows still holds the files for a moment after the program that used them ends."""
    until = time.monotonic() + 10
    while True:
        try:
            return file.unlink(missing_ok=True)
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.2)


def _arguments(port: int, password: str) -> list[str]:
    """As it comes, the server answers to the whole network without a password and opens a page and an icon of its own.

    Java reads this file in the old alphabet of Windows, so the paths are relative: the folder may have accents.
    """
    options = {
        "rootDir": f"./{DATA}",
        "ip": "127.0.0.1",
        "port": port,
        "authMode": "BASIC_AUTH",
        "authUsername": "taskfy",
        "authPassword": password,
        "webUIEnabled": "false",
        "initialOpenInBrowserEnabled": "false",
        "systemTrayEnabled": "false",
        "kcefEnabled": "false",
        "backupInterval": 0,
        "globalUpdateInterval": 0,
    }
    lines = [f"-Xmx{MEMORY_MB}m", "-XX:+UseSerialGC", "-Djava.awt.headless=true", "-Dfile.encoding=UTF-8"]
    lines.append(f"-Djava.io.tmpdir=./{TEMPORARY}")
    lines += [f'"-Dsuwayomi.tachidesk.config.server.{name}={value}"' for name, value in options.items()]
    return [*lines, "-jar", PROGRAM]


def _plain(message: str) -> str:
    """The useful part of an error of the server, which comes with the name of its class."""
    text = re.sub(r"^Exception while fetching data \([^)]*\) ?: ?", "", message.splitlines()[0] if message else "")
    return re.sub(r"\s+", " ", text)[:160]
