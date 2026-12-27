"""A light language model that runs on this computer, without the internet: Qwen3.5 (Apache 2.0) in llama.cpp (MIT)."""

from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.integrations.agents.chat import ChatServer, chat_tools
from taskfy.integrations.agents.process import NO_WINDOW, clean_env
from taskfy.integrations.catalogs import client
from taskfy.integrations.speech.whisper import Package

logger = logging.getLogger(__name__)
PROGRAM, WEIGHTS = "llama-server.exe", "modelo.gguf"
NAME = "Modelo do PC"
MODEL_NAME = "Qwen3.5 2B"
# Fixed versions, so the file is always the one that was checked.
RUNNER = Package(
    "https://github.com/ggml-org/llama.cpp/releases/download/b13729/llama-b13729-bin-win-cpu-x64.zip",
    27_791_543,
    "3b6294cce190079e62d8d331557991d0ce88108451f1d34b4b187679eb6e1f4a",
)
MODEL = Package(
    "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q4_K_M.gguf",
    1_280_835_840,
    "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
)
GIGABYTES = (RUNNER.size + MODEL.size) / 1e9
MAX_UNPACKED = 400 * 1024**2
CONTEXT = 8192
# It answers right away: thinking first takes minutes without a graphics card.
EXTRA = {"temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False}}
OPEN_SECONDS = 120
TRIES = 6  # Times to go on with a download that the connection cut.
READY = "preparo-"  # What the model keeps after reading the tools, see `_prepare`.
PREPARE_SECONDS = 300
IDLE_SECONDS = 10 * 60  # It holds about 2 GB of memory, so it closes when nobody uses it.


class _Cancelled(Exception):
    pass


def roomy_folder(usual: Path) -> Path:
    """Where the model goes: the disk of this computer with the most free space, when it is not the usual one."""
    if not sys.platform.startswith("win"):
        return usual
    best, space = usual, _free(usual)
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        drive = Path(f"{letter}:\\")
        if ctypes.windll.kernel32.GetDriveTypeW(str(drive)) == 3 and drive.drive.casefold() != usual.drive.casefold() and _free(drive) > space:
            best, space = drive / "Taskfy" / "modelo de IA", _free(drive)
    return best


def _free(folder: Path) -> int:
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return 0


class LocalModel:
    def __init__(self):
        self.progress: int | None = None  # In percent, while it is downloaded.
        self._cancelled = False
        self._lock = threading.Lock()  # One at a time opens or closes it.
        self._process: subprocess.Popen | None = None
        self._job = None
        self._server: ChatServer | None = None
        self._used = 0.0
        self._idle: threading.Timer | None = None

    @staticmethod
    def ready(folder: Path) -> bool:
        return (folder / PROGRAM).is_file() and (folder / WEIGHTS).is_file()

    # Files

    def install(self, folder: Path) -> bool:
        """Download, check and put in place. Returns whether it was installed, and not given up."""
        if self.progress is not None:
            raise ValidationError("O modelo já está sendo baixado.")
        if folder.exists() and any(folder.iterdir()) and not (folder / PROGRAM).is_file():
            raise ValidationError(f"A pasta {folder} já tem outros arquivos. Escolha uma pasta vazia.")
        if _free(folder) < (RUNNER.size + MODEL.size) * 1.2:
            raise ValidationError(f"Falta espaço em {folder.drive or folder}: são {GIGABYTES:.1f} GB.".replace(".", ",", 1))
        self.progress, self._cancelled = 0, False
        self.close()
        try:
            self._download(folder)
            return True
        except _Cancelled:
            return False
        except OSError as exc:
            raise ValidationError("Não foi possível gravar o modelo. Confira o espaço em disco.") from exc
        finally:
            self.progress = None

    def _download(self, folder: Path) -> None:
        folder.parent.mkdir(parents=True, exist_ok=True)
        total, done = RUNNER.size + MODEL.size, 0
        with tempfile.TemporaryDirectory(prefix=".baixando-modelo-", dir=folder.parent) as temp:
            fresh, package = Path(temp) / "novo", Path(temp) / "programa.zip"
            fresh.mkdir()
            for item, target in ((RUNNER, package), (MODEL, fresh / WEIGHTS)):
                self._fetch(item, target, self._advance(done, item.size, total))
                with target.open("rb") as file:
                    if hashlib.file_digest(file, "sha256").hexdigest() != item.sha256:
                        raise ValidationError("O arquivo baixado não confere com o original. Nada foi instalado.")
                done += item.size
            _unpack(package, fresh)
            shutil.rmtree(folder, ignore_errors=True)
            fresh.rename(folder)

    @staticmethod
    def _fetch(item: Package, target: Path, progress: Callable[[int], None]) -> None:
        for last in (*[False] * (TRIES - 1), True):
            before = target.stat().st_size if target.exists() else 0
            try:
                return client.download(item.url, target, progress=progress, resume=True)
            except ValidationError:
                # Without anything new, trying again would only repeat the same failure.
                if last or not target.exists() or target.stat().st_size <= before:
                    raise
                time.sleep(2)

    def _advance(self, before: int, size: int, total: int) -> Callable[[int], None]:
        def advance(percent: int) -> None:
            if self._cancelled:
                raise _Cancelled
            self.progress = int((before + size * percent / 100) * 100 / total)

        return advance

    def cancel_install(self) -> None:
        self._cancelled = True

    def remove(self, folder: Path) -> None:
        """Only what was installed, in case the person keeps something else there."""
        self.close()
        for item in (*folder.glob("*.dll"), *folder.glob(f"{READY}*.bin"), folder / PROGRAM, folder / WEIGHTS):
            item.unlink(missing_ok=True)
        with suppress(OSError):
            folder.rmdir()

    # Running

    def server(self, folder: Path, guide: str) -> ChatServer:
        """Where it answers. Opens it when it is closed, which takes some seconds."""
        with self._lock:
            self._used = time.monotonic()
            if self._server and self._process and self._process.poll() is None:
                return self._server
            if not self.ready(folder):
                raise IntegrationUnavailableError("O modelo do PC ainda não foi baixado. Veja em Agente, Conexões.")
            self._stop()
            self._server = self._open(folder, guide)
            self._watch()
            return self._server

    def _open(self, folder: Path, guide: str) -> ChatServer:
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        key = secrets.token_hex(24)  # So that no other program or page of this computer uses it.
        command = [str(folder / PROGRAM), "-m", WEIGHTS, "--host", "127.0.0.1", "--port", str(port), "-c", str(CONTEXT)]
        command += ["-np", "1", "-t", str(max(1, (os.cpu_count() or 4) // 2)), "--jinja", "--no-webui", "--offline"]
        command += ["--slot-save-path", str(folder)]
        try:
            self._process = subprocess.Popen(
                command, cwd=folder, env=clean_env({"LLAMA_API_KEY": key}), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
            )  # fmt: skip
        except OSError as exc:
            raise IntegrationUnavailableError("O modelo do PC não abriu. Remova e baixe de novo em Conexões.") from exc
        self._job = _die_together(self._process)
        address = f"http://127.0.0.1:{port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        until = time.monotonic() + OPEN_SECONDS
        process = self._process
        while time.monotonic() < until and process.poll() is None:
            try:
                with opener.open(f"{address}/health", timeout=5):
                    pass
                self._prepare(folder, guide, address, key, opener)
                return ChatServer(NAME, f"{address}/v1", MODEL_NAME, key, seconds=300, extra=EXTRA, brief=True)
            except (urllib.error.URLError, OSError):
                time.sleep(0.2)
        self._stop()
        raise IntegrationUnavailableError("O modelo do PC não abriu. Pode faltar memória: feche alguns programas e tente de novo.")

    @staticmethod
    def _prepare(folder: Path, guide: str, address: str, key: str, opener) -> None:
        """Let it know the guide and the tools before the first request.

        Reading them takes most of a minute without a graphics card, so what it understood is kept in a file.
        They only change with a new version of Taskfy or another name for the AI.
        """
        messages = [{"role": "system", "content": guide}, {"role": "user", "content": "Oi"}]
        body = {"messages": messages, "tools": chat_tools(), "max_tokens": 1} | EXTRA
        mark = hashlib.sha256(json.dumps([MODEL.sha256, RUNNER.sha256, CONTEXT, body]).encode()).hexdigest()[:16]
        kept = folder / f"{READY}{mark}.bin"

        def post(path: str, data: dict) -> None:
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
            with opener.open(urllib.request.Request(address + path, json.dumps(data).encode(), headers), timeout=PREPARE_SECONDS) as answer:
                answer.read()

        try:
            if kept.exists():
                try:
                    return post("/slots/0?action=restore", {"filename": kept.name})
                except urllib.error.HTTPError:
                    logger.warning("O preparo guardado do modelo não serviu e será refeito.")
            for old in folder.glob(f"{READY}*.bin"):
                old.unlink(missing_ok=True)
            post("/v1/chat/completions", body)
            post("/slots/0?action=save", {"filename": kept.name})
        except OSError:
            logger.warning("O modelo do PC abriu sem o preparo, então a primeira resposta demora.", exc_info=True)

    def _watch(self) -> None:
        if self._idle:
            self._idle.cancel()
        self._idle = threading.Timer(60, self._look)
        self._idle.daemon = True
        self._idle.start()

    def _look(self) -> None:
        with self._lock:
            if not self._process:
                return
            if time.monotonic() - self._used > IDLE_SECONDS:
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
        process, self._process, self._server, self._idle, self._job = self._process, None, None, None, None
        if process and process.poll() is None:
            process.kill()
            with suppress(subprocess.TimeoutExpired):
                process.wait(5)


def _unpack(package: Path, folder: Path) -> None:
    """Only the server and the libraries, which are side by side in the package."""
    try:
        with zipfile.ZipFile(package) as archive:
            names = {Path(item.filename).name: item for item in archive.infolist() if not item.is_dir()}
            if PROGRAM not in names or sum(item.file_size for item in names.values()) > MAX_UNPACKED:
                raise ValidationError("O pacote não tem o programa esperado.")
            for name, item in names.items():
                if name == PROGRAM or name.lower().endswith(".dll"):
                    with archive.open(item) as source, (folder / name).open("wb") as target:
                        shutil.copyfileobj(source, target)
    except zipfile.BadZipFile as exc:
        raise ValidationError("O pacote baixado está danificado. Tente de novo.") from exc


class _Job:
    """Windows ends what is in it when Taskfy ends in any way, also by an error."""

    def __init__(self, process: subprocess.Popen):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = ctypes.c_void_p
        self._close = kernel.CloseHandle
        self._handle = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
        limits = (ctypes.c_byte * 144)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION in 64 bits.
        ctypes.c_uint32.from_buffer(limits, 16).value = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel.SetInformationJobObject(self._handle, 9, ctypes.byref(limits), len(limits))
        kernel.AssignProcessToJobObject(self._handle, ctypes.c_void_p(int(process._handle)))

    def __del__(self):
        self._close(self._handle)


def _die_together(process: subprocess.Popen) -> _Job | None:
    if not sys.platform.startswith("win") or sys.maxsize < 2**32:
        return None
    try:
        return _Job(process)
    except (OSError, AttributeError):
        logger.warning("O modelo do PC pode ficar aberto se o Taskfy for encerrado à força.", exc_info=True)
        return None
