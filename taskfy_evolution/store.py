"""What the self-improvement remembers, in a file apart from the database.

Restoring a backup of the database must not turn the free mode on or bring back an old limit.
"""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "settings": {
        "automatic": False,
        "free": False,
        "monthly_tokens": 1_000_000,
        "python": "",
        "repository": "https://github.com/Tiago-Gomes-tsg/Taskfy.git",
    },
    "active": "",  # The version that opens. Empty is the installed program itself.
    "trial": None,  # {"id", "previous", "starts"} while the active version has not proved that it works.
    "base": None,  # {"id", "commit"} of the source the improvements start from.
    "versions": [],
    "items": [],
    "usage": [],
    "events": [],
    "seen": [],  # Errors and updates already turned into an item.
    "last": {},  # When each automatic job last ran.
    "next_id": 1,
}
KEEP_EVENTS = 200


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, folder: Path):
        self.path = folder / "estado.json"
        self._lock = threading.RLock()

    def read(self) -> dict[str, Any]:
        with self._lock:
            state = copy.deepcopy(DEFAULTS)
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                # Without a readable state, the installed program opens and nothing is allowed by itself.
                return state
            if isinstance(saved, dict):
                settings = state["settings"] | (saved.get("settings") or {})
                state |= {key: value for key, value in saved.items() if key in DEFAULTS}
                state["settings"] = settings
            return state

    def update(self, change: Callable[[dict[str, Any]], Any]) -> Any:
        """Read, change and write as one step. Returns what `change` returns."""
        with self._lock:
            state = self.read()
            result = change(state)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            partial = self.path.with_suffix(".parcial")
            partial.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            partial.replace(self.path)
            return result


def add_event(state: dict[str, Any], kind: str, text: str) -> None:
    state["events"] = [*state["events"], {"at": now(), "kind": kind, "text": text}][-KEEP_EVENTS:]


def find(rows: list[dict], wanted: object) -> dict | None:
    return next((row for row in rows if row["id"] == wanted), None)


def activate(state: dict[str, Any], version_id: str) -> None:
    """Make a new version open next time, on trial."""
    # When the last one never opened, the way back is still the one that was working.
    previous = state["trial"]["previous"] if state["trial"] else state["active"]
    state["active"] = version_id
    state["trial"] = {"id": version_id, "previous": previous, "starts": 0}


def roll_back(state: dict[str, Any], reason: str) -> None:
    """Return to the version before the active one."""
    version = find(state["versions"], state["active"])
    if not version:
        return
    target = state["trial"]["previous"] if state["trial"] else version["previous"]
    # Everything between the two versions leaves together.
    current: dict | None = version
    while current and current["id"] != target:
        for item in state["items"]:
            if item.get("version") == current["id"] and item["status"] == "installed":
                item["status"] = "reverted"
        current = find(state["versions"], current["previous"])
    state["active"], state["trial"] = target, None
    add_event(state, "bad", reason)
