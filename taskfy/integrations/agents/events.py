"""What an agent reports while it works. Every engine speaks its own protocol and answers with these."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Command:
    """A skill or command that is called with '/name'."""

    name: str
    description: str = ""


@dataclass(frozen=True)
class Started:
    """The conversation is open. `session_id` is what reopens it later."""

    session_id: str
    model: str = ""
    models: tuple[tuple[str, str], ...] = ()  # (id, name)
    commands: tuple[Command, ...] = ()
    mode: str = ""  # The one in use, when the program says so. It may refuse the one that was asked for.


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class TextDropped:
    """What was being written is lost, and another one starts the answer again."""


@dataclass(frozen=True)
class TextBlock:
    """A finished piece of the answer. Replaces what the deltas showed."""

    text: str
    by: str = ""  # Which computer it came from, when that can change.


@dataclass(frozen=True)
class ToolStarted:
    id: str
    title: str
    detail: str = ""


@dataclass(frozen=True)
class ToolFinished:
    id: str
    ok: bool = True
    output: str = ""


@dataclass(frozen=True)
class Option:
    id: str
    text: str
    allow: bool = True


@dataclass(frozen=True)
class Question:
    text: str
    choices: tuple[str, ...]
    many: bool = False


@dataclass(frozen=True)
class PermissionAsked:
    """The agent waits until `Agent.answer` is called with this id."""

    id: str
    title: str
    detail: str = ""
    options: tuple[Option, ...] = ()
    questions: tuple[Question, ...] = ()


@dataclass(frozen=True)
class PermissionWithdrawn:
    id: str


@dataclass(frozen=True)
class Tokens:
    model: str = ""
    input: int = 0
    output: int = 0
    cached: int = 0
    cost_usd: float | None = None  # at the price list of the API, None when the engine does not say


@dataclass(frozen=True)
class Limit:
    """How much of the plan was used in one window of time."""

    kind: str  # five_hour, seven_day or another name the server gives
    percent: float
    resets_at: str = ""  # ISO, in UTC
    state: str = ""  # warning when it is close and over when it ended, as the server says


@dataclass(frozen=True)
class LimitsSeen:
    limits: tuple[Limit, ...]


@dataclass(frozen=True)
class TurnFinished:
    usage: tuple[Tokens, ...] = ()
    # True when `usage` counts the whole conversation, not only this turn.
    cumulative: bool = False
    error: str = ""
    stopped: bool = False
    needs_login: bool = False
    # The AI could not be used at all: no plan left, no sign-in or no internet. Another one may take its place.
    unavailable: bool = False


@dataclass(frozen=True)
class Closed:
    """The program ended. `error` is empty when that was asked for."""

    error: str = ""


Event = (
    Started | TextDelta | TextBlock | ToolStarted | ToolFinished
    | PermissionAsked | PermissionWithdrawn | LimitsSeen | TurnFinished | Closed
)  # fmt: skip


@dataclass
class Launch:
    """How to open a conversation."""

    folder: str
    session_id: str = ""
    fork: bool = False  # Go on from a copy of `session_id`, which stays as it is.
    agent: str = ""  # Name of an agent of the user, see profiles.py.
    model: str = ""
    mode: str = "ask"  # ask, edits, plan, auto or free
    instructions: str = ""
    chrome: bool = False  # Use the user's own Chrome, through the extension of Claude.
    reads: str = ""  # One more folder it may read: the attachments.
    # Command that starts the Taskfy tools (MCP over stdio), and its environment.
    tools_command: list[str] = field(default_factory=list)
    # The same tools answered by this process, for the engines that can ask through the open pipe.
    tools: Callable[[str, dict], str] | None = None
    # Goes once with the first message: the tools that changed since the conversation loaded them.
    news: str = ""
    # Without skills, plugins, hooks, connectors and the tools for code: much less is read with each message.
    light: bool = False
    tools_env: dict[str, str] = field(default_factory=dict)
    # The folder may have hooks and servers of its own, which run without asking.
    trusted: bool = True
    kept: tuple[str, ...] = ()  # Files that the user keeps from every AI.
    # Whether the user already agreed to a Taskfy tool that would ask. Asked each time.
    may: Callable[[str, dict], bool] = lambda _name, _fields: False
