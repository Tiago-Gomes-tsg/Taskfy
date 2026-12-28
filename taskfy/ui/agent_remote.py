"""The agent of one computer, used from the other devices of the group.

`AgentDoor` answers the other devices. `RemoteComputer` is the other side: the agent of another computer,
with the methods and signals the Agente page uses.
"""

from __future__ import annotations

from base64 import b64decode, b64encode
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, field

from PySide6.QtCore import QObject, QTimer, Signal

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.models.entities import AgentMessage, AgentProject, AgentThread
from taskfy.core.services.agent_service import FREE, MODES
from taskfy.integrations.agents.engines import ENGINES
from taskfy.integrations.agents.events import Command, Limit, Option, PermissionAsked, Question
from taskfy.integrations.agents.limits import name_of, warning
from taskfy.integrations.agents.plugins import Plugin
from taskfy.integrations.agents.profiles import MODELS, READING, AgentProfile
from taskfy.integrations.agents.sessions import LISTED, Session
from taskfy.link.errors import LinkError
from taskfy.ui.agent_runner import AgentRunner, Live
from taskfy.ui.door import Door, number
from taskfy.ui.utils.worker import run_in_background

ALLOWED = "agent.remote"
SHOWN = 200  # Messages sent when a device opens a conversation.
TEXT_LIMIT = 100_000
DETAIL_LIMIT = 20_000
ONLY_HERE = "O modo Livre só pode ser ligado no próprio computador."


def _away_modes(service, engine: str) -> list[str]:
    return [key for key in service.modes(engine) if key != FREE]


