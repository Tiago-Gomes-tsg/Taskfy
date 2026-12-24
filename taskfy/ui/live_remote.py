"""Discord, OBS and the house, used from the other devices when the control of this computer is allowed.

The passwords and tokens are written in this computer and never leave it.
"""

from __future__ import annotations

from PySide6.QtCore import Signal

from taskfy.core.errors import ValidationError
from taskfy.ui.control_remote import ALLOWED, ControlDoor
from taskfy.ui.door import Door


class LiveDoor(Door):
    """Nothing here touches the interface, so it all runs in the threads of the connection."""

    allowed_key = ALLOWED
    refusal = ControlDoor.refusal
    changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(services.settings_service, parent)
        self.obs, self.discord, self.home = services.obs_service, services.discord_service, services.home_service
        for method, path, handler in (
            ("GET", "/controle/transmissao", lambda _request: self.state()),
            ("POST", "/controle/transmissao", self._act),
            ("GET", "/controle/casa", lambda _request: self.home.state()),
            ("POST", "/controle/casa", self._turn),
        ):
            services.link.routes.add(method, path, self._away(handler))

    def state(self) -> dict:
        return {"obs": self.obs.state(), "discord": self.discord.state()}

    def _act(self, request) -> dict:
        data = request.json()
        action, value = str(data.get("action") or ""), data.get("value")
        if action == "scene":
            self.obs.use_scene(str(value or ""))
        elif action == "record":
            self.obs.record(value is True)
        elif action == "obs_mute":
            self.obs.mute(str(data.get("name") or ""), value is True)
        elif action == "mic_mute":
            self.discord.mute(value is True)
        else:
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        self.changed.emit()
        return self.state()

    def _turn(self, request) -> dict:
        data = request.json()
        self.home.turn_one(str(data.get("id") or ""), data.get("on") is True)
        return self.home.state()
