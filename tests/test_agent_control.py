"""How far the agent may go: modes, permissions for a conversation, the screen, MCP servers and the plan limits."""

from __future__ import annotations

import base64
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services.agent_service import FREE, SCREEN
from taskfy.integrations.agents.claude_code import (
    ALWAYS_ASK,
    TASKFY_ASKS,
    ClaudeAgent,
    ask_rules,
    lasting_rules,
)
from taskfy.integrations.agents.events import (
    Launch,
    Limit,
    LimitsSeen,
    PermissionAsked,
    Started,
    TurnFinished,
)
from taskfy.integrations.agents.limits import passed, read_answer, read_event, warning
from taskfy.integrations.agents.servers import ClaudeServers, read_list
from taskfy.integrations.agents.tools_screen import IMAGE
from taskfy.integrations.agents.tools_server import respond
from taskfy.integrations.system import screen
from taskfy.ui.agent_remote import ALLOWED
from tests.test_agent import (  # noqa: F401
    SESSION,
    claude_home,
    other,
    page,
    press,
    service,
    services,
    start,
    tell,
    until,
    window,
    write_session,
)

LATER = (datetime.now(UTC) + timedelta(hours=2)).isoformat(timespec="seconds")


@pytest.fixture()
def hands(window):  # noqa: F811
    window.services.settings_service.set_bool(SCREEN, True)
    yield window.agent_hands
    window.agent_hands.sign.hide()


def from_outside(work):
    """The tools are used from a thread of the bridge, while the window goes on working."""
    from threading import Thread

    found: list = []

    def run() -> None:
        try:
            found.append(work())
        except Exception as exc:
            found.append(exc)

    Thread(target=run, daemon=True).start()
    until(lambda: found)
    if isinstance(found[0], Exception):
        raise found[0]
    return found[0]


# Modes


def test_what_each_mode_always_asks():
    assert ask_rules("ask") == ask_rules("edits") == ask_rules("plan") == ALWAYS_ASK
    assert ask_rules("auto") == TASKFY_ASKS and ask_rules("free") == []


@pytest.mark.parametrize(("mode", "name", "asked"), [("ask", "manual", ALWAYS_ASK), ("auto", "auto", TASKFY_ASKS), ("free", "bypassPermissions", [])])
def test_the_mode_reaches_claude_code(monkeypatch, tmp_path, mode, name, asked):
    opened = []
    monkeypatch.setattr(
        "taskfy.integrations.agents.claude_code.JsonProcess",
        lambda command, **_other: opened.append(command) or type("P", (), {"send": lambda *_: None})(),
    )
    agent = ClaudeAgent("claude", Launch(str(tmp_path), mode=mode, chrome=True, kept=(r"D:\Aulas\Aula 1.mp4",)), lambda event: None)
    [command] = opened
    assert command[command.index("--permission-mode") + 1] == name and "--chrome" in command
    settings = json.loads(Path(command[command.index("--settings") + 1]).read_text(encoding="utf-8"))
    assert settings["permissions"] == {"ask": asked, "deny": ["Read(//d/Aulas/Aula 1.mp4)"]}  # Only of the person in every mode.
    agent._end("")


def test_the_free_mode_is_confirmed_and_ends_with_the_conversation(window, page):  # noqa: F811
    def choose(mode):
        page.mode_combo.setCurrentIndex(page.mode_combo.findData(mode))
        page._mode_chosen()

    choose(FREE)
    assert page.mode_combo.currentData() == "ask"  # Not before the confirmation.
    press(window, "Deixar livre")
    assert page.mode_combo.currentData() == FREE
    start(page)
    thread = page.service.get_thread(page.thread_id)
    assert thread.mode == FREE
    page.service.update_thread(thread.id, session_id="s1")
    assert page.service.branch_thread(thread.id).mode == "ask"
    page.new_conversation()
    assert page.mode_combo.currentData() == "ask"


def test_new_conversations_start_in_the_chosen_mode(page):  # noqa: F811
    page.service.set_start_mode("auto")
    page.new_conversation()
    assert page.mode_combo.currentData() == "auto"
    assert page.service.start_mode("codex") == "ask" and "auto" not in page.service.modes("codex")
    with pytest.raises(ValidationError):
        page.service.set_start_mode(FREE)
    page.service.settings.set("agent.mode", FREE)  # By a restored backup, for example.
    assert page.service.start_mode() == "ask"
    assert page.service.create_thread(None, "codex", "oi", "", FREE).mode == "ask"


