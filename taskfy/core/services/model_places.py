"""Which computer of the person runs the free model: this one, or another of the group that lends its own.

The conversation, its tools and its permissions stay in the computer where it began. Only the words to answer go to the
other one, which gives them to its model and keeps nothing.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
import urllib.error
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.agents.chat import ChatServer, open_chat
from taskfy.integrations.agents.local_model import NAME, LocalModel
from taskfy.integrations.system.graphics import used_by_another
from taskfy.link.errors import LinkError
from taskfy.link.http import Request, Response, StreamReply
from taskfy.link.service import LinkService

logger = logging.getLogger(__name__)
WHERE = "agent.local.where"  # AUTO, HERE or the id of a computer.
LEND = "agent.local.lend"
KNOWN = "agent.local.known"  # {id: what each computer said the last time}
SPEED = "agent.local.speed"
AUTO, HERE = "", "aqui"
LOOK_SECONDS = 4  # One that takes longer to say that it is there would be slow to answer too.
FRESH_SECONDS = 20
AWAY_SECONDS = 60  # How long one that failed is left alone.
# While it thinks, the other side hears from it. So it notices when this computer is turned off, and is able to stop:
# in Windows, closing a line does not wake up who is reading it.
ALIVE_SECONDS = 1
SILENCE = 20
MOST_MESSAGES, MOST_TOOLS = 80, 60
ANOTHER_USER = "em uso por outra pessoa"


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    model: str = ""
    card: str = ""
    speed: float = 0  # Words in pieces, a second. Before the first answer, a guess from the processor.
    ready: bool = False
    note: str = ""  # Why it is not ready.

    def rank(self) -> tuple:
        return bool(self.card), self.speed, self.id == HERE

    def describe(self) -> str:
        if not self.ready:
            return self.note
        return f"{self.model}, {f'placa {self.card}' if self.card else 'sem placa de vídeo'}"


class _Far:
    """The answer of another computer, line by line."""

    def __init__(self, response: Response):
        self._response = response
        self._lines = response.lines()

    def __enter__(self) -> _Far:
        return self

    def __exit__(self, *_args) -> None:
        self._response.close()

    def __iter__(self) -> Iterator[bytes]:
        return self._lines

    def cut(self) -> None:
        self._response.cut()


class ModelPlaces:
    def __init__(self, settings: SettingsService, local: LocalModel, folder: Callable[[], Path], guide: Callable[[], str]):
        self.settings = settings
        self.local = local
        self.link: LinkService | None = None
        self.busy: Callable[[], bool] = used_by_another
        self._folder = folder
        self._guide = guide
        self._lock = threading.Lock()
        self._said: dict[str, dict] | None = None
        self._seen: dict[str, float] = {}  # When each computer said it for the last time.
        self._away: dict[str, float] = {}  # Until when each one is left alone.
        self._looked = 0.0
        self._looking = threading.Lock()

    def connect(self, link: LinkService) -> None:
        self.link = link
        link.routes.add("GET", "/modelo", lambda _request: self._about())
        link.routes.add("POST", "/modelo/conversa", self._serve)
        link.listen(lambda subject: self.look_soon() if subject == "devices" else None)

    # What the person chose

    def chosen(self) -> str:
        found = self.settings.get(WHERE) or AUTO
        return found if found in {AUTO, HERE} or found in self._computers() else AUTO

    def choose(self, place: str) -> None:
        if place not in {AUTO, HERE} and place not in self._computers():
            raise ValidationError("Este computador não está mais entre os seus aparelhos.")
        self.settings.set(WHERE, place)
        self._away.clear()

    def lends(self) -> bool:
        return self.settings.get_bool(LEND, True)

    def set_lends(self, on: bool) -> None:
        self.settings.set_bool(LEND, on)

    # Who can answer

    def _computers(self) -> dict[str, str]:
        return {peer.device_id: peer.name for peer in self.link.devices() if peer.port} if self.link else {}

    def _known(self) -> dict[str, dict]:
        with self._lock:
            if self._said is None:
                try:
                    found = json.loads(self.settings.get(KNOWN) or "{}")
                except ValueError:
                    found = {}
                self._said = {key: value for key, value in found.items() if isinstance(value, dict)} if isinstance(found, dict) else {}
            return dict(self._said)

    def _here(self) -> Place:
        name = self.link.name if self.link else "Este computador"
        model = self.local.installed(self._folder())
        if not model:
            return Place(HERE, name, note="sem o modelo baixado")
        waits = time.monotonic() < self._away.get(HERE, 0)
        return Place(HERE, name, model.name, self.local.uses_card(self._folder()), self._speed(model.name), not waits, "não abriu agora" if waits else "")

    def places(self) -> list[Place]:
        """This computer and the others, from what is known. Does not wait for anybody."""
        found, known, now = [self._here()], self._known(), time.monotonic()
        for device, name in self._computers().items():
            said = known.get(device)
            if said is None:
                found.append(Place(device, name, note="ainda não respondeu"))
                continue
            here = self.link.online(device) and now >= self._away.get(device, 0) and device in self._seen
            note = "" if said.get("ready") and here else str(said.get("note") or "") if here else "desligado ou fora de alcance"
            found.append(Place(device, name, str(said.get("model") or ""), str(said.get("card") or ""), _number(said.get("speed")), not note, note))
        return found

    def others(self) -> bool:
        """Whether another computer has a model, even if it is turned off now."""
        known = self._known()
        return any(known.get(device, {}).get("model") for device in self._computers())

    def reachable(self) -> bool:
        return any(place.ready for place in self.places())

    def overview(self) -> dict:
        """For the screens. What is old is asked again meanwhile, and shows up the next time."""
        self.look_soon()
        places = [{"id": place.id, "name": place.name, "ready": place.ready, "text": place.describe()} for place in self.places()]
        return {"chosen": self.chosen(), "places": places}

    def look_soon(self) -> None:
        if self.link and time.monotonic() - self._looked > FRESH_SECONDS and self._computers():
            threading.Thread(target=self.look, name="taskfy-models", daemon=True).start()

    def look(self, *, now: bool = False) -> None:
        """Ask the computers that seem to be on. Never waits more than LOOK_SECONDS."""
        with self._looking:
            if not self.link or (not now and time.monotonic() - self._looked < FRESH_SECONDS):
                return
            self._looked = time.monotonic()
            answers: queue.Queue[tuple[str, dict | None]] = queue.Queue()
            # Without a model here, even one that seems to be off is worth the wait.
            chosen, alone = self.settings.get(WHERE), not self.local.ready(self._folder())
            wanted = [
                device
                for device in self._computers()
                if (self.link.online(device) or device == chosen or alone) and time.monotonic() >= self._away.get(device, 0)
            ]
            for device in wanted:
                threading.Thread(target=self._ask, args=(device, answers), name="taskfy-model", daemon=True).start()
            until, missing, changed = time.monotonic() + LOOK_SECONDS, set(wanted), {}
            while missing:
                try:
                    device, said = answers.get(timeout=max(0, until - time.monotonic()))
                except queue.Empty:
                    break
                if said is not None:
                    missing.discard(device)
                    changed[device] = said
                    self._seen[device] = time.monotonic()
            for device in missing:
                self._seen.pop(device, None)
                self._away[device] = time.monotonic() + AWAY_SECONDS
            self._keep(changed)

    def _ask(self, device: str, answers: queue.Queue) -> None:
        said = None
        try:
            with self.link.request(device, "GET", "/modelo", timeout=LOOK_SECONDS) as response:
                found = json.loads(response.read(64 * 1024))
            if isinstance(found, dict):
                said = {
                    "ready": found.get("ready") is True, "note": str(found.get("note") or "")[:80], "model": str(found.get("model") or "")[:60],
                    "card": str(found.get("card") or "")[:80], "speed": _number(found.get("speed")),
                }  # fmt: skip
        except LinkError as exc:
            if exc.status == 404:  # It is there, with an older Taskfy.
                said = {"ready": False, "note": "precisa atualizar o Taskfy"}
        except ValueError:
            pass
        except Exception:  # The program may be closing.
            logger.debug("Um computador não disse se tem o modelo", exc_info=True)
        answers.put((device, said))

    def _keep(self, changed: dict[str, dict]) -> None:
        known, computers = self._known(), self._computers()
        fresh = {key: value for key, value in (known | changed).items() if key in computers}
        if fresh != known:
            with self._lock:
                self._said = fresh
            self.settings.set(KNOWN, json.dumps(fresh, ensure_ascii=False))

    # Who answers

    def order(self) -> list[Place]:
        """Who to ask, the first one first: the choice of the person, and then the strongest."""
        chosen = self.chosen()
        ready = [place for place in self.places() if place.ready]
        return sorted(ready, key=lambda place: (place.id == chosen, *place.rank()), reverse=True)

    def find(self) -> ChatServer:
        """The one that answers now. May take a while: the model of this computer opens with the first message."""
        self.look()
        chosen, why = self.chosen(), ""
        if chosen:
            why = next((f"{place.name}: {place.note}" for place in self.places() if place.id == chosen and not place.ready), "")
        problem = None
        for place in self.order():
            by = f"{place.name} · {place.model}" + (f" ({why})" if why and place.id != chosen else "")
            if place.id != HERE:
                return ChatServer(
                    f"O modelo de {place.name}", "", place.model, seconds=SILENCE, brief=True, by=by,
                    open=lambda body, device=place.id: self._send(device, body), lost=lambda device=place.id: self._leave(device),
                )  # fmt: skip
            try:
                server = self.local.server(self._folder(), self._guide())
            except IntegrationUnavailableError as exc:
                problem = exc
                self._leave(HERE)
                continue
            return replace(server, by=by, lost=lambda: self._leave(HERE), measured=self.heard)
        if problem:
            raise problem
        raise IntegrationUnavailableError(
            "Nenhum computador com o modelo está disponível agora. Ligue um deles com o Taskfy aberto, ou baixe o modelo neste, em Agente, Conexões."
        )

    def _leave(self, place: str) -> None:
        self._away[place] = time.monotonic() + AWAY_SECONDS

    def _send(self, device: str, body: dict) -> _Far:
        wanted = {"messages": body["messages"], "tools": body.get("tools") or []}
        return _Far(self.link.request(device, "POST", "/modelo/conversa", wanted, timeout=SILENCE))

    # How strong this computer is

    def _speed(self, model: str) -> float:
        try:
            found = json.loads(self.settings.get(SPEED) or "{}")
            if found.get("model") == model:
                return max(map(_number, found["rates"]))
        except (ValueError, AttributeError, TypeError, KeyError):
            pass
        return float(os.cpu_count() or 1)

    def heard(self, timings: dict) -> None:
        """Keep how fast it really answers, which says more than the name of the parts.

        The best of the last ones counts: a computer busy with something else is slow only for a while.
        """
        rate, model = _number(timings.get("predicted_per_second")), self.local.installed(self._folder())
        if not model or not rate or _number(timings.get("predicted_n")) < 8:
            return
        try:
            before = json.loads(self.settings.get(SPEED) or "{}")
            rates = before["rates"] if before.get("model") == model.name else []
        except (ValueError, AttributeError, KeyError):
            rates = []
        self.settings.set(SPEED, json.dumps({"model": model.name, "rates": [*rates, round(rate, 1)][-5:]}))

    # What the other computers ask of this one

    def _about(self) -> dict:
        here = self._here()
        note = "o empréstimo está desligado lá" if not self.lends() else ANOTHER_USER if self.busy() else here.note
        return {"ready": not note, "note": note, "model": here.model if self.lends() else "", "card": here.card, "speed": here.speed}

    def _serve(self, request: Request) -> StreamReply:
        about = self._about()
        if not about["ready"]:
            raise LinkError(f"O modelo deste computador não pode responder agora: {about['note']}.", 403)
        data = request.json()
        messages, tools = data.get("messages"), data.get("tools") or []
        if not _items(messages, MOST_MESSAGES) or not messages or not _items(tools, MOST_TOOLS):
            raise LinkError("Pedido inválido.")
        body = {"messages": messages, "stream": True, "stream_options": {"include_usage": True}} | ({"tools": tools} if tools else {})
        return StreamReply(self._answer(body), "text/event-stream")

    def _answer(self, body: dict) -> Iterator[bytes]:
        said: queue.Queue[bytes | None] = queue.Queue()
        ended = threading.Event()

        def work() -> None:
            try:
                server = self.local.server(self._folder(), self._guide())
                if ended.is_set():
                    return
                with open_chat(server, body | server.extra | {"model": server.model}) as response:
                    for line in response:
                        if ended.is_set():  # Leaving closes the request, and the model stops.
                            return
                        said.put(line)
                        if b'"timings"' in line:
                            self._heard_line(line)
            except urllib.error.HTTPError as exc:
                exc.close()
                said.put(_problem(f"{NAME} recusou o pedido (erro {exc.code}).", refused=True))
            except TaskfyError as exc:
                said.put(_problem(str(exc)))
            except Exception:
                logger.exception("O modelo parou de responder a outro aparelho")
                said.put(_problem("O modelo parou de responder."))
            finally:
                said.put(None)

        threading.Thread(target=work, name="taskfy-lent-model", daemon=True).start()
        try:
            while True:
                try:
                    line = said.get(timeout=ALIVE_SECONDS)
                except queue.Empty:
                    yield b": pensando\n"
                    continue
                if line is None:
                    return
                yield line
        finally:
            ended.set()

    def _heard_line(self, line: bytes) -> None:
        try:
            timings = json.loads(line.removeprefix(b"data:")).get("timings")
        except (ValueError, AttributeError):
            return
        if isinstance(timings, dict):
            self.heard(timings)


def _problem(message: str, *, refused: bool = False) -> bytes:
    return b"data: " + json.dumps({"error": {"message": message, "refused": refused}}).encode() + b"\n"


def _items(value: object, most: int) -> bool:
    return isinstance(value, list) and len(value) <= most and all(isinstance(item, dict) for item in value)


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value < 1e6 else 0.0
