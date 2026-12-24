from __future__ import annotations

import os
import socket
import time
import urllib.error
import urllib.request
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.cyber import lessons, protection, reading, targets
from taskfy.core.cyber.targets import INTERNET, LOCAL, THIS_PC, Authorization
from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import local_now
from taskfy.integrations.cyber import network, programs, windows
from taskfy.integrations.cyber import practice as practice_site
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.authorization_dialog import AuthorizationDialog
from taskfy.ui.windows.main_window import MainWindow

SAFE = {
    "defender": {"mode": "Normal", "realtime": True, "tamper": True, "pua": True},
    "uac": {"enabled": True, "prompt": 5},
    "encryption": 1,
    "secure_boot": True,
    "memory_integrity": True,
    "rdp": False,
    "smb1": False,
    "guest": False,
    "shares": [],
    "networks": [{"name": "Casa", "category": "Private"}],
    "wifi": "WPA2-Personal",
    "last_patch": local_now().isoformat(),
    "hosts": [],
    "listening": [],
}


@pytest.fixture
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture
def service(services):
    return services.security_service


def address_of(value: str):
    return lambda _host: value


# Targets


@pytest.mark.parametrize(
    ("text", "address", "place", "url"),
    [
        ("localhost", "127.0.0.1", THIS_PC, ""),
        ("192.168.0.1", "192.168.0.1", LOCAL, ""),
        ("192.168.0.1:8080", "192.168.0.1", LOCAL, "http://192.168.0.1:8080"),
        ("fd00::1", "fd00::1", LOCAL, ""),
        ("https://exemplo.com/a?b=1", "8.8.8.8", INTERNET, "https://exemplo.com/a?b=1"),
        # A public name that points inside is judged by where it really leads.
        ("exemplo.com", "10.0.0.5", LOCAL, ""),
        ("exemplo.com", "::ffff:8.8.8.8", INTERNET, ""),
    ],
)
def test_where_a_target_is(text, address, place, url):
    found = targets.parse(text, address_of(address))
    assert (found.address, found.place, found.url) == (address, place, url)


@pytest.mark.parametrize("text", ["", "a.com, b.com", "a.com b.com", "10.0.0.0/8", "8.8.8.*", "ftp://a.com", "http://", "a:99999"])
def test_lists_ranges_and_nonsense_are_refused(text):
    with pytest.raises(ValidationError):
        targets.parse(text, address_of("8.8.8.8"))


@pytest.mark.parametrize("address", ["0.0.0.0", "255.255.255.255", "224.0.0.1", "169.254.169.254", "100.64.0.1"])
def test_reserved_addresses_are_refused(address):
    with pytest.raises(ValidationError):
        targets.parse("alvo", address_of(address))


@pytest.mark.parametrize("text", ["8.8.8.0/24", "10.0.0.0/8", "127.0.0.0/24", "abc", "fd00::/120", "169.254.0.0/24"])
def test_only_a_small_private_network_can_be_searched(text):
    with pytest.raises(ValidationError):
        targets.parse_network(text)
    assert str(targets.parse_network("192.168.0.7/24")) == "192.168.0.0/24"


@pytest.mark.parametrize(
    ("place", "allowed", "passes"),
    [
        (THIS_PC, None, True),
        (LOCAL, None, False),
        (LOCAL, Authorization("own", "x", confirmed=False), False),
        (LOCAL, Authorization("other", "x", confirmed=True), False),
        (LOCAL, Authorization("own", "y", confirmed=True), False),  # confirmed for another target
        (LOCAL, Authorization("own", "x", confirmed=True), True),
        (INTERNET, Authorization("authorized", "x", " ", True), False),
        (INTERNET, Authorization("authorized", "x", "Ana, dona do site", True), True),
    ],
)
def test_a_scan_needs_someone_to_answer_for_it(place, allowed, passes):
    if passes:
        targets.require(allowed, "x", place)
    else:
        with pytest.raises(ValidationError):
            targets.require(allowed, "x", place)


