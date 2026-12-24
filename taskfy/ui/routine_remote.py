"""The routines of this computer, used and changed from the other devices, when the control is allowed."""

from __future__ import annotations

from dataclasses import asdict

from PySide6.QtCore import Signal
from PySide6.QtGui import QGuiApplication

from taskfy.core.errors import ValidationError
from taskfy.core.services.routine_service import ICONS, MODELS, Routine
from taskfy.ui.control_remote import ALLOWED, ControlDoor
from taskfy.ui.door import Door, number


class RoutineDoor(Door):
    """Nothing here touches the interface, so it all runs in the threads of the connection."""

    allowed_key = ALLOWED
    refusal = ControlDoor.refusal
    changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(services.settings_service, parent)
        self.service = services.routine_service
        for method, path, handler in (
            ("GET", "/controle/rotinas", lambda _request: self.state()),
            ("POST", "/controle/rotinas", self._act),
            ("GET", "/controle/rotinas/opcoes", lambda _request: self._options()),
        ):
            services.link.routes.add(method, path, self._away(handler))

    def state(self) -> dict:
        return {"routines": [self._shown(item) for item in self.service.routines()]}

    @staticmethod
    def _shown(item: Routine) -> dict:
        return asdict(item) | {"summary": item.summary()}

    def _options(self) -> dict:
        """What a routine can have in this computer."""
        return {
            "programs": self.service.programs(),
            "wallpapers": self.service.wallpapers(),
            "icons": list(ICONS.items()),
            "models": list(MODELS),
        } | self.service.extras()

    @staticmethod
    def _home(items: object) -> list[dict] | None:
        if items is None:
            return None  # A phone from before this step.
        if not isinstance(items, list) or not all(isinstance(item, dict) and "id" in item for item in items):
            raise ValidationError("Pedido inválido: aparelhos.")
        return [{"id": str(item["id"]), "on": bool(item.get("on", True))} for item in items]

    def _act(self, request) -> dict:
        data = request.json()
        action, routine_id = str(data.get("action") or ""), str(data.get("id") or "")[:64]
        if action == "run":
            return {"problems": self.service.run(routine_id, len(QGuiApplication.screens()))}
        if action == "save":
            programs, volume = data.get("programs") or [], data.get("volume")
            if not isinstance(programs, list):
                raise ValidationError("Pedido inválido: programas.")
            self.service.save(
                name=str(data.get("name") or ""),
                icon=str(data.get("icon") or "routine"),
                programs=[str(item) for item in programs],
                volume=None if volume is None else number(volume, "volume"),
                wallpaper=str(data.get("wallpaper") or ""),
                **{key: str(data[key] or "") for key in ("scene", "record", "mic") if key in data},
                home=self._home(data.get("home")),
                routine_id=routine_id,
            )
        elif action == "remove":
            self.service.remove(routine_id)
        else:
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        self.changed.emit()
        return self.state()
