from __future__ import annotations

import json
import tempfile
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as TooSlow
from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock, Thread

import psutil

from taskfy.core.errors import ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.time_utils import utc_now_iso
from taskfy.core.tools import benchmarks, health
from taskfy.integrations.system import probe
from taskfy.link.errors import LinkError
from taskfy.link.http import Request
from taskfy.link.service import LinkService
from taskfy.link.store import Peer

RESULTS_KEY = "tools.results"
HEALTH_KEY = "tools.health."
MAX_FACTS = 64 * 1024
ANSWER_SECONDS = 20  # A phone gives up at 30, and a busy computer may take longer than that to be read.
FRESH_SECONDS = 60


class ToolsService:
    """Health and tests of this computer, and the health of the other devices of the person."""

    def __init__(self, settings: SettingsService):
        self.settings = settings
        self.stop = Event()
        self.link: LinkService | None = None
        self._reading: Future[dict] | None = None
        self._read_at = 0.0
        self._lock = Lock()

    def connect(self, link: LinkService) -> None:
        """Computers answer when asked. A phone cannot be asked, so it sends its facts."""
        self.link = link
        link.routes.add("GET", "/saude", lambda _request: _with_checks(self._facts_in_time()))
        link.routes.add("POST", "/saude", self._receive_health)

    def facts(self) -> dict:
        return probe.collect()

    def _facts_in_time(self) -> dict:
        """The whole reading, or only the quick part when it is late. The reading goes on, and the next request gets it."""
        with self._lock:
            reading = self._reading
            if reading is None or (reading.done() and (reading.exception() or time.monotonic() - self._read_at > FRESH_SECONDS)):
                reading = self._reading = Future()
                Thread(target=self._read, args=(reading,), name="taskfy-health", daemon=True).start()
        try:
            return reading.result(ANSWER_SECONDS)
        except TooSlow:
            return probe.quick()

    def _read(self, reading: Future[dict]) -> None:
        try:
            facts = self.facts()
        except Exception as exc:
            reading.set_exception(exc)
        else:
            self._read_at = time.monotonic()
            reading.set_result(facts)

    def devices(self) -> list[Peer]:
        return self.link.devices() if self.link else []

    def device_facts(self, device: Peer) -> tuple[dict, str]:
        """What the device says now, or what it said last, and when."""
        try:
            if device.kind == "phone":
                raise LinkError("Abra o Taskfy no celular para ele enviar a análise.")
            facts = self.link.ask(device.device_id, "GET", "/saude").get("facts")
            self._keep_health(device.device_id, facts)
        except LinkError:
            if not (saved := self._saved_health(device.device_id)):
                raise
            return saved
        return self._saved_health(device.device_id)

    def _receive_health(self, request: Request) -> dict:
        facts = request.json().get("facts")
        self._keep_health(request.device_id, facts)
        return _with_checks(facts)

    def _keep_health(self, device_id: str, facts: object) -> None:
        text = json.dumps({"facts": facts, "at": utc_now_iso()}, ensure_ascii=False)
        try:
            if not isinstance(facts, dict) or len(text) > MAX_FACTS:
                raise TypeError
            health.evaluate(facts)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise LinkError("A análise do aparelho veio em um formato desconhecido.") from exc
        self.settings.set(HEALTH_KEY + device_id, text)

    def _saved_health(self, device_id: str) -> tuple[dict, str] | None:
        text = self.settings.get(HEALTH_KEY + device_id)
        if not text:
            return None
        found = json.loads(text)
        return found["facts"], found["at"]

    def volumes(self) -> list[dict]:
        return probe.volumes()

    def results(self) -> dict[str, dict]:
        """Test name to its latest result and the one before, as text."""
        try:
            found = json.loads(self.settings.get(RESULTS_KEY, "{}") or "{}")
        except json.JSONDecodeError:
            return {}
        return found if isinstance(found, dict) else {}

    def run(self, name: str, volume: str = "") -> str:
        self.stop.clear()
        if name == "cpu":
            found = benchmarks.cpu(self.stop)
            text = f"{_number(found['one'])} MB/s em um núcleo, {_number(found['all'])} MB/s em {found['threads']} linhas"
        elif name == "memory":
            found = benchmarks.memory(self.stop, psutil.virtual_memory().available)
            state = f"{found['errors']} bloco(s) com erro" if found["errors"] else "nenhum erro"
            text = f"{state} em {found['tested']} MB, {_number(found['speed'])} MB/s"
        elif name == "disk":
            found = benchmarks.disk(self.stop, *self._disk_target(volume))
            read = f"{_number(found['read'])} MB/s lendo, " if found["read"] else ""
            text = f"{volume or 'Disco'} {read}{_number(found['write'])} MB/s gravando"
        elif name == "network":
            if self.settings.get_bool("privacy.offline_mode"):
                raise ValidationError("O modo offline está ligado. Desligue em Configurações para testar a internet.")
            found = benchmarks.network(self.stop)
            text = f"{_number(found['download'])} Mb/s baixando, {_number(found['upload'])} Mb/s enviando, resposta em {found['delay']} ms"
        else:
            raise ValidationError("Teste desconhecido.")
        self._save(name, text)
        return text

    def _disk_target(self, volume: str) -> tuple[Path, int]:
        temporary = Path(tempfile.gettempdir())
        chosen = next((item for item in self.volumes() if item["name"] == volume), None)
        if chosen is None:
            return temporary, psutil.disk_usage(str(temporary)).free
        # The root of the system disk does not accept files from ordinary programs.
        on_same = temporary.resolve().is_relative_to(Path(chosen["path"]).resolve())
        return (temporary if on_same else Path(chosen["path"])), chosen["free"]

    def _save(self, name: str, text: str) -> None:
        results = self.results()
        previous = results.get(name, {})
        results[name] = {"text": text, "at": utc_now_iso(), "before": previous.get("text", "")}
        self.settings.set(RESULTS_KEY, json.dumps(results, ensure_ascii=False))


def _with_checks(facts: dict) -> dict:
    """The phone shows the conclusions as they come, so the rules stay in one place."""
    checks = health.evaluate(facts)
    return {"facts": facts, "summary": health.summary(checks), "checks": [asdict(check) for check in checks]}


def _number(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".") if value >= 10 else f"{value:.1f}".replace(".", ",")