class AgentDoor(Door):
    """Answers `/agente` for the other devices. The conversations live in the interface thread."""

    allowed_key = ALLOWED
    refusal = (
        "O agente deste computador não está liberado. No computador, abra Agente, Conexões, e ligue o uso"
        " pelos seus aparelhos."
    )

    def __init__(self, services, runner: AgentRunner, parent=None):
        super().__init__(services.settings_service, parent)
        self.service = services.agent_service
        self.runner = runner
        self._link = services.link
        runner.device_may = self.device_may
        self._installs_for = ""  # The device that asked for the plugins being installed.
        self._watch = QTimer(self)
        self._watch.setInterval(3000)
        self._watch.timeout.connect(self._check_install)
        here, away = self._here, self._away
        for method, path, handler in (
            ("GET", "/agente", here(lambda request: self._overview())),
            ("GET", "/agente/conversa/<id>", here(self._conversation)),
            ("POST", "/agente/conversa/<id>", here(self._edit)),
            ("DELETE", "/agente/conversa/<id>", here(self._delete)),
            ("POST", "/agente/mensagem", here(self._send)),
            ("POST", "/agente/preparar", here(self._prepare)),
            ("POST", "/agente/reserva", here(self._replace)),
            ("POST", "/agente/parar", here(self._stop)),
            ("POST", "/agente/resposta", here(self._answer)),
            ("POST", "/agente/modelo", here(self._choose_model_place)),
            ("POST", "/agente/projeto", here(self._save_project)),
            ("DELETE", "/agente/projeto/<id>", here(self._delete_project)),
            ("GET", "/agente/skills/<ia>", here(self._commands)),
            ("POST", "/agente/copia", here(self._branch)),
            ("POST", "/agente/anexo", away(self._attach)),
            ("GET", "/agente/sessoes", away(self._sessions)),
            ("POST", "/agente/sessoes", away(self._bring)),
            ("GET", "/agente/perfis", away(self._profiles)),
            ("POST", "/agente/perfis", away(self._save_profile)),
            ("DELETE", "/agente/perfis/<id>", away(self._remove_profile)),
            ("GET", "/agente/mcp", away(self._servers)),
            ("POST", "/agente/mcp", away(self._add_server)),
            ("DELETE", "/agente/mcp/<nome>", away(self._remove_server)),
            ("GET", "/agente/plugins", away(self._plugins)),
            ("POST", "/agente/plugins", away(self._change_plugin)),
            ("GET", "/agente/plugins/instalacao", away(self._installation)),
            ("POST", "/agente/plugins/instalacao", away(self._install)),
            ("DELETE", "/agente/plugins/instalacao", away(self._stop_installing)),
        ):
            services.link.routes.add(method, path, handler)

    def device_may(self, device_id: str) -> bool:
        return self.allowed() and self._link.store.peer(device_id) is not None

    def _check_install(self) -> None:
        if not self.service.plugins.progress()[0]:
            self._watch.stop()
        elif not self.device_may(self._installs_for):
            self._watch.stop()
            self.service.plugins.stop_installing()

    def _watch_install(self, device_id: str) -> dict:
        self._installs_for = device_id
        self._watch.start()
        return {}

    # What is seen

    def _state(self, thread_id: int) -> str:
        if self.runner.waiting(thread_id):
            return "waiting"
        return "busy" if self.runner.busy(thread_id) else ""

    def _overview(self) -> dict:
        service = self.service
        engines = [
            {"key": key, "name": ENGINES[key].name, "models": service.offer(key)[0], "modes": _away_modes(service, key)}
            for key in service.installed_engines()
        ]
        return {
            "name": service.name(),
            "engines": engines,
            "engine": service.default_engine() if engines else "",
            "modes": [(key, text) for key, text in MODES.items() if key != FREE],
            "mode": service.start_mode(),
            "light": service.starts_light(),
            "local": service.places.overview() if "local" in {item["key"] for item in engines} else None,
            "limits": [asdict(item) | {"name": name_of(item), "warning": warning(item)} for item in service.plan_limits()],
            "projects": [asdict(item) for item in service.list_projects()],
            "agents": [{"id": item.id, "title": item.title} for item in service.list_profiles()],
            "threads": [self._thread(item) for item in service.list_threads()],
            "tokens": service.month_tokens(),
            "limit": service.monthly_limit(),
        }

    def _thread(self, thread: AgentThread) -> dict:
        shown = ("id", "project_id", "engine", "title", "model", "mode", "agent", "created_at", "updated_at")
        return {key: getattr(thread, key) for key in shown} | {"light": bool(thread.light), "state": self._state(thread.id)}

    def _conversation(self, request) -> dict:
        """Messages from `desde` on. `next` is where the following request should start."""
        thread = self.service.get_thread(number(request.params["id"], "conversa"))
        since = number(request.query.get("desde") or 0, "desde")
        limit = max(1, number(request.query.get("limite") or SHOWN, "limite"))
        everything = self.service.list_messages(thread.id)
        messages = [item for item in everything if item.id >= since]
        earlier = 0 if since else max(0, len(messages) - limit)
        live = self.runner.get(thread.id)
        busy = bool(live and live.busy)
        # A tool in use still changes its message.
        pending = [step.id for step in live.steps.values()] if live else []
        last = everything[-1].id + 1 if everything else 0
        return {
            "thread": self._thread(thread),
            "messages": [
                {"id": item.id, "role": item.role, "text": item.text, "detail": item.detail[:DETAIL_LIMIT],
                 "created_at": item.created_at}
                for item in messages[earlier:]
            ],
            "earlier": earlier,
            "next": min([last, *pending]),
            "busy": busy,
            "opening": bool(busy and live.opening),
            "writing": live.text if live else "",
            "asked": [asdict(item) for item in live.asked[:1]] if live else [],
            "reserve": ENGINES[reserve].name if (reserve := self.runner.offered(thread.id)) else "",
        }  # fmt: skip

    def _commands(self, request) -> dict:
        return {"commands": [asdict(item) for item in self.runner.commands(request.params["ia"])]}

    # What is done

    def _send(self, request) -> dict:
        data = request.json()
        text = str(data.get("text") or "").strip()
        if not text or len(text) > TEXT_LIMIT:
            raise ValidationError("Escreva uma mensagem.")
        if self.service.limit_reached() and not data.get("over_limit"):
            raise LinkError("O limite de tokens deste mês foi atingido.", 409)
        if data.get("thread"):
            thread = self.service.get_thread(number(data["thread"], "conversa"))
            if self.runner.busy(thread.id):
                raise ValidationError("O agente ainda está trabalhando nesta conversa.")
            self.runner.send(thread, text, request.device_id)
            return {"thread": thread.id}
        engine, mode = str(data.get("engine") or ""), str(data.get("mode") or "ask")
        if mode == FREE:
            raise ValidationError(ONLY_HERE)
        if engine not in self.service.installed_engines() or mode not in MODES:
            raise ValidationError("Escolha uma IA que esteja conectada neste computador.")
        project = number(data["project"], "projeto") if data.get("project") else None
        if project and project not in {item.id for item in self.service.list_projects()}:
            raise NotFoundError("Este projeto não existe mais.")
        model, agent = str(data.get("model") or "")[:200], str(data.get("agent") or "")
        light = data["light"] if isinstance(data.get("light"), bool) else None
        thread = self.service.create_thread(project, engine, text, model, mode, agent, light)
        try:
            self.runner.send(thread, text, request.device_id)
        except TaskfyError:
            self.service.delete_thread(thread.id)
            raise
        return {"thread": thread.id}

    def _prepare(self, request) -> dict:
        """The person opened the screen to write. The program opens meanwhile, and nothing is sent to the AI."""
        data = request.json()
        if data.get("thread"):
            self.runner.open_early(number(data["thread"], "conversa"))
            return {}
        engine, mode = str(data.get("engine") or ""), str(data.get("mode") or "ask")
        project = number(data["project"], "projeto") if data.get("project") else None
        if engine != "claude" or not self.service.claude_program() or mode not in MODES or mode == FREE:
            return {}
        if project and project not in {item.id for item in self.service.list_projects()}:
            return {}
        agent = str(data.get("agent") or "")
        light = data["light"] if isinstance(data.get("light"), bool) else self.service.starts_light(project, engine, agent)
        self.runner.get_ready(project, engine, str(data.get("model") or "")[:200], mode, agent, light)
        return {}

    def _choose_model_place(self, request) -> dict:
        self.service.places.choose(str(request.json().get("place") or ""))
        return self.service.places.overview()

    def _replace(self, request) -> dict:
        return {"thread": self.runner.replace(number(request.json().get("thread"), "conversa"), request.device_id)}

    def _stop(self, request) -> dict:
        self.runner.stop(number(request.json().get("thread"), "conversa"))
        return {}

    def _answer(self, request) -> dict:
        data = request.json()
        thread_id = number(data.get("thread"), "conversa")
        live = self.runner.get(thread_id)
        asked = next((item for item in live.asked if item.id == data.get("request")), None) if live else None
        if not asked:
            raise NotFoundError("O agente não espera mais esta resposta.")
        option, answers = str(data.get("option") or ""), data.get("answers")
        if option not in {item.id for item in asked.options} | ({"allow", "deny"} if asked.questions else set()):
            raise ValidationError("Resposta inválida.")
        if answers is not None:
            answers = {str(key): str(value) for key, value in dict(answers).items()}
        self.runner.answer(thread_id, asked, option, answers)
        return {}

    def _edit(self, request) -> dict:
        thread = self.service.get_thread(number(request.params["id"], "conversa"))
        data = request.json()
        if data.get("mode") == FREE != thread.mode:
            raise ValidationError(ONLY_HERE)
        if "title" in data:
            self.service.rename_thread(thread.id, str(data["title"]))
        if "project_id" in data:
            self.runner.move(thread.id, number(data["project_id"], "projeto") if data["project_id"] else None)
        if "agent" in data:
            self.runner.set_agent(thread.id, str(data["agent"] or ""))
        if isinstance(data.get("light"), bool) and data["light"] != bool(thread.light):
            self.runner.set_light(thread.id, data["light"])
        if data.get("mode") in self.service.modes(thread.engine) and data["mode"] != thread.mode:
            self.runner.set_mode(thread.id, data["mode"])
        if "model" in data:
            self.runner.set_model(thread.id, str(data["model"])[:200])
        self.runner.state_changed.emit(thread.id)
        return {}

    def _delete(self, request) -> dict:
        thread = self.service.get_thread(number(request.params["id"], "conversa"))
        self.runner.close(thread.id)
        self.service.delete_thread(thread.id)
        self.runner.removed.emit()
        return {}

    def _save_project(self, request) -> dict:
        data = request.json()
        project = number(data["id"], "projeto") if data.get("id") else None
        texts = [str(data.get(key) or "") for key in ("name", "folder", "instructions")]
        agent = str(data["agent"] or "") if "agent" in data else None
        saved = self.service.save_project(project, *texts, agent)
        self.runner.close_idle(project=saved.id)
        self.runner.removed.emit()
        return {"id": saved.id}

    def _delete_project(self, request) -> dict:
        project = number(request.params["id"], "projeto")
        self.runner.close_project(project)
        self.service.delete_project(project)
        self.runner.removed.emit()
        return {}

    def _branch(self, request) -> dict:
        thread = self.service.branch_thread(number(request.json().get("thread"), "conversa"))
        self.runner.removed.emit()
        return {"thread": thread.id}

    def _attach(self, request) -> dict:
        data = request.json()
        try:
            content = b64decode(str(data.get("data") or ""), validate=True)
        except ValueError:
            raise ValidationError("O arquivo não chegou inteiro. Envie de novo.") from None
        return {"path": self.service.keep_attachment(str(data.get("name") or ""), content)}

    def _sessions(self, _request) -> dict:
        return {"sessions": [asdict(item) for item in self.service.list_sessions()]}

    def _bring(self, request) -> dict:
        data = request.json()
        wanted = data.get("ids") if isinstance(data.get("ids"), list) else [data.get("id")]
        threads = self.service.bring_sessions([str(item or "") for item in wanted[:LISTED]])
        self._in_interface(lambda: self.runner.removed.emit() or {})
        return {"thread": threads[0].id, "threads": [item.id for item in threads]}

    # MCP servers. The ones that run a program, and the sign-ins, are only for who is at the computer.

    def _servers(self, _request) -> dict:
        return {"servers": [asdict(item) | {"title": item.title} for item in self.service.servers.list()]}

    def _add_server(self, request) -> dict:
        data = request.json()
        self.service.servers.add_address(str(data.get("name") or ""), str(data.get("address") or ""))
        self._use_new_plugins()
        return {}

    def _remove_server(self, request) -> dict:
        self.service.servers.remove(request.params["nome"])
        self._use_new_plugins()
        return {}

    # Agents of the user

    def _profiles(self, _request) -> dict:
        return {"agents": [asdict(item) for item in self.service.list_profiles()], "models": list(MODELS.items()),
                "reading": READING}  # fmt: skip

    def _save_profile(self, request) -> dict:
        data = request.json()
        texts = [str(data.get(key) or "") for key in ("id", "title", "description", "instructions", "model", "tools")]
        saved = self.service.profiles.save(*texts)
        self._use_new_plugins()
        return {"id": saved.id}

    def _remove_profile(self, request) -> dict:
        self.service.profiles.remove(request.params["id"])
        self._use_new_plugins()
        return {}

    # Plugins

    def _plugins(self, request) -> dict:
        plugins, text = self.service.plugins, request.query.get("busca", "").strip()
        if text:
            return {"found": [asdict(item) for item in plugins.find(text)]}
        installed: list[Plugin] = [item for item in plugins.list(fresh=True) if item.installed]
        return {
            "installed": [asdict(item) for item in installed if not item.managed],
            "managed": sum(item.managed for item in installed),
            "account": [asdict(item) for item in installed if item.managed],
            "offered": [asdict(item) for item in plugins.find("", 20)],
            "skills": [asdict(item) for item in plugins.skills()],
        }

    def _change_plugin(self, request) -> dict:
        data = request.json()
        self.service.plugins.change(str(data.get("action")), str(data.get("id")))
        self._use_new_plugins()
        return {}

    def _use_new_plugins(self) -> None:
        self._in_interface(lambda: self.runner.close_idle(engine="claude") or {})

    def _installation(self, _request=None) -> dict:
        active, steps = self.service.plugins.progress()
        return {"active": active, "steps": [asdict(step) for step in steps]}

    def _install(self, request) -> dict:
        wanted = request.json().get("ids")
        self.service.plugins.install_all(map(str, wanted if isinstance(wanted, list) else ()), self._use_new_plugins)
        self._in_interface(lambda: self._watch_install(request.device_id))
        return self._installation()

    def _stop_installing(self, _request) -> dict:
        self.service.plugins.stop_installing()
        self.service.plugins.forget_progress()
        return self._installation()


