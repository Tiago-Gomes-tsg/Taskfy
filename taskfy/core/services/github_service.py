"""The person's GitHub, only to read: projects, tasks and notices. Nothing here changes anything there.

The rules repeat in `celular/src/github.js`, and `celular/testes/github.test.js` compares both.

Two tokens, because of how GitHub works (docs.github.com, December 2026):
- A fine-grained token, limited to reading, gives the projects, issues and pull requests.
- The notices refuse that kind. They need a classic token, accepted here only when `notifications` is all it can do.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from urllib.parse import urlencode

from taskfy import __version__
from taskfy.core.errors import (
    IntegrationUnavailableError,
    SecretStorageError,
    TaskfyError,
    ValidationError,
)

API = "https://api.github.com"
SITE = "https://github.com/"
TOKEN, ALERTS, LOGIN = "github.token", "github.alerts", "github.login"
MOST = 100
OFFLINE = "O modo offline está ligado. Desligue em Configurações, Privacidade, para usar o GitHub."
EXPIRED = "O token do GitHub venceu ou foi apagado. Crie outro."


@dataclass(frozen=True)
class Item:
    title: str
    detail: str
    url: str
    when: str  # As GitHub sends it: ISO 8601 in UTC.


@dataclass
class Overview:
    projects: list[Item] = field(default_factory=list)
    tasks: list[Item] = field(default_factory=list)
    alerts: list[Item] = field(default_factory=list)
    problems: dict[str, str] = field(default_factory=dict)  # By the name of the part that failed.


@cache
def texts() -> dict:
    return json.loads(files("taskfy.resources").joinpath("github.json").read_text("utf-8"))


class _SameAddress(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        """None: the token must not follow to another address."""


def _send(request: urllib.request.Request) -> tuple[int, dict, object]:
    """Status, headers with lower case names, and body of the answer, for errors too."""
    try:
        with urllib.request.build_opener(_SameAddress).open(request, timeout=20) as answer:
            status, headers, body = answer.status, answer.headers, answer.read(16_000_000)
    except urllib.error.HTTPError as exc:
        status, headers, body = exc.code, exc.headers or {}, exc.read(1_000_000)
    except OSError as exc:
        raise ValidationError("Não foi possível falar com o GitHub. Confira a internet.") from exc
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    return status, {name.lower(): value for name, value in headers.items()}, data


class GithubService:
    def __init__(self, settings):
        self.settings = settings
        self._wait_until = 0.0

    # Account

    def connected(self) -> bool:
        return bool(self._token(TOKEN))

    def has_alerts(self) -> bool:
        return bool(self._token(ALERTS))

    def login(self) -> str:
        return self.settings.get(LOGIN, "") or ""

    def connect(self, token: str) -> str:
        """Keep the token once GitHub accepts it. Returns the name of the account."""
        token = token.strip()
        if not re.fullmatch(r"github_pat_\w{20,300}", token, re.ASCII):
            raise ValidationError("Cole o código inteiro. Ele começa com github_pat_.")
        login = self._account(token)[0]
        if login != self.login():
            self.settings.delete_secret(ALERTS)  # It belongs to another account.
        self.settings.set_secret(TOKEN, token)
        self.settings.set(LOGIN, login)
        return login

    def connect_alerts(self, token: str) -> None:
        token = token.strip()
        if not re.fullmatch(r"ghp_\w{20,300}", token, re.ASCII):
            raise ValidationError("Cole o código inteiro. Ele começa com ghp_.")
        login, scopes = self._account(token)
        if scopes != {"notifications"}:
            raise ValidationError("Este token pode mais, ou menos, do que ler os avisos. Crie outro só com notifications marcado.")
        if login != self.login():
            raise ValidationError(f"Este token é da conta {login}, e o Taskfy está com a conta {self.login()}.")
        self.settings.set_secret(ALERTS, token)

    def disconnect(self) -> None:
        for name in (TOKEN, ALERTS):
            self.settings.delete_secret(name)
        self.settings.set(LOGIN, "")

    def _account(self, token: str) -> tuple[str, set[str]]:
        headers, data = self._get(token, "/user")
        login = data.get("login") if isinstance(data, dict) else None
        if not login:
            raise ValidationError("O GitHub não disse de quem é este token. Tente de novo.")
        return login, {scope.strip() for scope in headers.get("x-oauth-scopes", "").split(",") if scope.strip()}

    def _token(self, name: str) -> str:
        try:
            return self.settings.get_secret(name) or ""
        except SecretStorageError:
            return ""

    # Reading

    def overview(self) -> Overview:
        """Everything in the screen. A part that fails does not hide the others."""
        token, alerts = self._token(TOKEN), self._token(ALERTS)
        if not token:
            raise IntegrationUnavailableError("Conecte a sua conta do GitHub primeiro.")
        self._check()
        parts = {"projects": lambda: self._projects(token), "tasks": lambda: self._tasks(token)}
        if alerts:
            parts["alerts"] = lambda: self._alerts(alerts)
        found, refused = Overview(), set()

        def read(part: tuple[str, Callable[[], list[Item]]]) -> None:
            name, action = part
            try:
                setattr(found, name, action())
            except TaskfyError as exc:
                found.problems[name] = str(exc)
                if isinstance(exc, IntegrationUnavailableError):
                    refused.add((ALERTS, alerts) if name == "alerts" else (TOKEN, token))

        with ThreadPoolExecutor(len(parts)) as pool:
            list(pool.map(read, parts.items()))
        for name, value in refused:
            if self._token(name) == value:  # Another one may have been connected meanwhile.
                self.settings.delete_secret(name)
        return found

    def _projects(self, token: str) -> list[Item]:
        return read_projects(self._ask(token, "/user/repos", sort="pushed", per_page=MOST))

    def _tasks(self, token: str) -> list[Item]:
        lists = [self._ask(token, "/issues", filter=which, state="open", sort="updated", per_page=MOST) for which in ("assigned", "created")]
        return read_tasks(*lists)

    def _alerts(self, token: str) -> list[Item]:
        """Only what was not read yet."""
        return read_alerts(self._ask(token, "/notifications", per_page=50))

    def _ask(self, token: str, path: str, **query) -> list[dict]:
        _headers, data = self._get(token, f"{path}?{urlencode(query)}")
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    def _check(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise ValidationError(OFFLINE)

    def _get(self, token: str, path: str) -> tuple[dict, object]:
        self._check()
        if (left := self._wait_until - time.time()) > 0:
            raise ValidationError(_wait_text(left))
        request = urllib.request.Request(
            API + path,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "User-Agent": f"Taskfy/{__version__}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        status, headers, data = _send(request)
        if status == 200:
            return headers, data
        if status == 401:
            raise IntegrationUnavailableError(EXPIRED)
        if status in (403, 429) and (headers.get("retry-after") or headers.get("x-ratelimit-remaining") == "0"):
            now = time.time()
            wait = _number(headers.get("retry-after")) or _number(headers.get("x-ratelimit-reset")) - now
            self._wait_until = now + min(3600, max(60, wait))
            raise ValidationError(_wait_text(self._wait_until - now))
        if status in (403, 404):
            raise ValidationError("O token não tem permissão para ler esta parte. Confira os passos.")
        raise ValidationError(f"O GitHub respondeu com um erro ({status}). Tente de novo.")


def _number(value: object) -> float:
    return float(value) if str(value or "").isdecimal() else 0.0


def _wait_text(seconds: float) -> str:
    minutes = max(1, -int(-seconds // 60))
    return f"O GitHub pediu para esperar {minutes} {'minuto' if minutes == 1 else 'minutos'}."


def _page(url: object) -> str:
    """Only pages of GitHub are opened, whatever the answer says."""
    return url if isinstance(url, str) and url.startswith(SITE) else ""


def read_projects(data: list[dict]) -> list[Item]:
    found = []
    for item in data:
        count = item.get("open_issues_count") or 0
        parts = (
            "privado" if item.get("private") else "público",
            item.get("language") or "",
            f"{count} em aberto" if count else "",
            "arquivado" if item.get("archived") else "",
        )
        when = item.get("pushed_at") or item.get("updated_at") or ""
        found.append(Item(item.get("full_name") or "", ", ".join(filter(None, parts)), _page(item.get("html_url")), when))
    return found


def read_tasks(assigned: list[dict], created: list[dict]) -> list[Item]:
    """Open issues and pull requests. One that is in both lists is for the person."""
    found = {}
    for whose, items in (("para você", assigned), ("aberto por você", created)):
        for item in items:
            url = _page(item.get("html_url"))
            if not url or url in found:
                continue
            repository = "/".join(url.removeprefix(SITE).split("/")[:2])
            pull = "pull_request" in item
            parts = (f"{repository}#{item.get('number')}", "pull request" if pull else "issue", whose, "rascunho" if item.get("draft") else "")
            found[url] = Item(item.get("title") or "", ", ".join(filter(None, parts)), url, item.get("updated_at") or "")
    return sorted(found.values(), key=lambda item: item.when, reverse=True)


def read_alerts(data: list[dict]) -> list[Item]:
    found = []
    for item in data:
        subject, repository = item.get("subject") or {}, item.get("repository") or {}
        page = _page(repository.get("html_url"))
        # The answer brings the address of the API, not of the page.
        place = re.search(r"/(issues|pulls|commits)/(\w+)$", subject.get("url") or "", re.ASCII)
        if page and place:
            page += {"issues": "/issues/", "pulls": "/pull/", "commits": "/commit/"}[place[1]] + place[2]
        elif page and subject.get("type") == "Release":
            page += "/releases"
        reason = texts()["reasons"].get(item.get("reason"), "")
        detail = ", ".join(filter(None, (repository.get("full_name") or "", reason)))
        found.append(Item(subject.get("title") or "", detail, page, item.get("updated_at") or ""))
    return found