def test_another_list_of_what_asks_opens_the_program_again(page):  # noqa: F811
    agent = start(page)
    tell(agent, Started("s1"))
    page.runner.set_mode(page.thread_id, "auto")  # Busy: it changes at once, and opens again when it ends.
    assert agent.calls[-1] == ("set_mode", "auto")
    tell(agent, TurnFinished())
    assert agent.calls[-1] == ("close",)
    agent = start(page, "de novo")
    tell(agent, Started("s1", mode="default"), Started("s1", mode="default"), TurnFinished())
    said = [item.text for item in page.service.list_messages(page.thread_id) if item.role == "error"]
    assert len(said) == 1 and "não está disponível" in said[0]
    page.runner.set_mode(page.thread_id, "ask")
    assert agent.calls[-1] == ("close",)


# For the whole conversation


def test_what_can_be_allowed_for_the_conversation():
    def asked(tool, content, **more):
        rule = {"type": "addRules", "behavior": "allow", "rules": [{"toolName": tool, "ruleContent": content}]}
        return {"permission_suggestions": [rule], **more}

    assert lasting_rules("Bash", asked("Bash", "npm test:*")) == [{"toolName": "Bash", "ruleContent": "npm test:*"}]
    assert lasting_rules("mcp__taskfy__usar_mouse", {}) == [{"toolName": "mcp__taskfy__usar_mouse"}]
    for tool, request in (
        ("Bash", asked("Bash", "rm -rf x")), ("PowerShell", asked("PowerShell", "remove-item a")),
        ("Bash", asked("Bash", "")), ("Bash", asked("Bash", "npm test", suppressAlwaysAllowRule=True)),
        ("Write", {"permission_suggestions": [{"type": "setMode", "mode": "acceptEdits"}]}),
        ("mcp__taskfy__apagar", {}), ("mcp__taskfy__energia", {}), ("mcp__taskfy__criar_evento", {}),
    ):  # fmt: skip
        assert lasting_rules(tool, request) == [], (tool, request)


def test_allowing_for_the_conversation_is_told_to_claude_code(monkeypatch, tmp_path):
    sent, events = [], []
    process = type("P", (), {"send": lambda _self, message: sent.append(message)})()
    monkeypatch.setattr("taskfy.integrations.agents.claude_code.JsonProcess", lambda *_a, **_k: process)
    agent = ClaudeAgent("claude", Launch(str(tmp_path)), events.append)
    request = {"subtype": "can_use_tool", "tool_name": "mcp__github__list", "input": {"a": 1}}
    for number in ("1", "2"):
        agent._receive({"type": "control_request", "request_id": number, "request": request})
    asked = [event for event in events if isinstance(event, PermissionAsked)]
    assert [option.id for option in asked[0].options] == ["allow", "always", "deny"]
    assert "vale para: github · list" in asked[0].detail
    agent.answer("1", "always")
    agent.answer("2", "allow")
    first, second = (item["response"]["response"] for item in sent[-2:])
    assert first["updatedPermissions"] == [
        {"type": "addRules", "rules": [{"toolName": "mcp__github__list"}], "behavior": "allow", "destination": "session"}
    ]
    assert "updatedPermissions" not in second


# Limits of the plan


def test_limits_are_read_from_both_places():
    now = datetime.now(UTC).timestamp() + 3600
    info = {"status": "allowed_warning", "rateLimitType": "five_hour", "unifiedWindows": {
        "five_hour": {"utilization": 0.91, "resetsAt": now, "status": "allowed"},
        "seven_day": {"utilization": 0.02, "resetsAt": now, "status": "allowed"}}}  # fmt: skip
    first, second = read_event(info)
    assert (first.kind, first.percent, first.state, second.state) == ("five_hour", 91, "warning", "")
    assert "91% usado" in warning(first) and not warning(second)
    assert read_event({"status": "rejected", "resetsAt": now})[0].state == "over"
    assert read_event(None) == read_event({"unifiedWindows": {"five_hour": "x"}}) == ()
    rows = [{"kind": "session", "percent": 12, "severity": "normal", "resets_at": LATER},
            {"kind": "weekly_scoped", "percent": 80, "severity": "warning", "resets_at": None,
             "scope": {"model": {"display_name": "Opus"}}}, {"kind": "x", "percent": "?"}]  # fmt: skip
    assert [(i.kind, i.percent, i.state) for i in read_answer({"rate_limits": {"limits": rows}})] == [
        ("five_hour", 12, ""), ("Semana no Opus", 80, "warning")]  # fmt: skip
    old = read_answer({"rate_limits": {"limits": None, "seven_day": {"utilization": 2, "resets_at": LATER}}})
    assert [(i.kind, i.percent) for i in old] == [("seven_day", 2)]
    assert read_answer({"rate_limits": None}) == ()
    assert passed(Limit("five_hour", 5, "2020-01-01T00:00:00+00:00")) and not passed(Limit("five_hour", 5))