@dataclass
class _Conversation:
    live: Live
    messages: dict[int, AgentMessage] = field(default_factory=dict)
    next: int = 0
    reserve: str = ""  # Name of the AI that could take the last question.


class RemoteComputer(QObject):
    """The agent of another computer. Shows what was last heard from it and asks again by itself."""

    message_added = Signal(object)
    message_changed = Signal(object)
    text_changed = Signal(int, str)
    state_changed = Signal(int)
    finished = Signal(int, bool)
    loaded = Signal()  # The first answer arrived, or the reason why there is none changed.
    failed = Signal(str)
    replaced = Signal(int, int)

    def __init__(self, link, device_id: str, name: str, active: Callable[[], bool], parent=None):
        super().__init__(parent)
        self.link = link
        self.device_id = device_id
        self.name = name
        self.problem = ""
        self._active = active
        self._data: dict = {}
        self._conversations: dict[int, _Conversation] = {}
        self._commands: dict[str, list[Command]] = {}
        self._watched: int | None = None
        self._answered: set[tuple[int, str]] = set()
        self._asking = self._again = self._closed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)

    def open(self) -> None:
        self._closed = False
        self.poll()

    def close_all(self) -> None:
        """Stop asking. The conversations go on in the other computer."""
        self._closed = True
        self._timer.stop()

    def watch(self, thread_id: int | None) -> None:
        self._watched = thread_id
        if thread_id:
            self.poll()

    # Asking

    def _tick(self) -> None:
        if self._active():
            self.poll()
        else:
            self._timer.start(2000)

    def poll(self) -> None:
        if self._closed:
            return
        if self._asking:
            self._again = True
            return
        self._asking, self._again = True, False
        self._timer.stop()
        watched = self._watched
        since = self._conversations[watched].next if watched in self._conversations else 0

        def ask() -> tuple[dict, dict | None]:
            overview = self.link.ask(self.device_id, "GET", "/agente")
            if not watched or watched not in {item["id"] for item in overview["threads"]}:
                return overview, None
            path = f"/agente/conversa/{watched}?desde={since}"
            return overview, self.link.ask(self.device_id, "GET", path)

        def done(answer: tuple[dict, dict | None]) -> None:
            first = not self._data or bool(self.problem)
            self.problem = ""
            before, self._data = self._data.get("threads"), answer[0]
            if first:
                self.loaded.emit()
            if answer[1] and watched == self._watched:
                self._hear(watched, answer[1])
            elif watched or before != self._data["threads"]:
                self.state_changed.emit(watched or 0)
            self._next()

        def fail(error: str) -> None:
            if error != self.problem:
                self.problem = error
                self.loaded.emit()
            self._next()

        run_in_background(self, ask, done, fail)

    def _next(self) -> None:
        self._asking = False
        if self._closed:
            return
        if self._again:
            self.poll()
            return
        self._timer.start(900 if self._watched and self.busy(self._watched) else 5000)

    def _hear(self, thread_id: int, answer: dict) -> None:
        known = self._conversations.get(thread_id)
        engine = answer["thread"]["engine"]
        found = known or _Conversation(Live(0, engine, None))
        self._conversations[thread_id] = found
        live, was_busy = found.live, found.live.busy
        for item in answer["messages"]:
            message = AgentMessage(
                item["id"], thread_id, item["role"], item["text"], item["detail"], item["created_at"]
            )
            before = found.messages.get(message.id)
            found.messages[message.id] = message
            if not before:
                self.message_added.emit(message)
            elif before != message:
                self.message_changed.emit(message)
        found.next, found.reserve = answer["next"], str(answer.get("reserve") or "")
        live.busy, live.opening, live.text = answer["busy"], answer["opening"], answer["writing"]
        asked = [_permission(item) for item in answer["asked"]]
        live.asked = [item for item in asked if (thread_id, item.id) not in self._answered]
        self.text_changed.emit(thread_id, live.text)
        self.state_changed.emit(thread_id)
        if was_busy and not live.busy:
            self.finished.emit(thread_id, True)

    def _do(
        self, method: str, path: str, data: dict | None = None, done: Callable[[dict], object] | None = None
    ) -> None:
        def finished(answer: dict) -> None:
            if done:
                done(answer)
            self.poll()

        def fail(error: str) -> None:
            self.failed.emit(error)
            self.poll()

        run_in_background(self, lambda: self.link.ask(self.device_id, method, path, data), finished, fail)

    # What the page reads

    @property
    def ready(self) -> bool:
        return bool(self._data) and not self.problem

    def installed_engines(self) -> list[str]:
        return [item["key"] for item in self._data.get("engines", []) if item["key"] in ENGINES]

    def default_engine(self) -> str:
        chosen, known = self._data.get("engine", ""), self.installed_engines()
        return chosen if chosen in known else next(iter(known), "")

    def offer(self, engine: str) -> tuple[list[tuple[str, str]], list[Command]]:
        found = next((item for item in self._data.get("engines", []) if item["key"] == engine), {})
        return [(value, name) for value, name in found.get("models", [])], self.commands(engine)

    def modes(self, engine: str) -> dict[str, str]:
        found = next((item for item in self._data.get("engines", []) if item["key"] == engine), {})
        known = dict(self._data.get("modes") or [("ask", MODES["ask"])])
        return {key: text for key, text in known.items() if key in found.get("modes", known)}

    def start_mode(self, engine: str = "claude") -> str:
        chosen = str(self._data.get("mode") or "ask")
        return chosen if chosen in self.modes(engine) else "ask"

    def starts_light(self, project_id: int | None = None, engine: str = "claude", agent: str = "") -> bool | None:
        """None when the other computer did not update yet, and has only complete conversations."""
        if "light" not in self._data:
            return None
        return engine == "claude" and not project_id and not agent and bool(self._data["light"])

    def claude_program(self) -> str:
        return "claude" if "light" in self._data and "claude" in self.installed_engines() else ""

    def plan_limits(self) -> list[Limit]:
        shown = ("kind", "percent", "resets_at", "state")
        return [Limit(*(item[key] for key in shown)) for item in self._data.get("limits", [])]

    def commands(self, engine: str) -> list[Command]:
        return self._commands.get(engine, [])

    def load_commands(self, engine: str, done: Callable[[], object]) -> None:
        def keep(answer: dict) -> None:
            self._commands[engine] = [Command(item["name"], item["description"]) for item in answer["commands"]]
            done()

        self._do("GET", f"/agente/skills/{engine}", done=keep)

    def list_projects(self) -> list[AgentProject]:
        known = AgentProject.__dataclass_fields__
        return [
            AgentProject(**{key: item[key] for key in item if key in known}) for item in self._data.get("projects", [])
        ]

    def list_profiles(self) -> list[AgentProfile]:
        """Only their names. The rest is seen in the other computer."""
        return [AgentProfile(item["id"], item["title"]) for item in self._data.get("agents", [])]

    def list_threads(self) -> list[AgentThread]:
        return [_thread(item) for item in self._data.get("threads", []) if item["engine"] in ENGINES]

    def get_thread(self, thread_id: int) -> AgentThread:
        found = next((item for item in self.list_threads() if item.id == thread_id), None)
        if not found:
            raise NotFoundError("Esta conversa não existe mais.")
        return found

    def list_messages(self, thread_id: int) -> list[AgentMessage]:
        found = self._conversations.get(thread_id)
        return [found.messages[key] for key in sorted(found.messages)] if found else []

    def limit_reached(self) -> bool:
        return bool(self._data.get("limit")) and self._data["tokens"] >= self._data["limit"]

    def get(self, thread_id: int) -> Live | None:
        found = self._conversations.get(thread_id)
        return found.live if found else None

    def _state(self, thread_id: int) -> str:
        return next((item["state"] for item in self._data.get("threads", []) if item["id"] == thread_id), "")

    def busy(self, thread_id: int) -> bool:
        if thread_id == self._watched and (live := self.get(thread_id)):
            return live.busy
        return self._state(thread_id) != ""

    def waiting(self, thread_id: int) -> bool:
        return self._state(thread_id) == "waiting"

    # What the page does

    def send(self, message: dict, done: Callable[[int], object], fail: Callable[[str], object]) -> None:
        def sent(answer: dict) -> None:
            done(int(answer["thread"]))
            self.poll()

        run_in_background(
            self,
            lambda: self.link.ask(
                self.device_id, "POST", "/agente/mensagem", message | {"over_limit": self.limit_reached()}
            ),
            sent,
            fail,
        )

    def offered(self, thread_id: int) -> str:
        found = self._conversations.get(thread_id)
        return found.reserve if found else ""

    def replace(self, thread_id: int) -> None:
        self._do("POST", "/agente/reserva", {"thread": thread_id}, lambda answer: self.replaced.emit(thread_id, int(answer["thread"])))

    def stop(self, thread_id: int) -> None:
        self._do("POST", "/agente/parar", {"thread": thread_id})

    def answer(self, thread_id: int, request: PermissionAsked, option_id: str, answers: dict | None = None) -> None:
        self._answered.add((thread_id, request.id))
        if live := self.get(thread_id):
            live.asked = [item for item in live.asked if item != request]
        self.state_changed.emit(thread_id)
        data = {"thread": thread_id, "request": request.id, "option": option_id, "answers": answers}

        def fail(error: str) -> None:
            # Without this the question would never be shown again.
            self._answered.discard((thread_id, request.id))
            self.failed.emit(error)
            self.poll()

        run_in_background(
            self,
            lambda: self.link.ask(self.device_id, "POST", "/agente/resposta", data),
            lambda _answer: self.poll(),
            fail,
        )

    def _edit(self, thread_id: int, **changes: str | int | None) -> None:
        for item in self._data.get("threads", []):
            if item["id"] == thread_id:
                item.update(changes)
        self._do("POST", f"/agente/conversa/{thread_id}", changes)

    def rename_thread(self, thread_id: int, title: str) -> None:
        if not title.strip():
            raise ValidationError("Informe um nome para a conversa.")
        self._edit(thread_id, title=title.strip())

    def set_mode(self, thread_id: int, mode: str) -> None:
        self._edit(thread_id, mode=mode)

    def set_light(self, thread_id: int, light: bool) -> None:
        self._edit(thread_id, light=light)

    def get_ready(self, project_id: int | None, engine: str, model: str, mode: str, agent: str, light: bool) -> None:
        self._prepare({"project": project_id, "engine": engine, "model": model, "mode": mode, "agent": agent, "light": light})

    def open_early(self, thread_id: int) -> None:
        if self.claude_program():
            self._prepare({"thread": thread_id})

    def _prepare(self, data: dict) -> None:
        # Only saves time, so a failure is not told.
        run_in_background(self, lambda: self._ask("POST", "/agente/preparar", data), lambda _answer: None, lambda _error: None)

    def set_model(self, thread_id: int, model: str) -> None:
        self._edit(thread_id, model=model)

    def set_agent(self, thread_id: int, agent: str) -> None:
        self._edit(thread_id, agent=agent)

    def move(self, thread_id: int, project_id: int | None) -> None:
        self._edit(thread_id, project_id=project_id)

    # These wait for the other computer, so they are called outside the interface thread.

    def _ask(self, method: str, path: str, data: dict | None = None) -> dict:
        return self.link.ask(self.device_id, method, path, data)

    def branch_thread(self, thread_id: int) -> int:
        return int(self._ask("POST", "/agente/copia", {"thread": thread_id})["thread"])

    def list_sessions(self) -> list[Session]:
        return [Session(**item) for item in self._ask("GET", "/agente/sessoes")["sessions"]]

    def bring_sessions(self, session_ids: list[str]) -> list[int]:
        # One that did not update yet only knows how to bring one.
        answer = self._ask("POST", "/agente/sessoes", {"id": session_ids[0], "ids": session_ids})
        return list(map(int, answer.get("threads") or [answer["thread"]]))

    def keep_attachment(self, name: str, data: bytes) -> str:
        return self._ask("POST", "/agente/anexo", {"name": name, "data": b64encode(data).decode()})["path"]

    def delete_thread(self, thread_id: int) -> None:
        with suppress(KeyError):
            self._data["threads"] = [item for item in self._data["threads"] if item["id"] != thread_id]
        self._do("DELETE", f"/agente/conversa/{thread_id}")

    def save_project(self, project_id: int | None, name: str, folder: str, instructions: str, agent: str = "") -> None:
        if not name.strip():
            raise ValidationError("Informe um nome para o projeto.")
        self._do(
            "POST",
            "/agente/projeto",
            {"id": project_id, "name": name, "folder": folder, "instructions": instructions, "agent": agent},
        )

    def delete_project(self, project_id: int) -> None:
        self._do("DELETE", f"/agente/projeto/{project_id}")

    def close(self, thread_id: int) -> None:
        """The other computer closes its own programs."""

    def close_project(self, project_id: int) -> None:
        pass

    def close_idle(self, **_which) -> None:
        pass


def _thread(item: dict) -> AgentThread:
    known = {key: item[key] for key in item if key in AgentThread.__dataclass_fields__}
    return AgentThread(session_id="", usage_total="", **known)


def _permission(item: dict) -> PermissionAsked:
    return PermissionAsked(
        item["id"],
        item["title"],
        item["detail"],
        tuple(Option(**option) for option in item["options"]),
        tuple(
            Question(question["text"], tuple(question["choices"]), question["many"])
            for question in item["questions"]
        ),
    )
