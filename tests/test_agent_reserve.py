"""Light conversations, programs opened early, and the AIs that take the place of Claude. No AI is called here."""

from __future__ import annotations

import http.server
import json
import threading
import zipfile
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.services import agent_service
from taskfy.core.services.agent_service import GEMINI_KEY, GEMINI_REFUSALS, LIGHT
from taskfy.integrations.agents import claude_code, local_model
from taskfy.integrations.agents.chat import CHAT_TOOLS, ChatAgent, ChatServer
from taskfy.integrations.agents.claude_code import ClaudeAgent
from taskfy.integrations.agents.events import (
    Closed,
    Launch,
    PermissionAsked,
    PermissionWithdrawn,
    Started,
    TextBlock,
    ToolFinished,
    ToolStarted,
    TurnFinished,
)
from taskfy.integrations.agents.local_model import LocalModel
from taskfy.integrations.agents.tools_server import TOOLS
from taskfy.integrations.catalogs import client
from taskfy.integrations.speech.whisper import Package
from taskfy.ui.agent_remote import ALLOWED
from tests.test_agent import (  # noqa: F401
    claude_home,
    other,
    page,
    press,
    roles,
    service,
    services,
    start,
    tell,
    until,
    wait_for,
    window,
)

KEY = "AIzaSy-chave-de-teste-123456"


def piece(**delta) -> dict:
    return {"choices": [{"delta": delta}]}