def test_limits_are_shown_and_warned_once(page):  # noqa: F811
    warned = []
    page.local_runner.limit_near.connect(warned.append)
    agent = start(page)
    week = Limit("seven_day", 5, LATER)
    tell(agent, LimitsSeen((Limit("five_hour", 40, LATER), week)))
    assert page.limits.text() == "5 horas: 40%  ·  Semana: 5%" and not page.limit_note.isVisible()
    for percent in (90, 92):
        tell(agent, LimitsSeen((Limit("five_hour", percent, LATER, "warning"),)))
    assert page.limits.text() == "5 horas: 92%  ·  Semana: 5%"
    assert page.limit_note.isVisible() and "92%" in page.limit_note.text()
    assert len(warned) == 1
    tell(agent, LimitsSeen((Limit("five_hour", 100, LATER, "over"),)))
    assert len(warned) == 2 and "acabou" in warned[1]
    page.service.keep_limits((Limit("five_hour", 100, "2020-01-01T00:00:00+00:00", "over"),))
    assert page.service.plan_limits() == [week]  # A window that ended no longer counts.


# MCP servers


def test_the_list_of_servers_is_read():
    output = (
        "Checking MCP server health…\n\nclaude.ai Gmail: https://gmailmcp.googleapis.com/mcp/v1 - ✔ Connected\n"
        "github: https://api.githubcopilot.com/mcp/ (HTTP) - ! Needs authentication\n"
        "local: npx -y um-servidor --porta 3 - ✘ Failed to connect\nplugin:a:b: https://x.example/mcp - ✔ Connected\n"
    )
    assert [(item.title, item.state, item.origin) for item in read_list(output)] == [
        ("github", "sign_in", "user"), ("local", "failed", "user"), ("Gmail", "ready", "account"),
        ("plugin:a:b", "ready", "plugin"),
    ]  # fmt: skip


def test_servers_are_added_with_the_commands_of_claude_code(tmp_path, monkeypatch):
    ran = []

    def run(command, **_options):
        ran.append(command[1:])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("taskfy.integrations.agents.servers.subprocess.run", run)
    servers = ClaudeServers(lambda: "claude.exe", tmp_path / "s")
    servers.add_address("github", "https://api.example/mcp", "Authorization: Bearer abc")
    servers.add_address("velho", "https://api.example/sse")
    servers.add_command("meu", 'npx -y pacote "C:\\Meus dados"', "CHAVE=a b\n")
    servers.remove("meu")
    assert ran == [
        ["mcp", "add", "--scope", "user", "--transport", "http", "github", "https://api.example/mcp", "--header", "Authorization: Bearer abc"],
        ["mcp", "add", "--scope", "user", "--transport", "sse", "velho", "https://api.example/sse"],
        ["mcp", "add", "--scope", "user", "meu", "--env", "CHAVE=a b", "--", "npx", "-y", "pacote", "C:\\Meus dados"],
        ["mcp", "remove", "--scope", "user", "meu"],
    ]
    for name, address in (("--scope", "https://a.example"), ("taskfy", "https://a.example"), ("a", "http://a.example"),
                          ("a", "--help"), ("a", "https://eu:senha@a.example"), ("a", "file:///c:/x")):  # fmt: skip
        with pytest.raises(ValidationError):
            servers.add_address(name, address)
    for command, variables in (("", ""), ('npx "a', ""), ("npx a", "sem valor")):
        with pytest.raises(ValidationError):
            servers.add_command("a", command, variables)
    # A launcher .cmd would read these as commands.
    with pytest.raises(ValidationError):
        ClaudeServers(lambda: "claude.cmd", tmp_path).add_command("a", "npx a&calc")
    assert len(ran) == 4


# The screen


def test_a_picture_goes_as_a_picture():
    call = {"id": 1, "method": "tools/call", "params": {"name": "ver_tela"}}
    [picture, text] = respond(call, lambda *_: f"{IMAGE}QUJD\nTela 1")["result"]["content"]
    assert picture == {"type": "image", "data": "QUJD", "mimeType": "image/jpeg"} and text["text"] == "Tela 1"


