"""Agents that speak the Agent Client Protocol: Hermes, Grok Build and Codex.

The protocol is described at https://agentclientprotocol.com.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import replace
from itertools import count
from pathlib import PurePath

from taskfy.core.errors import TaskfyError
from taskfy.integrations.agents.bridge import QUESTIONS, Bridge
from taskfy.integrations.agents.claude_code import tool_detail, tool_title
from taskfy.integrations.agents.events import (
    Closed,
    Command,
    Event,
    Launch,
    Option,
    PermissionAsked,
    Started,
    TextDelta,
    Tokens,
    ToolFinished,
    ToolStarted,
    TurnFinished,
)
from taskfy.integrations.agents.process import JsonProcess, clean_env

OUTPUT_LIMIT = 4000
# Mode names each program uses for the same idea.
_MODES = {
    "ask": ("default", "ask", "read-only"),
    "edits": ("accept_edits", "acceptEdits", "auto-edit", "auto"),
    "plan": ("plan", "read-only"),
}
# The start of the titles that Hermes gives to its actions.
_TITLES = {
    "Approve edit: ": "Alterar arquivo: ",
    "recursive delete: ": "Apagar com tudo dentro: ",
    "terminal: ": "Comando: ",
    "write: ": "Escrever: ",
    "read: ": "Ler: ",
}
_OPTIONS = {
    "allow_once": "Permitir",
    "allow_always": "Permitir sempre nesta conversa",
    "reject_once": "Recusar",
}

ANSWER_SECONDS = 240  # Hermes gives up on a tool after 300.
SAME = "taskfy-mesma-acao"  # The choice of Taskfy itself, in place of a wide one of the program.
TITLE_LIMIT = 200


class AcpAgent:
    """`exact` is for a program whose "always" covers other actions than the one on screen.

    A folder that is not trusted may bring settings and servers that these programs start without asking, so nothing
    opens before the person agrees. `trust` keeps that answer.
    """

    def __init__(
        self,
        command: list[str],
        launch: Launch,
        emit: Callable[[Event], None],
        env: dict | None = None,
        *,
        exact: bool = False,
        trust: Callable[[], None] = lambda: None,
    ):
        self._emit = emit
        self._launch = launch
        self._command, self._env = command, env
        self._exact, self._trust = exact, trust
        self._mode = launch.mode
        self._always: set[str] = set()  # Actions allowed for the rest of the conversation, word for word.
        self._asking: dict[str, tuple[str, str]] = {}  # The action of each question, and its "only once" option.
        self._trust_question = ""
        self._ids = count(1)
        self._lock = threading.Lock()
        self._waiting: dict[int, Callable[[dict, dict | None], None]] = {}
        self._permissions: dict[str, object] = {}
        self._process: JsonProcess | None = None
        self._session_id = ""
        self._queued: list[str] = []
        self._opening = True  # History replayed while a conversation reopens is already on screen.
        self._stopping = False
        self._model = launch.model
        self._models: tuple[tuple[str, str], ...] = ()
        self._commands: tuple[Command, ...] = ()
        self._mode_ids: list[str] = []
        self._tools: dict[str, str] = {}
        self._first = bool(launch.instructions)
        # These agents run the tools of Taskfy without asking, so the tools ask through here.
        self._questions: Bridge | None = None
        if launch.trusted:
            self._start()

    def _start(self) -> None:
        self._questions = Bridge(self._ask_person, QUESTIONS) if self._launch.tools_command else None
        try:
            self._process = JsonProcess(
                self._command,
                cwd=self._launch.folder,
                env=clean_env(self._env),
                received=self._receive,
                ended=self._end,
            )
        except OSError:
            self._close_questions()
            raise
        self._request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
                "clientInfo": {"name": "taskfy", "title": "Taskfy", "version": "1"},
            },
            self._initialized,
        )

    # What Taskfy asks for

    def prompt(self, text: str) -> None:
        with self._lock:
            if not self._session_id:
                self._queued.append(text)
                waits = self._process is None and not self._trust_question
                if waits:
                    self._trust_question = f"pasta-{secrets.token_hex(8)}"
        if not self._session_id:
            if waits:
                self._ask_trust()
            return
        self._stopping = False
        blocks = [{"type": "text", "text": text}]
        if self._first and not self._launch.session_id:
            # The protocol has no place for instructions, so they open the conversation.
            blocks.insert(0, {"type": "text", "text": f"<instrucoes>\n{self._launch.instructions}\n</instrucoes>"})
        self._first = False
        self._request("session/prompt", {"sessionId": self._session_id, "prompt": blocks}, self._finished)

    def _ask_trust(self) -> None:
        detail = (
            f"{self._launch.folder}\n\nEsta pasta traz configurações ou regras próprias para agentes. O programa pode"
            " obedecer a elas e abrir o que elas pedirem, sem perguntar. Abra só se você sabe de onde a pasta veio."
        )
        options = (Option("allow", "Confio nesta pasta"), Option("deny", "Não abrir", False))
        self._emit(PermissionAsked(self._trust_question, "Confiar na pasta deste projeto?", detail, options))

    def _trust_answered(self, agreed: bool) -> None:
        self._trust_question = ""
        if not agreed:
            self._queued.clear()
            self._emit(TurnFinished(error="A conversa não foi aberta, porque você não confiou na pasta do projeto."))
            return
        self._trust()
        try:
            self._start()
        except OSError as exc:
            self._emit(Closed(f"Não foi possível abrir o programa do agente: {exc}"))

    def stop(self) -> None:
        if not self._process:
            return
        self._stopping = True
        for request_id in list(self._permissions):
            self.answer(request_id, "")
        self._process.send(
            {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self._session_id}}
        )

    def set_mode(self, mode: str) -> None:
        """Also while the program opens: the last choice is applied when it is ready."""
        self._mode = mode
        if self._session_id:
            self._apply_mode(mode)

    def _apply_mode(self, mode: str) -> None:
        wanted = next((name for name in _MODES.get(mode, ()) if name in self._mode_ids), "")
        if not wanted and mode != "ask":
            # Without the mode that was asked for, the one that asks is the safe one. It may not keep the one before.
            self._apply_mode("ask")
            return
        if wanted:
            self._request(
                "session/set_mode",
                {"sessionId": self._session_id, "modeId": wanted},
                lambda _result, error: self._mode_answered(mode, error),
            )

    def _mode_answered(self, mode: str, error: dict | None) -> None:
        if not error:
            return
        if mode != "ask":
            self._apply_mode("ask")
        else:
            self._fail({"message": "O agente não aceitou o modo em que ele pergunta antes de agir, e foi fechado."})

    def set_model(self, model: str) -> None:
        if not self._session_id:
            self._launch = replace(self._launch, model=model)
        elif model:
            self._request("session/set_model", {"sessionId": self._session_id, "modelId": model})
            self._model = model

    def answer(self, request_id: str, option_id: str, answers: dict[str, str] | None = None) -> None:
        if request_id and request_id == self._trust_question:
            self._trust_answered(option_id == "allow")
            return
        waiting = self._permissions.pop(request_id, None)
        action, once = self._asking.pop(request_id, ("", ""))
        if option_id == SAME:
            self._always.add(action)
            option_id = once
        if waiting is None:
            return
        if isinstance(waiting, Future):
            waiting.set_result(option_id == "allow")
            return
        outcome = {"outcome": "selected", "optionId": option_id} if option_id else {"outcome": "cancelled"}
        self._reply(waiting, {"outcome": outcome})

    def _ask_person(self, tool: str, fields: dict) -> str:
        """Called by the tool, which waits in its own process."""
        if self._mode != "plan" and self._launch.may(tool, fields):
            return "sim"  # The person already said so, for everything but planning.
        # An id that never repeats: a device that still shows an old question cannot answer a new one with it.
        request_id, answer = f"taskfy-{secrets.token_hex(8)}", Future()
        self._permissions[request_id] = answer
        name = f"mcp__taskfy__{tool}"
        options = (Option("allow", "Permitir"), Option("deny", "Recusar", False))
        self._emit(PermissionAsked(request_id, tool_title(name, fields), tool_detail(fields), options))
        try:
            allowed = answer.result(timeout=ANSWER_SECONDS)
        except FutureTimeout:
            self._permissions.pop(request_id, None)
            raise TaskfyError("O usuário não respondeu a tempo. Nada foi feito.") from None
        if not allowed:
            raise TaskfyError("O usuário não autorizou esta ação.")
        return "sim"

    def _close_questions(self) -> None:
        for request_id in [key for key, value in self._permissions.items() if isinstance(value, Future)]:
            self.answer(request_id, "")
        if self._questions:
            self._questions.close()

    def close(self) -> None:
        self._close_questions()
        if self._process:
            self._process.close()

    def _request(self, method: str, params: dict, done: Callable[[dict, dict | None], None] | None = None) -> None:
        number = next(self._ids)
        if done:
            self._waiting[number] = done
        self._process.send({"jsonrpc": "2.0", "id": number, "method": method, "params": params})

    def _reply(self, number: object, result: dict) -> None:
        self._process.send({"jsonrpc": "2.0", "id": number, "result": result})

    # Opening

    def _initialized(self, result: dict, error: dict | None) -> None:
        if error:
            self._fail(error)
            return
        launch = self._launch
        params: dict = {"cwd": launch.folder, "mcpServers": []}
        if launch.tools_command:
            command, *rest = launch.tools_command
            env = [{"name": name, "value": value} for name, value in (launch.tools_env | self._questions.env()).items()]
            params["mcpServers"] = [{"name": "taskfy", "command": command, "args": rest, "env": env}]
        abilities = result.get("agentCapabilities") or {}
        method = "session/new"
        if launch.session_id:
            if (abilities.get("sessionCapabilities") or {}).get("resume") is not None:
                method = "session/resume"
            elif abilities.get("loadSession"):
                method = "session/load"
            if method != "session/new":
                params["sessionId"] = launch.session_id
        self._request(method, params, self._opened)

    def _opened(self, result: dict, error: dict | None) -> None:
        if error:
            self._fail(error)
            return
        models = result.get("models") or {}
        self._models = tuple(
            (item["modelId"], item.get("name") or item["modelId"])
            for item in models.get("availableModels") or []
            if item.get("modelId")
        )
        modes = result.get("modes") or {}
        self._mode_ids = [str(item.get("id")) for item in modes.get("availableModes") or []]
        with self._lock:
            self._session_id = result.get("sessionId") or self._launch.session_id
            queued, self._queued = self._queued, []
        self._opening = False
        current = models.get("currentModelId") or ""
        if self._launch.model and self._launch.model != current:
            self.set_model(self._launch.model)
        self._model = self._launch.model or current
        self._apply_mode(self._mode)
        self._announce()
        for text in queued:
            self.prompt(text)

    def _announce(self) -> None:
        self._emit(Started(self._session_id, self._model, self._models, self._commands))

    # What the program says

    def _receive(self, message: dict) -> None:
        if "method" in message:
            params = message.get("params") or {}
            if message["method"] == "session/update":
                self._update(params.get("update") or {})
            elif message["method"] == "session/request_permission" and "id" in message:
                self._asked(message["id"], params)
            elif "id" in message:
                error = {"code": -32601, "message": "Não suportado pelo Taskfy."}
                self._process.send({"jsonrpc": "2.0", "id": message["id"], "error": error})
        elif done := self._waiting.pop(message.get("id"), None):
            done(message.get("result") or {}, message.get("error"))

    def _update(self, update: dict) -> None:
        kind = update.get("sessionUpdate")
        if kind == "available_commands_update":
            self._commands = tuple(
                Command(item["name"], item.get("description") or "")
                for item in update.get("availableCommands") or []
                if item.get("name")
            )
            if self._session_id:
                self._announce()
        elif self._opening:
            return
        elif kind == "agent_message_chunk":
            self._emit(TextDelta((update.get("content") or {}).get("text") or ""))
        elif kind == "tool_call":
            tool_id = str(update.get("toolCallId"))
            self._tools[tool_id] = _title(update.get("title") or "Ferramenta")
            self._emit(ToolStarted(tool_id, self._tools[tool_id], _content(update)))
            self._close_tool(tool_id, update)
        elif kind == "tool_call_update":
            self._close_tool(str(update.get("toolCallId")), update)

    def _close_tool(self, tool_id: str, update: dict) -> None:
        if update.get("status") in {"completed", "failed"} and self._tools.pop(tool_id, None):
            self._emit(ToolFinished(tool_id, update["status"] == "completed", _content(update)[:OUTPUT_LIMIT]))

    def _asked(self, number: object, params: dict) -> None:
        call = params.get("toolCall") or {}
        title = _title(call.get("title") or "O agente quer executar uma ação")
        detail = _full(call)
        action = json.dumps([call.get("title"), call.get("kind"), detail], ensure_ascii=False)
        if self._is_kept(action):
            no = next((str(o.get("optionId")) for o in params.get("options") or [] if o.get("kind") == "reject_once"), "")
            self._reply(number, {"outcome": {"outcome": "selected", "optionId": no} if no else {"outcome": "cancelled"}})
            return
        once = next((str(o.get("optionId")) for o in params.get("options") or [] if o.get("kind") == "allow_once"), "")
        if once and action in self._always:
            self._reply(number, {"outcome": {"outcome": "selected", "optionId": once}})
            return
        options = []
        for item in params.get("options") or []:
            kind = str(item.get("kind") or "")
            lasting = kind.endswith("_always") and "session" not in str(item.get("optionId"))
            if lasting or kind == "reject_always":
                continue  # A choice that outlives the conversation could not be undone from Taskfy.
            if self._exact and kind == "allow_always":
                if once:
                    options.append(Option(SAME, "Permitir sempre esta mesma ação"))
                continue
            text = _OPTIONS.get(kind) or str(item.get("name") or item.get("optionId"))
            options.append(Option(str(item.get("optionId")), text, kind.startswith("allow")))
        request_id = f"acp-{secrets.token_hex(8)}"
        self._permissions[request_id] = number
        self._asking[request_id] = (action, once)
        self._emit(PermissionAsked(request_id, title, detail, tuple(options)))

    def _is_kept(self, action: str) -> bool:
        """Whether an action names a file that is only of the person. These programs read many files without asking, and
        the protocol has no list of forbidden ones, so this only stops what they do ask about."""
        said = _plain(action)
        # A command may name a file from its own folder. The name of a folder alone could be anything.
        return any(_plain(path) in said or (PurePath(path).suffix and _plain(PurePath(path).name) in said) for path in self._launch.kept)

    def _finished(self, result: dict, error: dict | None) -> None:
        self._permissions.clear()
        self._asking.clear()
        self._tools.clear()
        if error:
            stopped, self._stopping = self._stopping, False
            text, login = _reason(error)
            self._emit(TurnFinished(error="" if stopped else text, stopped=stopped, needs_login=login))
            return
        usage = result.get("usage") or {}
        cached = int(usage.get("cachedReadTokens") or 0)
        tokens = Tokens(
            self._model,
            max(0, int(usage.get("inputTokens") or 0) - cached),
            int(usage.get("outputTokens") or 0),
            cached,
        )
        stopped = self._stopping or result.get("stopReason") == "cancelled"
        self._stopping = False
        self._emit(TurnFinished((tokens,) if usage else (), cumulative=True, stopped=stopped))

    def _fail(self, error: dict) -> None:
        text, login = _reason(error)
        self._emit(TurnFinished(error=text, needs_login=login))
        self.close()

    def _end(self, error: str) -> None:
        self._close_questions()
        self._emit(Closed(error))


def _reason(error: dict) -> tuple[str, bool]:
    if error.get("code") == -32000:
        return "Este agente pede que você entre na conta dele antes.", True
    data = error.get("data")
    detail = data.get("details") or data.get("message") if isinstance(data, dict) else data
    text = str(error.get("message") or "O agente não concluiu a resposta.")
    return (f"{text}: {detail}" if detail else text)[:500], False


def _plain(text: str) -> str:
    return re.sub(r"[\\\\/]+", "/", text).casefold()


def _title(text: object) -> str:
    title = (str(text).splitlines() or [""])[0][:TITLE_LIMIT]
    if title.startswith("mcp__"):
        return tool_title(title, {})
    for english, portuguese in _TITLES.items():
        if title.startswith(english):
            return portuguese + title.removeprefix(english)
    return title


def _full(call: dict) -> str:
    """Everything the program says about an action, for who has to approve it."""
    parts = [_content(call)]
    title, raw = str(call.get("title") or ""), call.get("rawInput")
    if len(title) > TITLE_LIMIT or len(title.splitlines()) > 1:
        parts.insert(0, title)
    if raw:
        text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, indent=2)
        if text not in parts:
            parts.append(text)
    return "\n\n".join(part for part in parts if part)


def _content(call: dict) -> str:
    parts = []
    for item in call.get("content") or []:
        if item.get("type") == "diff":
            before = f"\n\nAntes:\n{item['oldText']}" if item.get("oldText") else ""
            parts.append(f"{item.get('path', '')}{before}\n\nDepois:\n{item.get('newText') or ''}")
        elif text := (item.get("content") or {}).get("text"):
            parts.append(str(text))
    raw = call.get("rawInput")
    if not parts and raw:
        parts.append(raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, indent=2))
    return "\n".join(parts)
