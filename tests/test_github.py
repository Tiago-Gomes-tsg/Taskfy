from __future__ import annotations

import http.server
import os
import threading
import urllib.request
from urllib.parse import parse_qs, urlsplit

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.services import github_service
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.ui.pages.github_page import GithubPage
from tests.test_link_ui import wait

MAIN, NOTICES = "github_pat_" + "a" * 40, "ghp_" + "b" * 36
SITE = "https://github.com/ana/app"


def issue(number: int, **more) -> dict:
    return {"title": f"Item {number}", "number": number, "html_url": f"{SITE}/issues/{number}", "updated_at": f"2026-12-{number:02}T10:00:00Z"} | more


class Fake:
    """Answers in place of GitHub, by path."""

    def __init__(self):
        self.sent = []
        self.answers = {
            "/user": (200, {}, {"login": "ana"}),
            "/user/repos": (200, {}, [{"full_name": "ana/app", "private": True, "language": "Python", "open_issues_count": 2,
                                       "html_url": SITE, "pushed_at": "2026-12-20T10:00:00Z"}]),
            "/issues": (200, {}, [issue(3), issue(5, pull_request={}, draft=True)]),
            "/notifications": (200, {}, [{"subject": {"title": "<b>Erro</b>", "url": "https://api.github.com/repos/ana/app/pulls/7"},
                                          "reason": "mention", "repository": {"full_name": "ana/app", "html_url": SITE}, "updated_at": ""}]),
        }  # fmt: skip

    def __call__(self, request):
        parts = urlsplit(request.full_url)
        assert request.get_method() == "GET" and parts.netloc == "api.github.com"
        token = request.get_header("Authorization").removeprefix("Bearer ")
        self.sent.append((parts.path, parse_qs(parts.query), token))
        if parts.path == "/user" and token == NOTICES:
            return 200, {"x-oauth-scopes": "notifications"}, {"login": "ana"}
        return self.answers[parts.path]


@pytest.fixture()
def fake(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(github_service, "_send", fake)
    return fake


@pytest.fixture()
def services(tmp_path):
    QApplication.instance() or QApplication([])
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture()
def service(services, fake):
    services.github_service.connect(f" {MAIN}\n")
    return services.github_service


def test_reads_the_three_parts_with_the_right_token(service, fake):
    service.connect_alerts(NOTICES)
    fake.sent.clear()
    found = service.overview()
    assert [(item.title, item.detail) for item in found.tasks] == [
        ("Item 5", "ana/app#5, pull request, para você, rascunho"),
        ("Item 3", "ana/app#3, issue, para você"),
    ]
    assert found.projects[0].detail == "privado, Python, 2 em aberto"
    assert (found.alerts[0].url, found.alerts[0].detail) == (f"{SITE}/pull/7", "ana/app, citou você")
    assert {(path, token) for path, _query, token in fake.sent} == {
        ("/user/repos", MAIN), ("/issues", MAIN), ("/notifications", NOTICES),
    }  # fmt: skip
    assert not found.problems


def test_only_tokens_with_little_power_are_kept(services, service, fake, tmp_path):
    for wrong in ("", "ghp_" + "a" * 36, "github_pat_curto", MAIN + "\nX: y"):
        with pytest.raises(ValidationError):
            service.connect(wrong)
    fake.answers["/user"] = (200, {"x-oauth-scopes": "notifications, repo"}, {"login": "ana"})
    with pytest.raises(ValidationError, match="só com notifications"):
        service.connect_alerts("ghp_" + "c" * 36)
    assert not service.has_alerts()
    for path in tmp_path.rglob("*"):
        assert not path.is_file() or MAIN.encode() not in path.read_bytes()
    service.connect_alerts(NOTICES)
    fake.answers["/user"] = (200, {}, {"login": "outra"})
    service.connect("github_pat_" + "d" * 40)
    assert service.login() == "outra" and not service.has_alerts()
    service.disconnect()
    assert not service.connected() and not service.login()


def test_a_part_that_fails_does_not_hide_the_others(service, fake):
    fake.answers["/issues"] = (403, {}, {})
    found = service.overview()
    assert "permissão" in found.problems["tasks"] and found.projects
    fake.answers["/user/repos"] = (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1"}, {})
    assert "esperar 1 minuto" in service.overview().problems["projects"]
    before = len(fake.sent)
    service.overview()
    assert len(fake.sent) == before  # It waits before asking again.


def test_a_refused_token_is_forgotten_and_offline_asks_nothing(services, service, fake):
    services.settings_service.set("privacy.offline_mode", True)
    before = len(fake.sent)
    with pytest.raises(ValidationError, match="offline"):
        service.overview()
    assert len(fake.sent) == before
    services.settings_service.set("privacy.offline_mode", False)
    fake.answers["/issues"] = fake.answers["/user/repos"] = (401, {}, {})
    service.overview()
    assert not service.connected()
    with pytest.raises(IntegrationUnavailableError):
        service.overview()


def test_pages_outside_github_are_never_opened():
    [item] = github_service.read_projects([{"full_name": "x", "html_url": "https://github.com.exemplo.com/x"}])
    assert item.url == ""
    assert github_service.read_tasks([issue(1, html_url="javascript:alert(1)")], []) == []
    assert github_service.read_alerts([{}])[0].url == ""


def test_the_token_does_not_follow_a_redirect():
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            asked.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/outro")
            self.end_headers()

        def log_message(self, *_args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}/"
        assert github_service._send(urllib.request.Request(address))[0] == 302
        server.shutdown()
    assert asked == ["/"]


def test_the_agent_only_reads(services, service):
    text = ToolBox(services).ver_github("tarefas")
    assert "Item 3" in text and "Projetos" not in text
    assert "falta o token dos avisos" in ToolBox(services).ver_github()


def test_page_shows_the_steps_then_the_parts(services, service):
    page = GithubPage(services)
    page.refresh()
    wait(lambda: page.found is not None)
    assert page.stack.currentIndex() == 1
    shown = " ".join(item.text() for item in page.findChildren(QLabel))
    assert "ana/app#3" in shown and "Tarefas (2)" in shown and "ghp_" in shown
    page.leave()
    assert page.stack.currentIndex() == 0 and page.found is None
    assert isinstance(page.stack.currentWidget(), QWidget)