def test_the_agent_uses_the_screen(hands, pretend_screen):
    answer = from_outside(lambda: hands.act("ver_tela", {}))
    data, _line, text = answer.removeprefix(IMAGE).partition("\n")
    assert base64.b64decode(data)[:2] == b"\xff\xd8" and "640 por 384" in text
    assert hands.sign.isVisible() and "está usando este computador" in hands.sign.text.text()
    assert pretend_screen.open == 0
    pretend_screen.done.clear()
    from_outside(lambda: hands.act("usar_mouse", {"acao": "clicar", "x": 320, "y": 96}))
    assert len(pretend_screen.done) == 3  # Moves, presses and releases.
    pretend_screen.done.clear()
    from_outside(lambda: hands.act("usar_mouse", {"acao": "arrastar", "x": 1, "y": 1, "ate_x": 50, "ate_y": 50}))
    assert len(pretend_screen.done) == 8
    from_outside(lambda: hands.act("usar_teclado", {"teclas": "Ctrl+S"}))
    from_outside(lambda: hands.act("usar_teclado", {"texto": "olá"}))
    for wrong in ({"texto": "a", "teclas": "Enter"}, {}, {"teclas": "a+b"}, {"teclas": "Ctrl+"}):
        with pytest.raises(ValidationError):
            from_outside(lambda wrong=wrong: hands.act("usar_teclado", wrong))
    with pytest.raises(ValidationError, match="dentro da imagem"):
        from_outside(lambda: hands.act("usar_mouse", {"acao": "clicar", "x": 640, "y": 1}))


def test_the_screen_is_closed_until_allowed(window, pretend_screen):  # noqa: F811
    for tool, fields in (("ver_tela", {}), ("usar_teclado", {"texto": "a"}), ("usar_mouse", {"acao": "clicar", "x": 1, "y": 1})):
        with pytest.raises(ValidationError, match="desligado"):
            from_outside(lambda tool=tool, fields=fields: window.agent_hands.act(tool, fields))
    assert not pretend_screen.done and not window.agent_hands.sign.isVisible()


def test_what_stops_the_hands(hands, pretend_screen, monkeypatch, window):  # noqa: F811
    def click():
        return from_outside(lambda: hands.act("usar_mouse", {"acao": "clicar", "x": 5, "y": 5}))

    def look():
        return from_outside(lambda: hands.act("ver_tela", {}))

    with pytest.raises(ValidationError, match="ver_tela antes"):
        click()
    look()
    # Its own windows: there it could answer its own requests.
    [pretend_screen.owner] = screen.own_processes()
    with pytest.raises(ValidationError, match="próprio Taskfy"):
        click()
    with pytest.raises(ValidationError, match="próprio Taskfy"):
        from_outside(lambda: hands.act("usar_teclado", {"teclas": "Enter"}))
    pretend_screen.owner = 0
    pretend_screen.administrator = True
    with pytest.raises(ValidationError, match="administrador"):
        click()
    pretend_screen.administrator = False
    # The person took the mouse.
    pretend_screen.cursor = (10, 10)
    with pytest.raises(ValidationError, match="mexeu no mouse"):
        click()
    look()
    click()
    pretend_screen.locked = True
    with pytest.raises(ValidationError, match="bloqueado"):
        look()
    pretend_screen.locked = False
    hands.sign.stop.click()
    assert not hands.sign.isVisible() and not window.services.settings_service.get_bool(SCREEN)
    with pytest.raises(ValidationError, match="desligado"):
        click()


def test_a_device_gets_no_more_than_it_has_in_the_remote_screen(hands, page, pretend_screen, monkeypatch):  # noqa: F811
    start(page)
    page.local_runner.get(page.thread_id).device = "celular"
    level = [""]
    monkeypatch.setattr(hands.window.screen_door, "permitted", lambda _device: level[0])
    with pytest.raises(ValidationError, match="Tela remota"):
        from_outside(lambda: hands.act("ver_tela", {}))
    level[0] = "watch"
    from_outside(lambda: hands.act("ver_tela", {}))
    with pytest.raises(ValidationError, match="Tela remota"):
        from_outside(lambda: hands.act("usar_teclado", {"texto": "a"}))
    level[0] = "control"
    from_outside(lambda: hands.act("usar_teclado", {"texto": "a"}))


# Conversations of a project of claude.ai