def test_the_service_refuses_before_sending_anything(service, monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("contacted the target")

    for name in ("scan_ports", "check_site", "discover"):
        monkeypatch.setattr(network, name, fail)
    monkeypatch.setattr(programs, "nmap", fail)
    target = targets.Target("casa", "192.168.0.9", LOCAL)
    for kind in ("ports", "site", *lessons.SCANS):
        with pytest.raises(ValidationError, match="Confirme"):
            service.scan(kind, target, None)
    with pytest.raises(ValidationError, match="Confirme"):
        service.discover("192.168.0.0/24", None)
    assert service.history() == []


def test_offline_mode_blocks_the_internet(services):
    services.settings_service.set_bool("privacy.offline_mode", True)
    target = targets.Target("a.com", "8.8.8.8", INTERNET)
    with pytest.raises(ValidationError, match="offline"):
        services.security_service.scan("ports", target, Authorization("own", "8.8.8.8", "meu site", True))
    with pytest.raises(ValidationError, match="offline"):
        services.security_service.password("abc", check_leaks=True)


# Protection


def states(**changes) -> dict[str, str]:
    return {check.key: check.state for check in protection.evaluate({**SAFE, **changes})}


def test_a_protected_computer_and_an_unknown_one():
    assert set(states().values()) == {"ok"}
    assert {check.state for check in protection.evaluate({})} == {"unknown"}
    assert all(check.why for check in protection.evaluate({}))


@pytest.mark.parametrize(
    ("key", "changes", "state"),
    [
        ("realtime", {"defender": {"mode": "Normal", "realtime": False}}, "bad"),
        ("realtime", {"defender": {"mode": "Passive Mode", "realtime": False}}, "unknown"),
        ("uac", {"uac": {"enabled": False}}, "bad"),
        ("uac", {"uac": {"enabled": True, "prompt": 0}}, "bad"),
        ("encryption", {"encryption": 2}, "warn"),
        ("rdp", {"rdp": True}, "warn"),
        ("smb1", {"smb1": True}, "bad"),
        ("shares", {"shares": ["Filmes"]}, "warn"),
        ("wifi", {"wifi": "Aberta"}, "bad"),
        ("patches", {"last_patch": (local_now() - timedelta(days=60)).isoformat()}, "warn"),
        ("patches", {"last_patch": (local_now() - timedelta(days=100)).isoformat()}, "bad"),
        ("hosts", {"hosts": ["banco.com -> 1.2.3.4"]}, "warn"),
        ("listening", {"listening": [{"port": 3306}]}, "warn"),
        ("listening", {"listening": [{"port": 445}]}, "ok"),
    ],
)
def test_each_protection(key, changes, state):
    assert states(**changes)[key] == state


def test_hosts_file(tmp_path):
    path = tmp_path / "hosts"
    path.write_text("# nota\n127.0.0.1 localhost\n10.0.0.2 host.docker.internal\n\n1.2.3.4 banco.com # x\n", "utf-8")
    assert windows.hosts_entries(path) == ["banco.com -> 1.2.3.4"]
    assert windows.hosts_entries(tmp_path / "nada") is None


# Tools


class Page(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Powered-By", "PHP/5.4")
        self.send_header("Set-Cookie", "sessao=segredo; HttpOnly")
        self.end_headers()

    def log_message(self, *_args):
        pass


@pytest.fixture
def page():
    server = HTTPServer(("127.0.0.1", 0), Page)
    Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def test_open_and_closed_ports(page):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        closed = free.getsockname()[1]
    seen = []
    result = network.scan_ports("127.0.0.1", [page, closed], Event(), lambda *step: seen.append(step))
    assert [item["port"] for item in result["ports"]] == [page]
    assert result["states"] == {"open": 1, "closed": 1, "filtered": 0}
    assert seen[-1] == (2, 2)


def test_a_scan_can_be_stopped():
    stop = Event()
    stop.set()
    with pytest.raises(ValidationError, match="parou"):
        network.scan_ports("127.0.0.1", [1, 2], stop)


def test_site_headers_and_cookies(service, page):
    target = targets.Target("127.0.0.1", "127.0.0.1", THIS_PC, f"http://127.0.0.1:{page}")
    found = {check.key: check for check in service.scan("site", target, None)}
    assert found["https"].state == "bad"
    assert found["x-content-type-options"].state == "ok"
    assert found["content-security-policy"].state == "warn"
    assert found["server"].state == "warn" and "PHP/5.4" in found["server"].value
    assert found["cookie-sessao"].value == "sem Secure, SameSite"
    # A cookie can be a session, so its value is not kept.
    assert "segredo" not in str(service.history())


def test_ports_are_compared_with_the_last_time(service, monkeypatch):
    target = targets.Target("127.0.0.1", "127.0.0.1", THIS_PC)
    empty = {"open": 0, "closed": 0, "filtered": 0}
    for port in (80, 23):
        result = {"states": empty, "ports": [{"port": port, "banner": ""}]}
        monkeypatch.setattr(network, "scan_ports", lambda *_a, found=result, **_k: found)
        checks = service.scan("ports", target, None)
    assert checks[0].value == "abriu 23 e fechou 80"
    assert next(check for check in checks if check.key == "port-23").state == "warn"
    assert len(service.history()) == 2


def test_password_strength(service):
    def state(text):
        return service.password(text, check_leaks=False)[0].state

    assert state("senha123") == "bad"
    assert state("aaaaaaaaaaaaaaaaaaaaaaaaaaaa") == "bad"
    assert state("k7#Qp2!xZr9&Lm") == "ok"
    with pytest.raises(ValidationError):
        service.password("", check_leaks=False)


def test_only_the_start_of_the_hash_leaves_the_computer(service, monkeypatch):
    sent = []

    class Response:
        status = 200

        def read(self):
            return f"{reading.sha1('senha')[5:].upper()}:42\r\n{'0' * 35}:0".encode()

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def request(self, *args, **kwargs):
            sent.append(str((args, kwargs)))

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(network.http.client, "HTTPSConnection", Client)
    assert service.password("senha", check_leaks=True)[1].value == "apareceu 42 vez(es)"
    assert service.password("outra", check_leaks=True)[1].state == "ok"
    digest = reading.sha1("senha").upper()
    assert digest[:5] in sent[0] and digest[5:] not in sent[0] and "senha" not in sent[0]


def test_file_fingerprint(service, tmp_path, monkeypatch):
    path = tmp_path / "a.txt"
    path.write_bytes(b"abc")
    monkeypatch.setattr(windows, "signature", lambda _path: {"status": "HashMismatch", "signer": ""})
    checks = service.file(path)
    assert checks[0].value.startswith("ba7816bf")
    assert checks[1].state == "bad"


def test_labs_only_listen_on_this_computer(monkeypatch):
    calls = []

    class Result:
        returncode = 0

    monkeypatch.setattr(programs, "_docker", lambda *args, **_kwargs: calls.append(args) or Result())
    for lab in lessons.LABS:
        programs.start_lab(lab)
        published = [calls[-1][index + 1] for index, item in enumerate(calls[-1]) if item == "-p"]
        assert len(published) == len(lab.ports)
        assert all(item.startswith("127.0.0.1:") for item in published)


def test_finding_openhack(service, tmp_path, monkeypatch):
    monkeypatch.setattr(programs.shutil, "which", lambda name: f"C:/{name}.exe" if name == "bun" else None)
    assert service.openhack_command() == []
    with pytest.raises(ValidationError):
        service.choose_openhack(str(tmp_path))
    for name in ("bin/openhack", "dist/cli.js"):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).touch()
    service.choose_openhack(str(tmp_path))
    assert service.openhack_command() == ["C:/bun.exe", str(tmp_path / "bin" / "openhack")]


def test_openhack_starts_without_telemetry(monkeypatch):
    seen = {}

    class Result:
        returncode = 0

    monkeypatch.setattr(programs.subprocess, "run", lambda command, **options: seen.update(options, command=command) or Result())
    programs.start_openhack(["openhack"])
    assert seen["command"] == ["openhack", "--no-open"]
    assert seen["env"]["OPENHACK_TELEMETRY"] == "0"
    programs.stop_openhack(["openhack"])
    assert seen["command"] == ["openhack", "dashboard", "stop"]
    Result.returncode = 1
    for action in (programs.start_openhack, programs.stop_openhack):
        with pytest.raises(ValidationError):
            action(["openhack"])


def test_study_scripts_lessons_and_cards(services):
    service = services.security_service
    scripts = service.scripts()
    assert len(scripts) == 5
    for path in scripts:
        if path.suffix == ".py":
            compile(path.read_text("utf-8"), path.name, "exec")
    scripts[0].write_text("# meu", "utf-8")
    assert service.scripts()[0].read_text("utf-8") == "# meu"  # changes are kept
    service.set_learned("web", True)
    assert service.learned() == {"web"}
    assert service.add_cards() == len(lessons.CARDS)
    assert service.add_cards() == 0


# Page


def wait_for(condition, seconds=8):
    limit = time.monotonic() + seconds
    while not condition() and time.monotonic() < limit:
        QApplication.processEvents()
        time.sleep(0.01)
    assert condition()


def test_the_page_asks_before_a_scan(services, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.show()
    window.show_page("security")
    page = window.pages["security"]
    wait_for(lambda: page.analyzed)
    assert page.summary.text() == "1 ponto de atenção"

    for mode in ("lab", "study", "pentest"):
        page.set_mode(mode)
    panel = page.pentest.panels["ports"][2]
    page.pentest.show_tool("ports")
    ran = []
    monkeypatch.setattr(services.security_service, "scan", lambda *args: ran.append(args) or [])
    panel.field.setText("192.168.0.1")
    panel.press("ports")
    wait_for(lambda: window.findChildren(AuthorizationDialog))
    dialog = window.findChildren(AuthorizationDialog)[0]
    assert not ran and not dialog.start.isEnabled()
    dialog.confirm.setChecked(True)
    dialog.start.click()
    wait_for(lambda: ran and not panel.running)
    assert ran[0][2] == Authorization("own", "192.168.0.1", "", True)

    ran.clear()
    panel.field.setText("127.0.0.1")
    panel.press("ports")
    wait_for(lambda: ran and not panel.running)
    wait_for(lambda: not any(item.isVisible() for item in window.findChildren(ModalOverlay)))
    window.force_quit = True
    window.close()
    app.processEvents()


def test_an_internet_target_needs_a_name(services):
    QApplication.instance() or QApplication([])
    dialog = AuthorizationDialog("a.com", "8.8.8.8", INTERNET, "")
    dialog.confirm.setChecked(True)
    assert not dialog.start.isEnabled()
    dialog.note.setText("Dona do site")
    assert dialog.start.isEnabled()


# Study site


@pytest.fixture
def practice(service, monkeypatch):
    service.practice.port = 0
    address = service.start_practice()
    yield service, address
    service.practice.stop()


def fetch(address, cookie="", host=""):
    request = urllib.request.Request(address, headers={"Cookie": cookie, **({"Host": host} if host else {})})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.read().decode()


ATTACKS = {
    "recon": ("/painel-antigo", ""),
    "idor": ("/pedido?id=1", ""),
    "cookie": ("/cozinha", "treino_papel=cozinha"),
    "sqli": ("/entrar?nome=dona%27--&senha=x", ""),
    "xss": ("/busca?q=%3Cscript%3Ealert(1)%3C/script%3E", ""),
}


def test_each_flaw_can_be_exploited_and_its_correction_holds(practice):
    service, address = practice
    assert set(ATTACKS) == {item.key for item in lessons.CHALLENGES}
    for path, cookie in ATTACKS.values():
        assert "Desafio resolvido" not in fetch(address + path, f"treino_corrigido=1; {cookie}")[1]
    assert service.solved() == set()
    for number, (path, cookie) in enumerate(ATTACKS.values(), 1):
        assert "Desafio resolvido" in fetch(address + path, cookie)[1]
        assert len(service.solved()) == number
    assert "&lt;script&gt;alert" in fetch(address + ATTACKS["xss"][0], "treino_corrigido=1")[1]


def test_normal_use_of_the_study_site_solves_nothing(practice):
    service, address = practice
    for path in ("/", "/robots.txt", "/entrar", "/entrar?nome=ana&senha=suco123", "/pedido?id=3", "/busca?q=suco", "/cozinha"):
        fetch(address + path)
    assert service.solved() == set()
    assert "Você entrou como <b>ana</b>" in fetch(f"{address}/entrar?nome=ana&senha=suco123")[1]
    assert fetch(f"{address}/pedido?id=%C2%B2")[0] == 404


def test_the_study_site_is_closed_to_the_outside(practice):
    service, address = practice
    assert address.startswith("http://127.0.0.1:")
    assert service.practice._server.server_address[0] == "127.0.0.1"
    assert fetch(address, host="outro.exemplo")[0] == 403


def test_an_injection_only_reads_the_pretend_table(tmp_path):
    target = tmp_path / "novo.db"
    for text in (
        f"x'; ATTACH DATABASE '{target}' AS a; --",
        "x' UNION SELECT load_extension('x') --",
        "x' UNION SELECT writefile('a','b') --",
        "x'; DROP TABLE usuarios --",
        "x' UNION WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n FROM c) SELECT n FROM c --",
    ):
        who, command = practice_site.login(text, "", False)
        assert not who and "Erro do banco" in command
    assert not target.exists()


def test_progress_of_the_study_site_is_kept(practice, services):
    service, address = practice
    fetch(address + "/painel-antigo")
    service.solved()
    service.practice.stop()
    assert service.practice.address == ""
    service.practice.solved = set()
    service.start_practice()
    assert service.practice.solved == {"recon"}


def test_a_busy_port_is_explained(service):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        service.practice.port = other.getsockname()[1]
        with pytest.raises(ValidationError, match="já está em uso"):
            service.start_practice()


def test_a_lab_is_only_ready_when_its_page_opens(monkeypatch):
    lab = lessons.LABS[0]
    answers = iter([False, False, True])
    monkeypatch.setattr(programs, "_answers", lambda _lab: next(answers))
    monkeypatch.setattr(programs, "labs_running", lambda: {lab.key})
    programs.wait_for_lab(lab, pause=0)
    monkeypatch.setattr(programs, "_answers", lambda _lab: False)
    with pytest.raises(ValidationError, match="ainda não abriu"):
        programs.wait_for_lab(lab, seconds=0.05, pause=0.01)
    monkeypatch.setattr(programs, "labs_running", lambda: set())
    with pytest.raises(ValidationError, match="fechou sozinho"):
        programs.wait_for_lab(lab, pause=0)


def test_waiting_for_docker_ends_when_it_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    states = iter(["stopped", "ready"])
    monkeypatch.setattr(programs, "docker_state", lambda: next(states))
    assert programs.wait_for_docker(pause=0)
    monkeypatch.setattr(programs, "docker_state", lambda: "stopped")
    assert not programs.wait_for_docker(seconds=0, pause=0.01)
    failure = tmp_path / "Docker" / "backend.error.json"
    failure.parent.mkdir()
    failure.write_text("{}")
    os.utime(failure, (time.time() + 60,) * 2)
    began = time.monotonic()
    assert not programs.wait_for_docker(seconds=30, pause=0)
    assert time.monotonic() - began < 5


def test_lessons_teach_ask_and_lead_to_practice(services):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    page = window.pages["security"]
    page.service.practice.port = 0
    opened = []
    for lesson in lessons.LESSONS:
        study = page.lesson_cards[lesson.key]
        assert study.isHidden() and lesson.ideas and lesson.questions
        study.toggle_button.click()
        assert not study.isHidden()
        for question, (choices, verdict) in zip(lesson.questions, study.answers, strict=True):
            wrong = (question.right + 1) % len(choices)
            choices[wrong].click()
            assert verdict.text().startswith("Ainda não")
            choices[question.right].click()
            assert question.why in verdict.text()
        if lesson.place != "protection":
            page.practise(lesson.place)
            assert page.mode == ("lab" if lesson.place == "lab" else "pentest")
    page.open_practice = lambda: opened.append(page.service.practice.address)
    page.toggle_practice()
    assert opened[0].startswith("http://127.0.0.1:") and page.practice_open.isEnabled()
    page.toggle_practice()
    assert not page.practice_open.isEnabled() and not page.practice_timer.isActive()
    window.force_quit = True
    window.close()
    app.processEvents()
