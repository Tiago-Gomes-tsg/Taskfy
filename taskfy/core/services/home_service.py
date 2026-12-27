from __future__ import annotations

from taskfy.core.errors import (
    IntegrationUnavailableError,
    NotFoundError,
    TaskfyError,
    ValidationError,
)
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.text import fold
from taskfy.integrations import home_assistant

ADDRESS = "home.address"
TOKEN = "home.token"
# Only what is safe to turn on from afar. Locks, alarms, gates and heaters stay out on purpose.
KINDS = {
    "light": "Luzes",
    "switch": "Tomadas e interruptores",
    "media_player": "TV e som",
    "fan": "Ventiladores",
    "scene": "Cenas",
}


def _is_safe_scene(members: object) -> bool:
    """A scene can also open a lock or a gate. Some, as the ones of Philips Hue, do not say what they change."""
    members = [members] if isinstance(members, str) else members if isinstance(members, list) else []
    return all(str(member).partition(".")[0] in KINDS for member in members)


class HomeService:
    """The lights, plugs and TV of the house. Everything here waits for the network, so use a thread."""

    def __init__(self, settings: SettingsService):
        self.settings = settings

    def address(self) -> str:
        return self.settings.get(ADDRESS) or ""

    def configured(self) -> bool:
        return bool(self.address())

    def connect(self, address: str, token: str) -> None:
        address, token = home_assistant.clean_address(address), token.strip()
        if not token or not token.isascii() or any(mark.isspace() for mark in token):
            raise ValidationError("Cole o token inteiro, sem espaços.")
        self._check_online(address)
        found = home_assistant.ask(address, token, "GET", "")
        if not isinstance(found, dict) or "message" not in found:
            raise ValidationError("Quem respondeu neste endereço não é o Home Assistant.")
        self.keep(address, token)

    def keep(self, address: str, token: str) -> None:
        address = home_assistant.clean_address(address)
        self.settings.set_secret_of(TOKEN, address, token)
        self.settings.set(ADDRESS, address)

    def disconnect(self) -> None:
        self.settings.delete_secret(TOKEN)
        self.settings.set(ADDRESS, "")

    def _check_online(self, address: str) -> None:
        offline = self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external")
        if offline and not home_assistant.is_local(address):
            raise IntegrationUnavailableError("O modo offline está ligado, e este endereço fica fora da sua rede.")

    def _ask(self, method: str, path: str, body: dict | None = None) -> object:
        if not self.configured():
            raise IntegrationUnavailableError("Conecte o Home Assistant primeiro, em Casa.")
        address = self.address()
        self._check_online(address)
        return home_assistant.ask(address, self.settings.get_secret_of(TOKEN, address), method, path, body)

    def devices(self) -> list[dict]:
        found = self._ask("GET", "states")
        items = []
        for state in found if isinstance(found, list) else []:
            identity = str(state.get("entity_id") or "")
            kind = identity.partition(".")[0]
            if kind not in KINDS:
                continue
            about = state.get("attributes") or {}
            if kind == "scene" and not _is_safe_scene(about.get("entity_id")):
                continue
            value = str(state.get("state") or "")
            items.append(
                {
                    "id": identity,
                    "name": str(about.get("friendly_name") or identity),
                    "kind": kind,
                    "on": kind != "scene" and value not in ("off", "standby", "unavailable", "unknown", ""),
                    "available": value != "unavailable",
                }
            )
        order = list(KINDS)
        return sorted(items, key=lambda item: (order.index(item["kind"]), fold(item["name"])))

    def state(self) -> dict:
        """What the screens show. It never fails because the house does not answer."""
        answer = {"configured": self.configured(), "problem": "", "devices": [], "kinds": KINDS}
        if answer["configured"]:
            try:
                answer["devices"] = self.devices()
            except TaskfyError as exc:
                answer["problem"] = str(exc)
        return answer

    def turn(self, wanted: list[dict]) -> list[str]:
        """Each one has `id`, `name` and `on`. Answers what did not work."""
        known = {item["id"]: item for item in self.devices()}
        problems = [f"{item['name']}: não está mais no Home Assistant." for item in wanted if item["id"] not in known]
        problems += [
            f"{item['name']}: não está respondendo." for item in wanted if item["id"] in known and not known[item["id"]]["available"]
        ]
        ready = [item for item in wanted if item["id"] in known and known[item["id"]]["available"]]
        calls: dict[tuple[str, str], list[str]] = {}
        for item in ready:
            kind = item["id"].partition(".")[0]
            action = "turn_on" if item["on"] or kind == "scene" else "turn_off"
            calls.setdefault((kind, action), []).append(item["id"])
        for (kind, action), ids in calls.items():
            try:
                self._ask("POST", f"services/{kind}/{action}", {"entity_id": ids})
            except home_assistant.HomeAwayError:
                raise
            except TaskfyError as exc:
                problems.append(f"{', '.join(known[key]['name'] for key in ids)}: {exc}")
        return problems

    def turn_one(self, identity: str, on: bool) -> None:
        item = next((item for item in self.devices() if item["id"] == identity), None)
        if not item:
            raise NotFoundError("Este aparelho não está mais no Home Assistant.")
        if problems := self.turn([item | {"on": on}]):
            raise TaskfyError(problems[0])