def tool_call(name: str, fields: dict, **more) -> dict:
    return {"index": 0, "id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(fields)}} | more


@pytest.fixture()
def chat():
    """A server that speaks as Gemini and llama.cpp do. `answers` holds what it says to each request."""
    answers, asked = [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            asked.append((json.loads(self.rfile.read(int(self.headers["Content-Length"]))), self.headers["Authorization"]))
            answer = answers.pop(0)
            if isinstance(answer, int):
                self.send_response(answer)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            for item in answer:
                if isinstance(item, threading.Event):
                    self.wfile.flush()
                    item.wait(10)
                else:
                    self.wfile.write(f"data: {json.dumps(item)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_address[1]}"
    yield SimpleNamespace(answers=answers, asked=asked, server=ChatServer("O Gemini", address, "leve", KEY, refusals=GEMINI_REFUSALS))
    server.shutdown()
    server.server_close()


def talk(chat, tools=lambda name, fields: "Feito.", history=(), may=lambda tool, fields: False):
    events = []
    agent = ChatAgent(lambda: chat.server, Launch(".", instructions="Guia", tools=tools, may=may), events.append, list(history), lambda: "Agora é domingo")
    return agent, events


def ended(events: list) -> TurnFinished:
    return wait_for(lambda: next((item for item in events if isinstance(item, TurnFinished)), None))


# The chat of Gemini and of the light model


def test_a_chat_runs_a_tool_and_sends_back_what_came_with_it(chat):
    signed = {"google": {"thought_signature": "abc"}}
    first = tool_call("listar_tarefas", {"situacao": "hoje"}, extra_content=signed)
    chat.answers += [
        [piece(tool_calls=[first]), {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 5}}],
        [piece(content="Você tem "), piece(content="uma tarefa."), {"choices": [], "usage": {"prompt_tokens": 80, "completion_tokens": 9, "prompt_tokens_details": {"cached_tokens": 40}}}],
    ]
    used = []
    agent, events = talk(chat, lambda name, fields: used.append((name, fields)) or "7: Pagar a luz", [{"role": "user", "content": "Oi"}, {"role": "assistant", "content": "Olá"}])
    agent.prompt("O que tenho hoje?\n\nArquivos anexados:\n- C:\\Users\\pessoa\\a.txt")
    end = ended(events)
    assert not end.error and used == [("listar_tarefas", {"situacao": "hoje"})]
    assert [item.text for item in events if isinstance(item, TextBlock)] == ["Você tem uma tarefa."]
    assert (end.usage[0].input, end.usage[0].output, end.usage[0].cached) == (90, 14, 40)
    body, key = chat.asked[1]
    assert key == f"Bearer {KEY}"
    assert [item["role"] for item in body["messages"]] == ["system", "user", "assistant", "user", "assistant", "tool"]
    assert body["messages"][3]["content"] == "O que tenho hoje?\n\n(Agora é domingo)"
    assert body["messages"][4]["tool_calls"][0]["extra_content"] == signed
    assert body["messages"][5]["content"] == "7: Pagar a luz"
    assert "a.txt" not in json.dumps(chat.asked[0])


def test_a_chat_only_gets_commands_and_the_schedule(chat):
    known = {item["name"] for item in TOOLS}
    assert set(CHAT_TOOLS) <= known
    chat.answers += [[piece(tool_calls=[tool_call("ler_email", {})])], [piece(content="Não posso.")]]
    used = []
    agent, events = talk(chat, lambda *call: used.append(call) or "x")
    agent.prompt("Leia meu e-mail")
    ended(events)
    assert not used and "não existe" in chat.asked[1][0]["messages"][-1]["content"]
    offered = {item["function"]["name"] for item in chat.asked[0][0]["tools"]}
    assert offered == set(CHAT_TOOLS)
    assert not any(word in name for name in offered for word in ("email", "gasto", "nota", "arquivo", "lembr", "tela_")), offered


def test_a_chat_asks_before_what_can_lose_something(chat):
    turn = [[piece(tool_calls=[tool_call("energia", {"acao": "desligar"})])], [piece(content="Certo.")]]
    used = []
    agent, events = talk(chat, lambda *call: used.append(call) or "Feito.")
    chat.answers += [*turn, *turn]
    agent.prompt("Desligue o computador")
    asked = wait_for(lambda: next((item for item in events if isinstance(item, PermissionAsked)), None))
    assert not used and "always" not in {option.id for option in asked.options}
    agent.answer(asked.id, "deny")
    ended(events)
    assert not used and [item.ok for item in events if isinstance(item, ToolFinished)] == [False]
    events.clear()
    agent.prompt("Desligue")
    wait_for(lambda: any(isinstance(item, PermissionAsked) for item in events))
    agent.stop()
    assert ended(events).stopped and not used
    assert any(isinstance(item, PermissionWithdrawn) for item in events)


def test_a_chat_that_repeats_itself_is_stopped_and_does_not_act_twice(chat):
    chat.answers += [[piece(tool_calls=[tool_call("criar_tarefa", {"texto": "Pão"})])] for _ in range(4)]
    used = []
    agent, events = talk(chat, lambda *call: used.append(call) or "Criada.", may=lambda *_: True)
    agent.prompt("Crie a tarefa pão")
    assert not ended(events).error and len(used) == 1 and len(chat.asked) == 2
    assert [item.text for item in events if isinstance(item, TextBlock)] == ["Criada."]


def test_wrong_fields_go_back_to_the_model(chat):
    def broken(_name, fields):
        return fields["texto"]

    chat.answers += [[piece(tool_calls=[tool_call("criar_tarefa", {})])], [piece(content="Qual é a tarefa?")]]
    agent, events = talk(chat, broken, may=lambda *_: True)
    agent.prompt("Crie uma tarefa")
    assert not ended(events).error
    assert "faltando" in chat.asked[1][0]["messages"][-1]["content"]


@pytest.mark.parametrize(("code", "said"), [(429, "limite gratuito"), (403, "chave"), (500, "erro 500")])
def test_a_refusal_is_said_in_words_and_forgotten(chat, code, said):
    chat.answers += [code, [piece(content="Oi")]]
    agent, events = talk(chat)
    agent.prompt("Um")
    assert said in ended(events).error
    events.clear()
    agent.prompt("Dois")
    assert not ended(events).error
    assert [item["content"].split("\n")[0] for item in chat.asked[1][0]["messages"]] == ["Guia", "Dois"]


def test_a_chat_stops_while_it_answers(chat):
    hold = threading.Event()
    chat.answers.append([piece(content="Era uma vez"), hold])
    agent, events = talk(chat)
    agent.prompt("Conte uma história")
    wait_for(lambda: len(events) > 1)
    agent.stop()
    assert ended(events).stopped
    hold.set()
    agent.close()
    assert isinstance(events[-1], Closed)


# Claude: light conversations and tools in the same process


def arguments(tmp_path, monkeypatch, launch: Launch) -> tuple[list[str], dict]:
    monkeypatch.setattr(claude_code, "USER_SETTINGS", tmp_path / "settings.json")
    (tmp_path / "settings.json").write_text('{"permissions": {"deny": ["Read(D:/segredo/**)"], "ask": ["WebFetch"], "allow": ["Read"]}}', encoding="utf-8")
    agent = object.__new__(ClaudeAgent)
    agent._files = SimpleNamespace(name=str(tmp_path))
    found = agent._arguments(launch)
    return found, json.loads((tmp_path / "ajustes.json").read_text(encoding="utf-8"))["permissions"]


def test_a_light_conversation_leaves_the_rest_out_but_keeps_what_the_person_forbade(tmp_path, monkeypatch):
    found, rules = arguments(tmp_path, monkeypatch, Launch(str(tmp_path), light=True, tools=lambda *_: ""))
    assert "--strict-mcp-config" in found and "--disable-slash-commands" in found
    assert found[found.index("--setting-sources") + 1] == ""
    assert "Bash" not in found[found.index("--tools") + 1]
    assert "Read(D:/segredo/**)" in rules["deny"] and "WebFetch" in rules["ask"] and "allow" not in rules
    assert json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8")) == {"mcpServers": {"taskfy": {"type": "sdk", "name": "taskfy"}}}
    found, _rules = arguments(tmp_path, monkeypatch, Launch(str(tmp_path)))
    assert "--tools" not in found and "--strict-mcp-config" not in found


def test_a_light_conversation_sends_short_instructions(tmp_path, monkeypatch):
    """What every message of a light conversation carries. Measure again before letting it grow."""
    assert len(claude_code.LIGHT_RULES) < 1500
    launch = Launch(str(tmp_path), light=True, instructions="Seu nome é Irmã Olho.")
    found, _rules = arguments(tmp_path, monkeypatch, launch)
    said = (tmp_path / "instrucoes.md").read_text(encoding="utf-8")
    assert "--system-prompt-file" in found and said == f"{claude_code.LIGHT_RULES}\n\nSeu nome é Irmã Olho."
    # An agent of the person, and a complete conversation, keep the text of Claude Code.
    for complete in (replace(launch, agent="professor"), replace(launch, light=False)):
        found, _rules = arguments(tmp_path, monkeypatch, complete)
        assert "--append-system-prompt-file" in found and "--system-prompt-file" not in found
        assert (tmp_path / "instrucoes.md").read_text(encoding="utf-8") == "Seu nome é Irmã Olho."


def test_which_conversations_start_light(service, tmp_path):  # noqa: F811
    project = service.save_project(None, "Site", str(tmp_path), "")
    assert service.starts_light()
    assert not service.starts_light(project) and not service.starts_light(engine="gemini") and not service.starts_light(agent="revisor")
    assert service.create_thread(None, "claude", "Oi", "", "ask").light
    service.settings.set_bool(LIGHT, False)
    assert not service.create_thread(None, "claude", "Oi", "", "ask").light


def test_the_program_opens_before_the_first_message(window, page):  # noqa: F811
    opened = page.service.agents_opened
    page.runner.drop_ready()
    opened.clear()
    page.runner.get_ready(None, "claude", "", "ask", "", True)
    page.runner.get_ready(None, "claude", "", "ask", "", True)
    assert len(opened) == 1 and not opened[0].calls
    opened[0].emit(Started("s9", "opus"))
    thread = page.service.create_thread(None, "claude", "Oi", "", "ask", light=True)
    page.runner.send(thread, "Oi")
    assert len(opened) == 1 and opened[0].calls == [("prompt", "Oi")]
    assert page.service.get_thread(thread.id).session_id == "s9"
    tell(opened[0], TextBlock("Olá"), TurnFinished())
    assert [item.text for item in page.service.list_messages(thread.id)] == ["Oi", "Olá"]
    page.runner.get_ready(None, "claude", "", "ask", "", True)
    page.runner.send(page.service.create_thread(None, "claude", "Oi", "outro", "ask", light=True), "Oi")
    assert len(opened) == 3  # Another model needs another program.


def test_the_free_mode_is_never_opened_early(window, page):  # noqa: F811
    page.runner.drop_ready()
    page.service.agents_opened.clear()
    page.runner.get_ready(None, "claude", "", "free", "", False)
    page.runner.get_ready(None, "hermes", "", "ask", "", False)
    assert not page.service.agents_opened


def test_a_skill_makes_the_conversation_complete(window, page):  # noqa: F811
    agent = start(page)
    tell(agent, TurnFinished())
    assert page.service.get_thread(page.thread_id).light
    again = start(page, "/pdf leia")
    assert again is not agent and ("close",) in agent.calls
    assert not page.service.get_thread(page.thread_id).light


# The reserve


@pytest.fixture()
def reserve(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(window.services.agent_service, "_program", lambda key: "x" if key in {"claude", "gemini"} else "")
    monkeypatch.setattr(window.services.agent_service, "claude_in_reach", lambda: True)


OVER = TurnFinished(cumulative=True, error="O limite do plano acabou.", unavailable=True)


def test_the_reserve_waits_for_the_person(window, page, reserve):  # noqa: F811
    agent = start(page, "Assunto particular")
    tell(agent, TurnFinished())
    start(page, "Toque uma música\n\nArquivos anexados:\n- C:\\a.txt")
    opened = len(page.service.agents_opened)
    tell(agent, OVER)
    first = page.thread_id
    assert len(page.service.agents_opened) == opened  # Nothing goes to another AI by itself.
    press(page, "Usar Gemini nesta pergunta")
    assert page.thread_id != first and page.engine == "gemini"
    assert page.service.agents_opened[-1].calls == [("prompt", "Toque uma música")]
    assert roles(page) == [("user", "Toque uma música")]
    assert "Gemini assumiu" in page.service.list_messages(first)[-1].text


def test_the_reserve_answers_alone_only_when_allowed(window, page, reserve):  # noqa: F811
    page.service.settings.set_bool(agent_service.RESERVE_ALONE, True)
    first = start(page, "Que horas são?")
    tell(first, OVER)
    assert page.service.agents_opened[-1].calls == [("prompt", "Que horas são?")]
    page.new_conversation()
    second = start(page, "Apague a tarefa 3")
    count = len(page.service.agents_opened)
    tell(second, ToolStarted("t", "Apagar"), ToolFinished("t", True, ""), OVER)
    assert len(page.service.agents_opened) == count  # It had already acted, so the person decides.
    assert page.runner.offered(page.thread_id) == "gemini"


def test_an_ordinary_error_calls_no_reserve(window, page, reserve):  # noqa: F811
    agent = start(page, "Oi")
    tell(agent, TurnFinished(error="A pasta não existe."))
    assert not page.runner.offered(page.thread_id) and not page.reserve_button.isVisible()


def test_without_internet_the_person_does_not_wait_for_claude(window, page, reserve, monkeypatch):  # noqa: F811
    monkeypatch.setattr(page.service, "claude_in_reach", lambda: False)
    monkeypatch.setattr(page.service, "_program", lambda key: "x" if key in {"claude", "local"} else "")
    monkeypatch.setattr(page.service.places, "reachable", lambda: True)
    start(page, "Abra o Spotify")
    until(lambda: page.runner.offered(page.thread_id) == "local")
    assert "Sem internet" in roles(page)[-1][1] and not page.runner.busy(page.thread_id)


def test_the_light_model_works_with_the_internet_off(services, monkeypatch):  # noqa: F811
    service = services.agent_service  # noqa: F811
    monkeypatch.setattr(service, "_program", lambda key: "x" if key in {"gemini", "local"} else "")
    monkeypatch.setattr(service.places, "reachable", lambda: True)
    assert service.reserve() == "gemini"
    monkeypatch.setattr(service, "require_online", lambda engine="": None if engine == "local" else (_ for _ in ()).throw(IntegrationUnavailableError("Desligada.")))
    assert service.reserve() == "local"


def test_another_computer_uses_the_reserve_and_opens_early(page, services, other, reserve):  # noqa: F811
    services.agent_service.settings.set(ALLOWED, "true")
    services.agent_service.settings.set_bool(agent_service.CLAUDE_READY, True)
    other.use_computer(other.link.devices()[0].device_id, "Sala")
    until(lambda: other.remote.ready)
    page.runner.drop_ready()
    other._open_ahead()
    until(lambda: page.runner._ready)
    opened = len(services.agent_service.agents_opened)
    other.composer.setPlainText("Toque uma música")
    other.send()
    until(lambda: other.thread_id)
    assert len(services.agent_service.agents_opened) == opened
    assert other.service.get_thread(other.thread_id).light
    tell(services.agent_service.agents_opened[-1], OVER)
    until(lambda: other.reserve_button.isVisible())
    press(other, "Usar Gemini nesta pergunta")
    until(lambda: other.engine == "gemini")
    assert ("prompt", "Toque uma música") in services.agent_service.agents_opened[-1].calls


def test_the_key_of_gemini_is_hidden_and_checked(service):  # noqa: F811
    for wrong in ("", "curta", "chave com espaço e mais letras"):
        with pytest.raises(ValidationError):
            service.save_gemini(wrong, "gemini-3.5-flash-lite")
    service.save_gemini(KEY, "gemini-3.8-flash")
    assert service._program("gemini") and service._gemini().model == "gemini-3.8-flash"
    assert KEY not in (service.settings.get(GEMINI_KEY) or "")
    service.save_gemini("", "gemini-3.5-flash-lite")
    assert service._gemini().key == KEY
    service.remove_gemini()
    assert not service._program("gemini")


def test_the_notice_comes_before_the_key(window, page):  # noqa: F811
    from taskfy.ui.components.form_dialog import FormDialog
    from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog

    page.panels["connections"].connect_gemini()
    notice = window.findChildren(ConfirmDialog)[-1]
    assert not window.findChildren(FormDialog)
    press(notice, "Entendi, continuar")
    until(lambda: window.findChildren(FormDialog))


# The files of the light model


@pytest.fixture()
def packages(tmp_path, monkeypatch):
    source = tmp_path / "origem"
    source.mkdir()
    with zipfile.ZipFile(source / "programa.zip", "w") as package:
        for name in ("llama-server.exe", "ggml.dll", "outro.exe"):
            package.writestr(name, "x")
    (source / "modelo").write_bytes(b"m" * 5000)
    found = [Package(name, (source / name).stat().st_size, sha256((source / name).read_bytes()).hexdigest()) for name in ("programa.zip", "modelo")]
    monkeypatch.setattr(local_model, "PROCESSOR", found[0])
    monkeypatch.setattr(local_model, "MODELS", (replace(local_model.MODELS[0], file=found[1]),))
    monkeypatch.setattr(local_model.time, "sleep", lambda _seconds: None)
    cuts = [2]

    def download(name, target, progress, resume):
        data = (source / name).read_bytes()
        have = target.stat().st_size if target.exists() else 0
        end = len(data)
        if name == "modelo" and cuts[0]:
            cuts[0] -= 1
            end = have + 1000
        with target.open("ab") as file:
            file.write(data[have:end])
        progress(end * 100 // len(data))
        if end < len(data):
            raise ValidationError("O download foi interrompido.")

    monkeypatch.setattr(client, "download", download)
    return source


def test_the_light_model_goes_on_after_a_cut_and_is_removed(packages, tmp_path):
    model, folder = LocalModel(lambda: None), tmp_path / "modelo de IA"
    assert model.install(folder) and model.ready(folder)
    assert {item.name for item in folder.iterdir()} == {"llama-server.exe", "ggml.dll", "modelo.gguf", "instalado.json"}
    (folder / "meu.txt").write_text("fica", encoding="utf-8")
    assert model.install(folder) and (folder / "meu.txt").exists()  # Another one in its place.
    model.remove(folder)
    assert [item.name for item in folder.iterdir()] == ["meu.txt"]


def test_a_changed_model_is_not_installed(packages, tmp_path):
    (packages / "modelo").write_bytes(b"z" * 5000)
    folder = tmp_path / "modelo de IA"
    with pytest.raises(ValidationError, match="não confere"):
        LocalModel(lambda: None).install(folder)
    assert not folder.exists()


def test_the_model_does_not_take_a_folder_with_other_files(packages, tmp_path):
    (tmp_path / "Fotos").mkdir()
    (tmp_path / "Fotos" / "a.jpg").write_bytes(b"1")
    with pytest.raises(ValidationError, match="outros arquivos"):
        LocalModel(lambda: None).install(tmp_path / "Fotos")
    assert (tmp_path / "Fotos" / "a.jpg").exists()


def test_a_download_goes_on_from_where_it_stopped(tmp_path, monkeypatch):
    data = bytes(range(256)) * 40

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            begin = int((self.headers["Range"] or "bytes=0-")[6:-1])
            partial = begin and self.path == "/parte"
            rest = data[begin:] if partial else data
            self.send_response(206 if partial else 200)
            self.send_header("Content-Length", str(len(rest)))
            self.end_headers()
            self.wfile.write(rest)

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for path in ("/parte", "/inteiro"):  # A server may ignore what was asked and send everything.
            target = tmp_path / path[1:]
            target.write_bytes(data[:3000])
            client.download(address + path, target, resume=True, home=address)
            assert target.read_bytes() == data
    finally:
        server.shutdown()
        server.server_close()


def test_a_light_model_stops_when_the_action_is_done(chat):
    chat.server = replace(chat.server, brief=True)
    chat.answers.append([piece(tool_calls=[tool_call("ajustar_som", {"volume": 30})])])
    agent, events = talk(chat, lambda *_: "Som do computador em 30%.")
    agent.prompt("Abaixe o volume")
    assert not ended(events).error and len(chat.asked) == 1
    assert [item.text for item in events if isinstance(item, TextBlock)] == ["Som do computador em 30%."]


def test_an_invented_id_changes_nothing(chat):
    chat.server = replace(chat.server, brief=True)
    chat.answers += [
        [piece(tool_calls=[tool_call("concluir_tarefa", {"id": 1})])],
        [piece(tool_calls=[tool_call("listar_tarefas", {})])],
        [piece(tool_calls=[tool_call("concluir_tarefa", {"id": 8})])],
    ]
    used = []
    agent, events = talk(chat, lambda *call: used.append(call) or "8: Comprar pão", may=lambda *_: True)
    agent.prompt("Já comprei pão")
    assert not ended(events).error and used == [("listar_tarefas", {}), ("concluir_tarefa", {"id": 8})]