def test_threads_of_a_project_are_brought_with_what_the_person_wrote(service, claude_home, tmp_path):  # noqa: F811
    write_session(claude_home, tmp_path)
    relay = (
        '<relay from="coordinator">\n<cited id="1" author="user" name="Ana">Crie a aba &amp; o menu</cited>\n'
        '<cited id="2" author="coordinator">não mostrar</cited>\n<note>Faça na sua parte.</note></relay>'
    )
    wake = '<wake reason="mention"><message trigger="true" from="human" author="Ana">Agora teste</message></wake>'
    post = {"type": "tool_use", "name": "mcp__hearthbot__post_message", "input": {"text": "Pronto."}}
    lines = [
        {"type": "user", "isMeta": True, "cwd": str(tmp_path), "entrypoint": "claude-desktop", "message": {"content": relay}},
        {"type": "assistant", "message": {"content": [post]}},
        {"type": "user", "message": {"content": [{"type": "text", "text": wake}]}},
    ]
    name = "33333333-2222-3333-4444-555555555555"
    text = "\n".join(json.dumps(line, separators=(",", ":")) for line in lines)
    (claude_home / "projects" / "D--site" / f"{name}.jsonl").write_text(text, encoding="utf-8")
    only_note = json.dumps({"type": "user", "isMeta": True, "cwd": str(tmp_path), "message": {
        "content": '<relay from="coordinator"><note>Revise os textos</note></relay>'}}, separators=(",", ":"))  # fmt: skip
    (claude_home / "projects" / "D--site" / f"4{name[1:]}.jsonl").write_text(only_note, encoding="utf-8")
    titles = {item.id: item.title for item in service.list_sessions()}
    assert titles[name] == "Crie a aba & o menu" and titles[f"4{name[1:]}"] == "Revise os textos"
    # The one with no messages does not stop the others.
    threads = service.bring_sessions([name, "nada", SESSION, f"4{name[1:]}", name])
    assert len(threads) == 2
    said = [(item.role, item.text) for item in service.list_messages(threads[0].id)]
    assert said == [("user", "Crie a aba & o menu"), ("agent", "Pronto."), ("user", "Agora teste")]


# From another device


def test_another_device_sees_the_limits_but_cannot_free_the_agent(page, services, other, monkeypatch):  # noqa: F811
    services.agent_service.settings.set(ALLOWED, "true")
    services.agent_service.set_start_mode("auto")
    services.agent_service.keep_limits((Limit("five_hour", 91, LATER, "warning"),))
    device = other.link.devices()[0].device_id
    other.use_computer(device, "Sala")
    until(lambda: other.remote.ready)
    assert "91%" in other.limits.text() and other.limit_note.text()
    assert "auto" in other.remote.modes("claude") and FREE not in other.remote.modes("claude")
    assert other.remote.modes("hermes").keys() == {"ask", "edits", "plan"}

    def ask(method, path, data=None):
        return from_outside(lambda: other.link.ask(device, method, path, data))

    with pytest.raises(TaskfyError, match="próprio computador"):
        ask("POST", "/agente/mensagem", {"engine": "claude", "mode": FREE, "text": "oi"})
    thread = services.agent_service.create_thread(None, "claude", "oi", "", "ask")
    with pytest.raises(TaskfyError, match="próprio computador"):
        ask("POST", f"/agente/conversa/{thread.id}", {"mode": FREE})
    services.agent_service.update_thread(thread.id, mode=FREE)
    ask("POST", f"/agente/conversa/{thread.id}", {"mode": FREE, "title": "Outro nome"})
    assert services.agent_service.get_thread(thread.id).title == "Outro nome"
    ask("POST", f"/agente/conversa/{thread.id}", {"mode": "ask"})
    assert services.agent_service.get_thread(thread.id).mode == "ask"
    # Servers by address only.
    added = []
    monkeypatch.setattr(services.agent_service.servers, "add_address", lambda *words: added.append(words))
    ask("POST", "/agente/mcp", {"name": "a", "address": "https://a.example", "command": "calc"})
    assert added == [("a", "https://a.example")]


def test_a_request_is_left_ready_to_send(window, page):  # noqa: F811
    start(page)
    page.prepare("Monte meu cronograma")
    QApplication.processEvents()
    assert page.thread_id is None and page.composer.toPlainText() == "Monte meu cronograma"
    assert len(page.service.agents_opened) == 1


def test_the_new_panels_open(page, monkeypatch):  # noqa: F811
    servers = read_list("github: https://a.example/mcp - ! Needs authentication")
    monkeypatch.setattr(page.service.servers, "list", lambda: servers)
    monkeypatch.setattr(page.service, "check_limits", lambda: [])
    page.service.keep_limits((Limit("five_hour", 20, LATER),))
    page.show_tab("servers")
    until(lambda: page.panels["servers"].servers)
    page.show_tab("spending")
    until(lambda: not page.panels["spending"]._checking)
    panel = page.panels["connections"]
    page.show_tab("connections")
    panel.hands.click()
    assert not page.service.settings.get_bool(SCREEN)  # Not before the confirmation.
    press(page.window(), "Liberar")
    assert page.service.settings.get_bool(SCREEN) and panel.hands.isChecked()
    panel.hands.click()
    assert not page.service.settings.get_bool(SCREEN)
