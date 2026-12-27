"""The accounts connected in this computer, passed to the other devices of the person.

Two clicks stand between a password and another device: the owner of this computer chooses to which devices it gives,
and the person in the other one chooses whether to receive. After that, what is connected later goes by itself.

What goes, and what does not (official pages read in December 2026; see docs/conexao-entre-aparelhos.md):
- The keys that the person created for the sites go entire: GitHub, Steam, Gemini, Home Assistant and the like.
- Of Google, Spotify and Discord only the registration of the app goes, and the person signs in once on each device.
  Their accesses are renewed on each device, and a renewal in one can turn off the access of the other.
- The plan of Claude stays out: Anthropic does not let other programs collect or keep that login.
- OBS stays out because the password belongs to the OBS of one computer.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from urllib.parse import urlsplit

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services import (
    agent_service,
    discord_service,
    github_service,
    home_service,
    spotify_service,
    steam_service,
    world_service,
)
from taskfy.core.services.reading_service import secret_name
from taskfy.link.errors import LinkError
from taskfy.link.service import AGAIN, LinkService

logger = logging.getLogger(__name__)

GIVE = "accounts.give"  # The devices that may take the accounts of this computer.
TAKE = "accounts.take"  # {device: whether the person wants the accounts of it here}
GIVEN = "accounts.given"  # {device: names of what it took}, to say what to change when it is lost.
TAKEN = "accounts.taken"  # Secret. {account: from whom it came and what it was}
SALT = "accounts.salt"  # Secret.
LOOK_EVERY = 60
PROMISE_SECONDS = 180  # From the click in Permitir until the device enters.
MOST = 200
REFUSAL = "Este computador não está passando as contas para este aparelho. No computador, abra Aparelhos e clique em Passar contas."


@dataclass(frozen=True)
class Account:
    name: str
    read: Callable[[], dict | None]
    keep: Callable[[dict], None]
    # Only the registration of the app goes, and the person still has to sign in.
    sign_in: bool = False


def _text(data: dict, key: str, pattern: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not re.fullmatch(pattern, value, re.ASCII):
        raise ValidationError("O outro aparelho enviou uma conta que o Taskfy não reconhece.")
    return value


ANY = r"[^\r\n]{1,4000}"


class AccountSharing:
    def __init__(self, link: LinkService, settings, *, github, steam, agent, home, world, reading, anime, google, spotify, discord):
        self.link, self.settings = link, settings
        self.github, self.steam, self.agent, self.home, self.world = github, steam, agent, home, world
        self.reading, self.anime = reading, anime
        self.google, self.spotify, self.discord = google, spotify, discord
        self._lock = threading.RLock()
        self._looked: dict[str, float] = {}
        self._offers: dict[str, list[dict]] = {}
        self._promises: dict[str, float] = {}
        link.routes.add("GET", "/contas", self._serve_list)
        link.routes.add("POST", "/contas/receber", self._serve_values)
        link.listen(self._news)
        link.after_sync.append(self._after_sync)

    # What this computer has

    def _accounts(self) -> dict[str, Account]:
        found = {
            "github": Account("GitHub", self._read_github, self._keep_github),
            "steam": Account("Steam", self._reader(steam_service.KEY), self._keep_steam),
            "gemini": Account("Gemini", self._reader(agent_service.GEMINI_KEY), self._keep_gemini),
            "hermes": Account("Hermes", self._read_hermes, self._keep_hermes),
            "home": Account("Casa (Home Assistant)", self._read_home, self._keep_home),
            "norway": Account("Navios da Noruega", self._read_norway, self._keep_norway),
            "google": Account("Google", self._read_google, self._keep_google, sign_in=True),
            "spotify": Account("Spotify", lambda: self._read_client(spotify_service.CLIENT_ID), self._keep_spotify, sign_in=True),
            "discord": Account("Discord", lambda: self._read_client(discord_service.CLIENT_ID), self._keep_discord, sign_in=True),
        }
        # Only of what is in the list of this device too: a password never arrives for an address that nobody added here.
        for item in self.reading.list_repositories():
            if item.username:
                found[f"repository:{item.url}"] = Account(
                    f"Leitura: {item.name}", lambda url=item.url: self._read_password(url),
                    lambda data, url=item.url: self.settings.set_secret(secret_name(url), _text(data, "password", ANY)),
                )  # fmt: skip
        for server in self.anime.servers():
            found[f"jellyfin:{server}"] = Account(
                f"Jellyfin: {urlsplit(server).hostname or server}", lambda at=server: self._read_jellyfin(at),
                lambda data, at=server: self._keep_jellyfin(at, data),
            )  # fmt: skip
        return found

    def _reader(self, name: str) -> Callable[[], dict | None]:
        def read() -> dict | None:
            key = self.settings.get_secret(name)
            return {"key": key} if key else None

        return read

    def _read_client(self, name: str) -> dict | None:
        client = self.settings.get(name)
        return {"client_id": client} if client else None

    def _read_github(self) -> dict | None:
        token = self.settings.get_secret(github_service.TOKEN)
        if not token:
            return None
        return {"token": token, "alerts": self.settings.get_secret(github_service.ALERTS) or "", "login": self.github.login()}

    def _keep_github(self, data: dict) -> None:
        token, alerts = _text(data, "token", r"github_pat_\w{20,300}"), _text(data, "alerts", r"(ghp_\w{20,300})?")
        login = _text(data, "login", r"[\w-]{1,100}")
        self.settings.set_secret(github_service.TOKEN, token)
        if alerts:
            self.settings.set_secret(github_service.ALERTS, alerts)
        else:
            self.settings.delete_secret(github_service.ALERTS)
        self.settings.set(github_service.LOGIN, login)

    def _keep_steam(self, data: dict) -> None:
        self.settings.set_secret(steam_service.KEY, _text(data, "key", r"[0-9A-Fa-f]{32}"))

    def _keep_gemini(self, data: dict) -> None:
        self.agent.save_gemini(_text(data, "key", r"[\w.-]{20,200}"), self.agent.gemini_model())

    def _read_hermes(self) -> dict | None:
        found = self.agent.hermes_settings()
        # One that runs in this computer is of no use to another.
        if not found["has_key"] or not found["model"] or not found["address"].startswith("https://"):
            return None
        return {"address": found["address"], "model": found["model"], "key": self.agent.hermes_key()}

    def _keep_hermes(self, data: dict) -> None:
        self.agent.save_hermes(_text(data, "address", r"https://[^\s]{1,500}"), _text(data, "model", ANY), _text(data, "key", r"\S{1,1000}"))

    def _read_home(self) -> dict | None:
        address = self.home.address()
        token = self.settings.get_secret_of(home_service.TOKEN, address) if address else ""
        return {"address": address, "token": token} if token else None

    def _keep_home(self, data: dict) -> None:
        self.home.keep(_text(data, "address", r"https?://[^\s]{1,500}"), _text(data, "token", r"\S{1,4000}"))

    def _read_norway(self) -> dict | None:
        kept = json.loads(self.settings.get_secret(world_service.NORWAY_SECRET) or "null")
        return {"client_id": kept[0], "secret": kept[1]} if kept else None

    def _keep_norway(self, data: dict) -> None:
        self.settings.set_secret(world_service.NORWAY_SECRET, json.dumps([_text(data, "client_id", ANY), _text(data, "secret", ANY)]))

    def _read_password(self, url: str) -> dict | None:
        password = self.settings.get_secret(secret_name(url))
        return {"password": password} if password else None

    def _read_jellyfin(self, server: str) -> dict | None:
        try:
            session = self.anime.session(server)
        except ValidationError:
            return None
        return {"user_id": session.user_id, "token": session.token}

    def _keep_jellyfin(self, server: str, data: dict) -> None:
        self.anime.keep_session(server, _text(data, "user_id", r"[\w-]{1,100}"), _text(data, "token", r"[\w-]{1,300}"))

    def _read_google(self) -> dict | None:
        return self.google.client()

    def _keep_google(self, data: dict) -> None:
        self.google.keep_client(_text(data, "client_id", r"[\w.-]{10,200}"), _text(data, "client_secret", r"[\w.-]{0,200}"))

    def _keep_spotify(self, data: dict) -> None:
        self.settings.set(spotify_service.CLIENT_ID, _text(data, "client_id", r"[0-9a-fA-F]{32}"))

    def _keep_discord(self, data: dict) -> None:
        self.settings.set(discord_service.CLIENT_ID, _text(data, "client_id", r"\d{15,22}"))

    def _read(self, account: Account) -> dict | None:
        try:
            return account.read()
        except (TaskfyError, ValueError, TypeError, IndexError, KeyError):
            return None

    def names(self) -> list[str]:
        """What this computer could pass."""
        return [account.name for account in self._accounts().values() if self._read(account)]

    def signed_in(self, key: str) -> bool:
        """Whether nothing is missing for an account of `sign_in`."""
        service = {"google": self.google.is_connected, "spotify": self.spotify.connected, "discord": self.discord.configured}
        return key not in service or service[key]()

    # Who may take them

    def _table(self, name: str) -> dict:
        try:
            found = json.loads(self.settings.get(name) or "{}")
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    def _change(self, name: str, device_id: str, value: object) -> None:
        with self._lock:
            table = self._table(name)
            if value is None:
                table.pop(device_id, None)
            else:
                table[device_id] = value
            self.settings.set(name, json.dumps(table, ensure_ascii=False))

    def gives_to(self, device_id: str) -> bool:
        return self._table(GIVE).get(device_id) is True

    def give_to(self, device_id: str, on: bool) -> None:
        if on and not self.link.store.peer(device_id):
            raise LinkError("Este aparelho não está conectado à sua conta.", 404)
        self._change(GIVE, device_id, on or None)

    def given_to(self, device_id: str) -> list[str]:
        """What the device already took. Turning off here does not take it back."""
        found = self._table(GIVEN).get(device_id)
        return [str(name) for name in found] if isinstance(found, list) else []

    def promise(self, device_id: str) -> None:
        """The person allowed the device to enter and to take the accounts. It has not entered yet."""
        self._promises[device_id] = time.monotonic()

    def _news(self, subject: str) -> None:
        if subject.startswith(AGAIN):
            device_id = subject.removeprefix(AGAIN)
            # What was chosen before is not for whoever entered now.
            for name in (GIVE, TAKE):
                self._change(name, device_id, None)
            self._forget_offer(device_id)
            self._fulfil(device_id)
        elif subject == "devices":
            here = {peer.device_id for peer in self.link.devices()}
            for name in (GIVE, TAKE, GIVEN):
                for device_id in self._table(name).keys() - here:
                    self._change(name, device_id, None)
            for device_id in self._offers.keys() - here:
                self._forget_offer(device_id)
            for device_id in here & self._promises.keys():
                self._fulfil(device_id)

    def _fulfil(self, device_id: str) -> None:
        asked = self._promises.get(device_id)
        if asked is None:
            return
        if time.monotonic() - asked > PROMISE_SECONDS:
            self._promises.pop(device_id, None)
        elif self.link.store.peer(device_id):
            self._promises.pop(device_id, None)
            self.give_to(device_id, True)

    def _serve_list(self, request) -> dict:
        self._require(request.device_id)
        # What came from another device is asked there. Otherwise, disconnecting here would bring it back from here to there.
        taken = self._taken()
        found = [
            {"id": key, "name": account.name, "sign_in": account.sign_in, "mark": self._mark(data)}
            for key, account in self._accounts().items()
            if (data := self._read(account)) and not _came(taken.get(key), data)
        ]
        return {"accounts": found[:MOST]}

    def _serve_values(self, request) -> dict:
        self._require(request.device_id)
        wanted = request.json().get("ids")
        if not isinstance(wanted, list):
            raise LinkError("Pedido inválido.")
        accounts, found, names = self._accounts(), {}, self.given_to(request.device_id)
        for key in wanted[:MOST]:
            if isinstance(key, str) and key in accounts and (data := self._read(accounts[key])):
                found[key] = data
                if accounts[key].name not in names:
                    names.append(accounts[key].name)
        self._change(GIVEN, request.device_id, names)
        return {"accounts": found}

    def _require(self, device_id: str) -> None:
        if not self.gives_to(device_id):
            raise LinkError(REFUSAL, 403)
        if not self.link.only_us(device_id):
            # The device that introduced this one still knows its password.
            raise LinkError("Os dois aparelhos ainda estão combinando uma senha. Tente de novo em um minuto.", 409)

    def _mark(self, data: dict) -> str:
        """Tells the other device that something changed, and nothing about what it is."""
        with self._lock:
            if not (salt := self.settings.get_secret(SALT)):
                salt = secrets.token_hex(32)
                self.settings.set_secret(SALT, salt)
        return hmac.new(salt.encode(), _dump(data), hashlib.sha256).hexdigest()

    # What the others have

    def offers(self) -> list[tuple[str, list[str]]]:
        """The computers that would pass their accounts, and the person has not said yet if they are wanted here."""
        answered = self._table(TAKE)
        return [(key, [item["name"] for item in found]) for key, found in list(self._offers.items()) if key not in answered and found]

    def takes_from(self, device_id: str) -> bool:
        return self._table(TAKE).get(device_id) is True

    def refused(self, device_id: str) -> bool:
        """The person said no, and the other computer still offers."""
        return self._table(TAKE).get(device_id) is False and bool(self._offers.get(device_id))

    def answer_offer(self, device_id: str, wanted: bool) -> list[str]:
        """Goes to the network when wanted. Returns the names of what came."""
        self._change(TAKE, device_id, wanted)
        return self.look(device_id) if wanted else []

    def stop_taking(self, device_id: str) -> None:
        self._change(TAKE, device_id, False)

    def missing_sign_in(self) -> list[tuple[str, str]]:
        """What came from another device and only waits for the person to sign in: key and name."""
        accounts, taken = self._accounts(), self._taken()
        return [(key, accounts[key].name) for key in ("google", "spotify", "discord") if key in taken and not self.signed_in(key)]

    def _after_sync(self, device_id: str) -> None:
        if time.monotonic() - self._looked.get(device_id, -LOOK_EVERY) < LOOK_EVERY:
            return
        self._looked[device_id] = time.monotonic()
        try:
            self.look(device_id)
        except LinkError as exc:
            if exc.status not in (403, 404, 409):  # Not passing, or an older version.
                raise
            if exc.status == 403:
                self._forget_offer(device_id)

    def _forget_offer(self, device_id: str) -> None:
        self._looked.pop(device_id, None)
        self._offers.pop(device_id, None)

    def look(self, device_id: str) -> list[str]:
        """Ask one computer what it has. Takes what is new when the person wants the accounts of it."""
        found = self.link.ask(device_id, "GET", "/contas").get("accounts")
        items = [item for item in found[:MOST] if _is_item(item)] if isinstance(found, list) else []
        accounts = self._accounts()
        known = [item for item in items if item["id"] in accounts]
        before, self._offers[device_id] = self._offers.get(device_id), known
        if not self.takes_from(device_id):
            if before != known:
                self.link.tell("accounts")
            return []
        with self._lock:
            taken = self._taken()
            wanted = [item["id"] for item in known if self._is_new(device_id, item, accounts[item["id"]], taken)]
        if not wanted:
            return []
        values = self.link.ask(device_id, "POST", "/contas/receber", {"ids": wanted}).get("accounts")
        came = []
        with self._lock:
            # The person may have connected one, or given up, while the answer was on its way.
            if not isinstance(values, dict) or not self.takes_from(device_id) or not self.link.store.peer(device_id):
                return []
            taken, marks = self._taken(), {item["id"]: item for item in known}
            for key in wanted:
                data = values.get(key)
                if not isinstance(data, dict) or not self._is_new(device_id, marks[key], accounts[key], taken):
                    continue
                try:
                    accounts[key].keep(data)
                except TaskfyError as exc:
                    logger.warning("Uma conta recebida não foi guardada: %s", exc)
                    continue
                taken[key] = {"from": device_id, "mark": marks[key]["mark"], "own": _digest(self._read(accounts[key]))}
                came.append(accounts[key].name)
            self.settings.set_secret(TAKEN, json.dumps(taken))
        if came:
            self.link.tell("accounts")
        return came

    def _taken(self) -> dict:
        with suppress(ValueError, TaskfyError):
            found = json.loads(self.settings.get_secret(TAKEN) or "{}")
            return found if isinstance(found, dict) else {}
        return {}

    def _is_new(self, device_id: str, item: dict, account: Account, taken: dict) -> bool:
        """What the person connected here is never replaced, and what they disconnected here does not come back by itself."""
        here, old = self._read(account), taken.get(item["id"])
        if here and not (old and old["own"] == _digest(here) and old["from"] == device_id):
            return False
        return not (old and old["from"] == device_id and old["mark"] == item["mark"])


def _is_item(item: object) -> bool:
    return isinstance(item, dict) and all(isinstance(item.get(key), str) for key in ("id", "name", "mark"))


def _came(old: dict | None, data: dict) -> bool:
    return bool(old) and old["own"] == _digest(data)


def _dump(data: dict | None) -> bytes:
    return json.dumps(data, sort_keys=True).encode()


def _digest(data: dict | None) -> str:
    return hashlib.sha256(_dump(data)).hexdigest()
