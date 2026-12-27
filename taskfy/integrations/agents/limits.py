"""How much of the Claude plan was used, as Claude Code itself reports it.

Two sources, both of the program Anthropic publishes: the notice that comes with each answer, and the same question
that its `/usage` screen makes. The question sends no message, so it spends nothing.
"""

from __future__ import annotations

import json
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError
from taskfy.core.time_utils import format_moment
from taskfy.integrations.agents.events import Limit
from taskfy.integrations.agents.process import NO_WINDOW, clean_env, kill_tree

NAMES = {
    "five_hour": "Limite de 5 horas", "seven_day": "Limite da semana",
    "seven_day_opus": "Limite da semana no Opus", "seven_day_sonnet": "Limite da semana no Sonnet",
}  # fmt: skip
_KINDS = {"session": "five_hour", "weekly_all": "seven_day"}
_STATES = {"allowed_warning": "warning", "rejected": "over", "warning": "warning", "critical": "warning"}
WAIT_SECONDS = 60


def _limit(kind: object, percent: object, resets: object, state: object) -> Limit | None:
    try:
        used = max(0.0, min(100.0, round(float(percent), 1)))  # type: ignore[arg-type]
        if isinstance(resets, int | float):
            moment = datetime.fromtimestamp(resets, UTC)
        else:
            moment = datetime.fromisoformat(str(resets)) if resets else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    when = moment.astimezone(UTC).isoformat(timespec="seconds") if moment else ""
    return Limit(str(kind)[:60], used, when, "over" if used >= 100 else _STATES.get(str(state), ""))


def read_event(info: object) -> tuple[Limit, ...]:
    """The notice that comes with an answer. The fractions go from 0 to 1."""
    if not isinstance(info, dict):
        return ()
    windows = info.get("unifiedWindows")
    if not isinstance(windows, dict) or not windows:
        windows = {info.get("rateLimitType") or "five_hour": info}
    found = []
    for kind, item in windows.items():
        used = item.get("utilization") if isinstance(item, dict) else None
        if isinstance(item, dict) and used is None and item.get("status") == "rejected":
            used = 1
        if isinstance(used, int | float) and (limit := _limit(kind, used * 100, item.get("resetsAt"), item.get("status"))):
            found.append(limit)
    # The whole answer may be refused, or warned about, because of one window.
    worst = str(info.get("rateLimitType") or "")
    if state := _STATES.get(str(info.get("status"))):
        found = [Limit(item.kind, item.percent, item.resets_at, state) if item.kind == worst else item for item in found]
    return tuple(found)


def read_answer(answer: dict) -> tuple[Limit, ...]:
    """The answer to the question of the usage screen."""
    limits = answer.get("rate_limits")
    if not isinstance(limits, dict):
        return ()
    found = []
    for item in limits.get("limits") or []:
        if not isinstance(item, dict):
            continue
        scope = item.get("scope") if isinstance(item.get("scope"), dict) else {}
        model = scope.get("model") if isinstance(scope.get("model"), dict) else {}
        kind = _KINDS.get(str(item.get("kind")), "")
        kind = kind or (f"Semana no {model['display_name']}" if model.get("display_name") else str(item.get("kind") or ""))
        if limit := _limit(kind, item.get("percent"), item.get("resets_at"), item.get("severity")):
            found.append(limit)
    if not found:
        for kind in NAMES:
            item = limits.get(kind)
            if isinstance(item, dict) and (limit := _limit(kind, item.get("utilization"), item.get("resets_at"), "")):
                found.append(limit)
    return tuple(found)


def name_of(limit: Limit) -> str:
    return NAMES.get(limit.kind, limit.kind.replace("_", " "))


def passed(limit: Limit, now: datetime | None = None) -> bool:
    """Whether its window is over, so that the number no longer counts."""
    return bool(limit.resets_at) and datetime.fromisoformat(limit.resets_at) <= (now or datetime.now(UTC))


def ended_text(limits: tuple[Limit, ...]) -> str:
    over = next((item for item in limits if item.state == "over"), None)
    return warning(over) if over else ""


def warning(limit: Limit) -> str:
    """What to tell the person, or an empty text while there is plenty left."""
    back = f" Renova {format_moment(limit.resets_at)}." if limit.resets_at else ""
    if limit.state == "over":
        return f"{name_of(limit)} do seu plano: acabou.{back}"
    return f"{name_of(limit)} do seu plano: {limit.percent:.0f}% usado.{back}" if limit.state else ""


def ask_usage(program: str, folder: Path) -> tuple[Limit, ...]:
    """Open Claude Code, ask and close. Takes a few seconds, so call it from a background thread."""
    folder.mkdir(parents=True, exist_ok=True)
    command = [program, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    command += ["--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
    try:
        process = subprocess.Popen(
            command, cwd=folder, env=clean_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
        )  # fmt: skip
    except OSError as exc:
        raise IntegrationUnavailableError(f"Não foi possível abrir o Claude Code: {exc}") from exc
    late = threading.Timer(WAIT_SECONDS, kill_tree, (process,))
    late.start()
    try:
        for subtype in ("initialize", "get_usage"):
            request = {"type": "control_request", "request_id": subtype, "request": {"subtype": subtype}}
            process.stdin.write(json.dumps(request).encode() + b"\n")
        process.stdin.flush()
        for line in process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            response = message.get("response") if isinstance(message, dict) else None
            if isinstance(response, dict) and response.get("request_id") == "get_usage":
                found = read_answer(response.get("response") or {})
                if found:
                    return found
                break
    except OSError:
        pass
    finally:
        late.cancel()
        kill_tree(process)
        process.communicate()
    raise TaskfyError("O Claude Code não informou os limites do plano.")
