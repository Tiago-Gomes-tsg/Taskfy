from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Event:
    name: str
    payload: dict[str, Any]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[Event], None]]] = defaultdict(list)

    def subscribe(self, name: str, callback: Callable[[Event], None]) -> None:
        self._subscribers[name].append(callback)

    def publish(self, name: str, **payload: Any) -> None:
        event = Event(name=name, payload=payload)
        for callback in list(self._subscribers.get(name, [])):
            callback(event)
