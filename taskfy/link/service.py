from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import sys
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from taskfy.core.errors import ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.shared_notes import SharedNotes
from taskfy.link import discovery
from taskfy.link.errors import LinkError, UnreachableError
from taskfy.link.http import (
    CHUNK,
    FileReply,
    LinkServer,
    Request,
    Response,
    Routes,
    open_request,
    see_certificate,
)
from taskfy.link.identity import default_name, load_identity
from taskfy.link.knock import Door, commitment, is_near, shared_number
from taskfy.link.library import (
    SHA256,
    Library,
    LibraryItem,
    SharedFolder,
    content_type,
    hash_file,
    kind_of,
    safe_name,
)
from taskfy.link.pairing import CODE_LENGTH, PairingDesk, clean_code, proof
from taskfy.link.relay import Relay
from taskfy.link.store import LinkStore, Peer
from taskfy.link.sync import SyncEngine

logger = logging.getLogger(__name__)

DEFAULT_PORT = 47810
# For the Taskfy of another person who uses the same computer. 47811 is the one of the discovery.
OTHER_PORTS = range(47812, 47820)
OWN_PORT = "link.port"
TOKENS = "link.tokens"
MET = "link.met"  # {device: {who introduced it: password}}. The one who introduced knows it too.
PRIVATE = "p1."  # Starts the passwords that only the two devices know.
PRIVATE_TOKEN = re.compile(r"p1\.[\w-]{43}")
INTRODUCTIONS = "link.introductions"
TAKEN_OUT = "link.taken_out"  # {device: what is needed to have it back}, of the ones that another device removed.
MOST_TAKEN_OUT = 20
KEEP_TAKEN_OUT = timedelta(days=30)
DEVICE_ID = re.compile(r"[0-9a-f]{32}")
DEVICE_KINDS = ("computer", "phone")
AGAIN = "again:"  # Subject of `listen`: a device that was already here was paired again.
SYNC_EVERY = 30
SYNC_AT_MOST = 120  # With one device, so that a slow one does not hold the news of the others.
SCAN_EVERY = 300
ONLINE_SECONDS = 90
SENT_PIECE = 4 * 1024 * 1024
CLOCKS_APART = timedelta(days=1)  # Between two devices of the same person.


class LinkService:
    """The group of devices of one person.

    Other parts of Taskfy reach the devices through `routes`, `request` and `online`.
    See docs/conexao-entre-aparelhos.md.
    """

    def __init__(
        self,
        data_dir: Path,
        db_path: Path,
        settings: SettingsService,
        library_folders: Callable[[], list[SharedFolder]] = list,
        titles: Callable[[], dict[str, str]] = dict,
        *,
        notes: SharedNotes | None = None,
        person: Callable[[], str] = str,
        port: int = DEFAULT_PORT,
        discovery_port: int = discovery.DISCOVERY_PORT,
        host: str = "0.0.0.0",
    ):
        self.settings = settings
        self.downloads_dir = data_dir / "arquivos"
        self._library_folders = library_folders
        self._person = person
        self._preferred_port = port
        self._discovery_port = discovery_port
        self._host = host
        self.identity = load_identity(data_dir / "secrets", settings.secrets)
        self.store = LinkStore(data_dir / "link.sqlite3")
        self.library = Library(self.store, self.identity.device_id, self.shared_folders, titles)
        self.sync = SyncEngine(db_path, self.store, self.identity.device_id, self.library.hashes, notes)
        self.desk = PairingDesk()
        self.door = Door()
        self.relay = Relay(self.open_remote)
        self.routes = Routes()
        self.routes.add("POST", "/pair", self._serve_pair, public=True)
        self.routes.add("POST", "/pair/ask", self._serve_ask, public=True)
        self.routes.add("POST", "/pair/show", self._serve_show, public=True)
        self.routes.add("POST", "/pair/wait", self._serve_wait, public=True)
        self.routes.add("POST", "/sync", self._serve_sync)
        self.routes.add("POST", "/token", self._serve_token)
        self.routes.add("GET", "/library", lambda _request: {"files": self.library.own_list()})
        self.routes.add("POST", "/library", self._serve_library)
        self.routes.add("GET", "/files/<file_id>", self._serve_file)
        self.routes.add("POST", "/files/<sha256>", self._serve_upload)

        self._listeners: list[Callable[[str], None]] = []
        self.after_sync: list[Callable[[str], None]] = []  # Called with the computer that has just synced.
        self._server: LinkServer | None = None
        self._beacon: discovery.Beacon | None = None
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._stopped.set()
        self._syncing = threading.Lock()
        self._secrets_lock = threading.RLock()
        self._members = threading.RLock()  # Held while somebody enters or leaves the group.
        self._receiving = threading.Lock()
        self._last_scan = 0.0
        self._seen: dict[str, float] = {}
        self._library_versions: dict[str, str] = {}
        self._arrived: dict[str, Path] = {}  # Files sent by another device, before the next scan.

    # State

    @property
    def device_id(self) -> str:
        return self.identity.device_id

    @property
    def name(self) -> str:
        """Two people may use the same computer, so the one that nobody named also says whose it is."""
        return self.settings.get("link.name") or default_name(self._person())

    def rename(self, name: str) -> None:
        name = name.strip()[:60]
        if not name:
            raise ValidationError("Informe um nome para este computador.")
        self.settings.set("link.name", name)
        self._wake.set()

    def enabled(self) -> bool:
        return self.settings.get_bool("link.enabled", False)

    def set_enabled(self, enabled: bool) -> None:
        self.settings.set_bool("link.enabled", enabled)
        if enabled:
            self.start()
        else:
            self.stop()

    def running(self) -> bool:
        return self._server is not None

    @property
    def port(self) -> int:
        return self._server.port if self._server else 0

    def devices(self) -> list[Peer]:
        return self.store.peers()

    def online(self, device_id: str) -> bool:
        return time.monotonic() - self._seen.get(device_id, -ONLINE_SECONDS) < ONLINE_SECONDS

    def listen(self, listener: Callable[[str], None]) -> None:
        """Be told when "devices", "data" or "library" change, or a device asks to enter ("knock"). It is called from other threads."""
        self._listeners.append(listener)

    def tell(self, subject: str) -> None:
        self._tell(subject)

    def _tell(self, subject: str) -> None:
        for listener in list(self._listeners):
            try:
                listener(subject)
            except Exception:
                logger.exception("Falha ao avisar sobre %s", subject)

    # Life cycle

    def start(self) -> None:
        if self._server:
            return
        self._server = LinkServer(self.identity, self.routes, self._authorize, self._ports(), self._host)
        if self._preferred_port and self.port != self.settings.get_int(OWN_PORT, 0):
            self.settings.set(OWN_PORT, str(self.port))
        self._server.expect([address for peer in self.store.peers() for address in peer.addresses])
        self._server.start()
        if not self._answer_searches():
            logger.warning("Outro programa usa a porta de descoberta. O pareamento pede o endereço.")
        self._stopped.clear()
        threading.Thread(target=self._work, name="taskfy-sync", daemon=True).start()

    def _ports(self) -> list[int]:
        """The one of the last time comes first, so that two people in this computer do not take turns with the same one."""
        if not self._preferred_port:
            return [0]
        last = self.settings.get_int(OWN_PORT, 0)
        return [*([last] if 1024 <= last < 65536 else []), self._preferred_port, *OTHER_PORTS]

    def _answer_searches(self) -> bool:
        with self._members:
            if not self._beacon and self._server:
                try:
                    self._beacon = discovery.Beacon(self._describe, self._discovery_port)
                except OSError:
                    return False
        return True

    def stop(self) -> None:
        self._stopped.set()
        self._wake.set()
        self.desk.close()
        self.door.close()
        self.relay.stop()
        with self._members:
            beacon, self._beacon = self._beacon, None
            server, self._server = self._server, None
        if beacon:
            beacon.stop()
        if server:
            server.stop()
        self._seen.clear()

    def _work(self) -> None:
        stopped = self._stopped
        while not stopped.is_set():
            self._wake.clear()
            try:
                self._answer_searches()  # An older Taskfy of another person holds the port until it closes.
                if time.monotonic() - self._last_scan > SCAN_EVERY or not self._last_scan:
                    self.scan_library()
                self.sync_all()
            except Exception:
                logger.exception("Falha ao sincronizar")
            self._wake.wait(SYNC_EVERY)

    def refresh_soon(self, *, files: bool = False) -> None:
        """Sync now, without waiting for the next round."""
        if files:
            self._last_scan = 0.0
        self._wake.set()

    def _describe(self) -> dict:
        return {"id": self.device_id, "name": self.name, "port": self.port}

    def _about_me(self) -> dict:
        return {
            "name": self.name,
            "kind": "computer",
            "port": self.port,
            "addresses": discovery.own_addresses(),
        }

    # Who may enter

    def _secret(self, name: str) -> dict:
        return json.loads(self.settings.get_secret(name) or "{}")

    def _tokens(self, device_id: str) -> list[str]:
        with self._secrets_lock:
            own = self._secret(TOKENS).get(device_id, [])
            return [*own, *self._secret(MET).get(device_id, {}).values()]

    def only_us(self, device_id: str) -> bool:
        """Whether nobody else knows a password of this device."""
        tokens = self._tokens(device_id)
        return bool(tokens) and all(token.startswith(PRIVATE) for token in tokens)

    def _add_token(self, device_id: str, token: str, *, replace: bool = False) -> None:
        with self._secrets_lock:
            tokens = self._secret(TOKENS)
            known = [] if replace else tokens.get(device_id, [])
            if token not in known:
                tokens[device_id] = [*known, token][-5:]
                self.settings.set_secret(TOKENS, json.dumps(tokens))
            if replace:
                self._drop_introduced(lambda device, _teller: device == device_id)

    def _drop_introduced(self, drop: Callable[[str, str], bool]) -> None:
        with self._secrets_lock:
            met = {
                device: {teller: token for teller, token in given.items() if not drop(device, teller)}
                for device, given in self._secret(MET).items()
            }
            self.settings.set_secret(MET, json.dumps({key: value for key, value in met.items() if value}))

    def _keep_private(self, device_id: str) -> None:
        """Both sides have a password of their own, so the ones that somebody else may know stop working."""
        with self._secrets_lock:
            tokens = self._secret(TOKENS)
            tokens[device_id] = [item for item in tokens.get(device_id, []) if item.startswith(PRIVATE)]
            self.settings.set_secret(TOKENS, json.dumps(tokens))
            self._drop_introduced(lambda device, _teller: device == device_id)

    def _make_private(self, device_id: str) -> None:
        """Agree on a new password with a device that was introduced, or that paired with an older version."""
        tokens = self._tokens(device_id)
        if not tokens or all(item.startswith(PRIVATE) for item in tokens):
            return
        # It is kept before it is sent, for the case in which only the answer is lost.
        fresh = next((item for item in tokens if item.startswith(PRIVATE)), "") or _new_token()
        self._add_token(device_id, fresh)
        try:
            self.ask(device_id, "POST", "/token", {"token": fresh})
        except LinkError as exc:
            if exc.status != 404:  # An older version does not know this.
                raise
            return
        self._keep_private(device_id)

    def _serve_token(self, request: Request) -> dict:
        token = str(request.json().get("token"))
        if not PRIVATE_TOKEN.fullmatch(token):
            raise LinkError("Pedido inválido.")
        with self._members:
            if not self.store.peer(request.device_id):
                raise LinkError("Este aparelho não está autorizado.", 401)
            self._add_token(request.device_id, token)
            self._keep_private(request.device_id)
        return {}

    def _drop_tokens(self, device_id: str) -> None:
        with self._secrets_lock:
            tokens = self._secret(TOKENS)
            tokens.pop(device_id, None)
            self.settings.set_secret(TOKENS, json.dumps(tokens))
            # It also knows the passwords that it gave to the others.
            self._drop_introduced(lambda device, teller: device_id in (device, teller))
            pairs = {
                k: v
                for k, v in self._secret(INTRODUCTIONS).items()
                if device_id not in k.split("|")
            }
            self.settings.set_secret(INTRODUCTIONS, json.dumps(pairs))

    def _authorize(self, device_id: str, token: str) -> bool:
        if not DEVICE_ID.fullmatch(device_id) or not token or not self.store.peer(device_id):
            return False
        given = token.encode()
        return any(
            secrets.compare_digest(known.encode(), given) for known in self._tokens(device_id)
        )

    def open_code(self) -> str:
        """Show a code that lets one new device in."""
        if not self.running():
            self.set_enabled(True)
        return self.desk.open()

    def invitation(self, code: str) -> str:
        """What the QR code says: where this device is, and the code."""
        return f"taskfy://parear?h={','.join(discovery.own_addresses())}&p={self.port}&c={code}"

    def nearby(self) -> list[dict]:
        found = discovery.find_devices(port=self._discovery_port)
        return [device for device in found if device["id"] != self.device_id]

    def join(self, address: str, port: int, code: str) -> Peer:
        """Enter the group of the device that shows `code`."""
        code = clean_code(code)
        if len(code) != CODE_LENGTH:
            raise ValidationError("O código tem 12 letras e números.")
        if not self.running():
            self.set_enabled(True)
        # The certificate has to be in the proof, so a first connection only looks at it.
        nonce = secrets.token_hex(16)
        seen = self._see_certificate(address, port)
        parts = (seen, self.identity.fingerprint, self.device_id, nonce)
        body = {
            "id": self.device_id,
            "fingerprint": self.identity.fingerprint,
            "nonce": nonce,
            "proof": proof(code, "client", *parts),
            "me": self._about_me(),
        }
        response = open_request(
            address, port, seen, "POST", "/pair", body=json.dumps(body).encode()
        )
        with response:
            answer = json.loads(response.read())
        if not secrets.compare_digest(
            str(answer.get("proof")).encode(), proof(code, "server", *parts).encode()
        ):
            raise LinkError("O outro aparelho não provou que conhece o código. Nada foi conectado.")
        self._admit(answer["id"], seen, answer["me"], str(answer["token"]), address)
        self.refresh_soon()
        return self.store.peer(answer["id"])

    def ask_to_join(
        self,
        address: str,
        port: int,
        show: Callable[[str], None],
        given_up: threading.Event,
        agreed: threading.Event,
    ) -> Peer | None:
        """Enter without a code. `show` receives the number that the other screen shows too.

        Nothing is accepted before `agreed`: the person here also has to say that the numbers are the same, because
        whoever answered at this address could give the permission by itself.
        """
        if not self.running():
            self.set_enabled(True)
        nonce = secrets.token_hex(16)
        seen = self._see_certificate(address, port)

        def send(path: str, data: dict) -> dict:
            body = json.dumps(data).encode()
            with open_request(address, port, seen, "POST", path, body=body) as response:
                return json.loads(response.read())

        try:
            begun = send("/pair/ask", {
                "id": self.device_id, "fingerprint": self.identity.fingerprint,
                "commitment": commitment(nonce), "me": self._about_me(),
            })  # fmt: skip
        except LinkError as exc:
            if exc.status == 401:
                raise LinkError("O Taskfy do outro computador é antigo. Atualize ou use um código.") from exc
            raise
        ticket = {"ticket": str(begun["ticket"])}
        parts = (seen, self.identity.fingerprint, self.device_id, nonce, str(begun["nonce"]))
        send("/pair/show", ticket | {"nonce": nonce})
        show(shared_number(*parts))
        answer: dict = {}
        while not given_up.wait(0.2 if answer else 1):
            if not answer:
                found = send("/pair/wait", ticket)
                answer = found if found.get("token") else {}
            if answer and agreed.is_set() and not given_up.is_set():
                self._admit(answer["id"], seen, answer["me"], str(answer["token"]), address)
                self.refresh_soon()
                return self.store.peer(answer["id"])
        return None

    def answer_knock(self, ticket: str, allowed: bool) -> bool:
        """What the owner of this computer decided. False when the request is over."""
        return self.door.answer(ticket, allowed)

    def _serve_ask(self, request: Request) -> dict:
        if not is_near(request.address):
            raise LinkError("Fora da sua rede, use um código.", 403)
        data = request.json()
        device_id, certificate, about = self._read_stranger(data)
        promise = str(data.get("commitment"))
        if not SHA256.fullmatch(promise):
            raise LinkError("Pedido inválido.")
        _clean_about(about, request.address)
        knock = self.door.begin(device_id, certificate, about, promise, request.address)
        return {"ticket": knock.ticket, "nonce": knock.nonce}

    def _serve_show(self, request: Request) -> dict:
        data = request.json()
        self.door.reveal(
            str(data.get("ticket")), str(data.get("nonce")), self.identity.fingerprint
        )
        self._tell("knock")
        return {}

    def _serve_wait(self, request: Request) -> dict:
        knock = self.door.collect(str(request.json().get("ticket")))
        if not knock:
            return {"waiting": True}
        token = _new_token()
        self._admit(knock.device_id, knock.certificate, knock.about, token, request.address)
        return {"id": self.device_id, "token": token, "me": self._about_me()}

    def _read_stranger(self, data: dict) -> tuple[str, str, dict]:
        try:
            device_id, certificate, about = str(data["id"]), str(data["fingerprint"]), dict(data["me"])
        except (KeyError, TypeError, ValueError) as exc:
            raise LinkError("Pedido inválido.") from exc
        if (
            not DEVICE_ID.fullmatch(device_id)
            or not SHA256.fullmatch(certificate)
            or device_id == self.device_id
        ):
            raise LinkError("Pedido inválido.")
        return device_id, certificate, about

    def _see_certificate(self, address: str, port: int) -> str:
        try:
            return see_certificate(address, port)
        except UnreachableError as exc:
            raise UnreachableError(
                "Não encontrei o outro aparelho. Confira se os dois estão na mesma rede e se o "
                "firewall permite o Taskfy."
            ) from exc

    def _serve_pair(self, request: Request) -> dict:
        data = request.json()
        device_id, client_cert, about = self._read_stranger(data)
        nonce, given = str(data.get("nonce")), str(data.get("proof"))
        answer = self.desk.accept(given, self.identity.fingerprint, client_cert, device_id, nonce)
        token = _new_token()
        self._admit(device_id, client_cert, about, token, request.address)
        return {"id": self.device_id, "proof": answer, "token": token, "me": self._about_me()}

    def _admit(
        self, device_id: str, fingerprint: str, about: dict, token: str, address: str
    ) -> None:
        if not DEVICE_ID.fullmatch(device_id) or not SHA256.fullmatch(fingerprint):
            raise LinkError("O outro aparelho enviou dados inválidos.")
        about = _clean_about(about, address)
        with self._members:
            before = self.store.peer(device_id)
            if before and before.fingerprint != fingerprint:
                raise LinkError(
                    f"{before.name} já está na lista de aparelhos com outra identidade. Remova-o da lista e conecte de novo.", 409
                )
            self.store.allow_again(device_id)
            self._add_token(device_id, token, replace=True)
            self.store.save_peer(
                device_id,
                fingerprint=fingerprint,
                paired_at=_now(),
                epoch="",
                received_seq=0,
                sent_seq=0,
                **about,
            )
            self.store.set_brought(device_id, "")
            self._drop_taken_out(device_id)
        if before:
            # What it was allowed to do before is not for whoever entered now.
            self._tell(f"{AGAIN}{device_id}")
        if self._server:
            self._server.expect(self.store.peer(device_id).addresses)
        self.saw(device_id)

    def remove_device(self, device_id: str) -> None:
        """The device stops being accepted here now, and on the others as soon as they sync."""
        with self._members:
            peer = self.store.peer(device_id)
            # The clock of whoever paired it may be ahead of this one.
            self._remove(device_id, max(_now(), peer.paired_at if peer else ""))
        self._wake.set()

    def brought_by(self, device_id: str) -> list[Peer]:
        """The devices that are here only because this one introduced them."""
        brought = self.store.brought()
        return [peer for peer in self.store.peers() if brought.get(peer.device_id) == device_id]

    def has_unknown_origin(self) -> bool:
        """Whether some device entered before Taskfy kept who brought it."""
        brought = self.store.brought()
        return any(peer.device_id not in brought for peer in self.store.peers())

    def taken_out(self) -> list[dict]:
        """The devices that another one of the group removed, the last first: `id`, `name`, `by` and `at`.

        They are already refused. The person decides here whether they come back, because a device that is not in good
        hands could remove all the others.
        """
        oldest = (datetime.now(UTC) - KEEP_TAKEN_OUT).isoformat(timespec="microseconds")
        found = [
            {"id": key, "name": item["peer"]["name"], "by": item["by"], "at": item["at"]}
            for key, item in self._secret(TAKEN_OUT).items()
            if item["at"] > oldest
        ]
        return sorted(found, key=lambda item: item["at"], reverse=True)

    def bring_back(self, device_id: str) -> None:
        """Accept again a device that another one removed. The group learns it as if it had just entered."""
        with self._members:
            item = self._secret(TAKEN_OUT).get(device_id)
            if not item or self.store.peer(device_id):
                raise LinkError("Este aparelho não está mais na lista. Conecte de novo.", 404)
            # Later than the removal, so that the ones that still repeat it do not win.
            after = datetime.fromisoformat(self.store.removed().get(device_id) or item["at"]) + timedelta(seconds=1)
            self.store.allow_again(device_id)
            with self._secrets_lock:
                tokens, met = self._secret(TOKENS), self._secret(MET)
                tokens[device_id], met[device_id] = item["tokens"], item["met"]
                self.settings.set_secret(TOKENS, json.dumps(tokens))
                self.settings.set_secret(MET, json.dumps(met))
            self.store.save_peer(
                device_id, **item["peer"], paired_at=max(_now(), after.isoformat(timespec="microseconds")),
                epoch="", received_seq=0, sent_seq=0,
            )  # fmt: skip
            self.store.set_brought(device_id, item["brought"])
            self._drop_taken_out(device_id)
        self._tell("devices")
        self._wake.set()

    def keep_out(self, device_id: str) -> None:
        """The person agrees with the removal."""
        self._drop_taken_out(device_id)
        self._tell("devices")

    def _drop_taken_out(self, device_id: str) -> None:
        with self._secrets_lock:
            kept = self._secret(TAKEN_OUT)
            if kept.pop(device_id, None):
                self.settings.set_secret(TAKEN_OUT, json.dumps(kept))

    def _keep_taken_out(self, peer: Peer, teller: str) -> None:
        by = self.store.peer(teller)
        with self._secrets_lock:
            kept = self._secret(TAKEN_OUT)
            kept[peer.device_id] = {
                "peer": {
                    "name": peer.name, "kind": peer.kind, "fingerprint": peer.fingerprint,
                    "addresses": peer.addresses, "port": peer.port,
                },
                "tokens": self._secret(TOKENS).get(peer.device_id, []),
                # The one who removed it knows the password that it gave.
                "met": {key: value for key, value in self._secret(MET).get(peer.device_id, {}).items() if key != teller},
                "brought": self.store.brought().get(peer.device_id),
                "by": by.name if by else "outro aparelho",
                "at": _now(),
            }  # fmt: skip
            last = sorted(kept, key=lambda key: kept[key]["at"])[-MOST_TAKEN_OUT:]
            self.settings.set_secret(TAKEN_OUT, json.dumps({key: kept[key] for key in last}))

    def _remove(self, device_id: str, removed_at: str) -> None:
        with self._members:
            self._drop_tokens(device_id)
            self.store.set_brought(device_id, None)
            self.store.remove_peer(device_id, removed_at)
        if self._server:
            self._server.cut(device_id)
        self._seen.pop(device_id, None)
        self._library_versions.pop(device_id, None)
        self._tell("devices")

    def saw(self, device_id: str) -> None:
        before = self.online(device_id)
        self._seen[device_id] = time.monotonic()
        self.store.save_peer(device_id, last_seen=_now())
        if not before:
            self._tell("devices")

    # Requests to other devices

    def request(
        self,
        device_id: str,
        method: str,
        path: str,
        data: dict | None = None,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 60,
    ) -> Response:
        """Open a request to a paired computer. The caller closes the reply."""
        peer = self.store.peer(device_id)
        if not peer:
            raise LinkError("Este aparelho não está conectado à sua conta.", 404)
        if not peer.port:
            raise UnreachableError(
                f"{peer.name} só se conecta quando o aplicativo dele está aberto."
            )
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode()
        places = [(address, peer.port) for address in peer.addresses]
        for attempt in range(2):
            for address, port in places:
                try:
                    response = self._try_tokens(
                        peer, address, port, method, path, body, headers or {}, timeout
                    )
                except UnreachableError:
                    continue
                if port != peer.port:  # Only now it is known that the answer of the search was true.
                    self.store.save_peer(device_id, port=port)
                if address != peer.addresses[0] if peer.addresses else True:
                    others = [known for known in peer.addresses if known != address]
                    self.store.save_peer(device_id, addresses=[address, *others][:8])
                self.saw(device_id)
                return response
            if attempt:
                break
            # The router may have given the device another address.
            places = [(d["address"], d["port"]) for d in self.nearby() if d["id"] == device_id]
        raise UnreachableError(f"{peer.name} está desligado ou fora de alcance.")

    def _try_tokens(self, peer: Peer, address, port, method, path, body, headers, timeout) -> Response:
        error = LinkError("Este aparelho não está autorizado.", 401)
        for token in self._tokens(peer.device_id):
            credentials = {
                "X-Taskfy-Device": self.device_id,
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
            try:
                return open_request(
                    address,
                    port,
                    peer.fingerprint,
                    method,
                    path,
                    body=body,
                    headers=credentials | headers,
                    timeout=timeout,
                )
            except LinkError as exc:
                if exc.status != 401:
                    raise
                error = exc
        raise error

    def ask(self, device_id: str, method: str, path: str, data: dict | None = None) -> dict:
        """Request with a JSON reply."""
        with self.request(device_id, method, path, data) as response:
            try:
                answer = json.loads(response.read())
            except (ValueError, RecursionError) as exc:
                raise LinkError("O outro aparelho enviou uma resposta inválida.") from exc
        if not isinstance(answer, dict):
            raise LinkError("O outro aparelho enviou uma resposta inválida.")
        return answer

    # Data

    def sync_all(self) -> None:
        if not self._syncing.acquire(blocking=False):
            return
        try:
            for peer in self.store.peers():
                if self._stopped.is_set():
                    return
                if not peer.port:
                    continue
                try:
                    self._sync_with(peer.device_id)
                except LinkError as exc:
                    logger.info("Sem sincronizar com %s: %s", peer.name, exc)
                except Exception:
                    # What one device sends must not keep the others waiting.
                    logger.exception("Falha ao sincronizar com %s", peer.name)
        finally:
            self._syncing.release()

    def _sync_with(self, device_id: str) -> None:
        if self.sync.apply([]):  # After an update, what an older version could not show appears here.
            self._tell("data")
        until = time.monotonic() + SYNC_AT_MOST
        while True:
            if time.monotonic() > until:
                self._wake.set()  # The rest goes in the next round, after the other devices.
                return
            peer = self.store.peer(device_id)
            if not peer or self._stopped.is_set():
                return
            records, position, more = self.sync.changes_since(peer.sent_seq)
            answer = self.ask(
                device_id,
                "POST",
                "/sync",
                {
                    "me": self._about_me(),
                    "epoch": peer.epoch,
                    "since": peer.received_seq,
                    "records": records,
                    "removed": self.store.removed(),
                    "library": self._library_version(),
                },
            )
            epoch = str(answer["epoch"])
            if epoch != peer.epoch:
                # First contact, or the other side started over: exchange everything.
                self.store.save_peer(device_id, epoch=epoch, received_seq=0, sent_seq=0)
                if peer.sent_seq or peer.received_seq:
                    continue
            with self._members:
                now = self.store.peer(device_id)
                if not now or now.paired_at != peer.paired_at:
                    return  # It was removed while the answer was on its way.
                changed = self.sync.apply(_records(answer))
            if changed:
                self._tell("data")
            self.store.save_peer(device_id, sent_seq=position, received_seq=int(answer["position"]))
            self._take_news(device_id, answer)
            if not more and not answer["more"]:
                break
        self._make_private(device_id)
        if self._library_versions.get(device_id) != answer["library"]:
            self.library.replace_list(
                device_id, self.ask(device_id, "GET", "/library").get("files")
            )
            self._library_versions[device_id] = answer["library"]
            self._tell("library")
        for work in self.after_sync:
            work(device_id)

    def _serve_sync(self, request: Request) -> dict:
        data = request.json()
        device_id = request.device_id
        self.saw(device_id)
        about = _clean_about(data.get("me") or {}, request.address)
        peer = self.store.peer(device_id)
        if not peer:
            raise LinkError("Este aparelho não está autorizado.", 401)
        if not about["port"]:
            about.pop("addresses")
        about.pop("kind")  # What it is was told when it entered.
        self.store.save_peer(device_id, **about)
        self._learn_removed(data.get("removed"), device_id)
        with self._members:
            if not self.store.peer(device_id):
                raise LinkError("Este aparelho não está autorizado.", 401)
            changed = self.sync.apply(_records(data))
        if changed:
            self._tell("data")
        library_known = self._library_versions.get(device_id, "") == data.get("library")
        if about["port"] and not library_known:
            self._wake.set()
        epoch = self.sync.epoch()
        since = data.get("since") if data.get("epoch") == epoch else 0
        records, position, more = self.sync.changes_since(since if isinstance(since, int) else 0)
        return {
            "me": self._about_me(),
            "epoch": epoch,
            "records": records,
            "position": position,
            "more": more,
            "removed": self.store.removed(),
            "introductions": self._introductions(device_id),
            "library": self._library_version(),
            # Phones do not answer requests, so they are told when to send their list of files.
            "library_known": library_known,
        }

    def _take_news(self, device_id: str, answer: dict) -> None:
        about = _clean_about(answer.get("me") or {}, "")
        peer = self.store.peer(device_id)
        if not peer:
            return
        about.pop("kind")
        about["addresses"] = list(dict.fromkeys([*peer.addresses[:1], *about["addresses"]]))[:8]
        self.store.save_peer(device_id, **about)
        self._learn_removed(answer.get("removed"), device_id)
        self._meet(answer.get("introductions"), device_id)

    def _learn_removed(self, removed: object, teller: str) -> None:
        by = self.store.peer(teller)
        # A phone never removes anyone from the group, and it is the device that is lost more often.
        if not isinstance(removed, dict) or not by or by.kind == "phone":
            return
        known = self.store.removed()
        for device_id, moment in removed.items():
            if not DEVICE_ID.fullmatch(device_id) or device_id in (self.device_id, teller):
                continue
            if not (moment := _past(moment)):
                continue
            peer = self.store.peer(device_id)
            if (peer and peer.paired_at <= moment) or (
                not peer and known.get(device_id, "") < moment
            ):
                with self._members:
                    if peer:
                        self._keep_taken_out(peer, teller)
                    self._remove(device_id, moment)

    def _introductions(self, device_id: str) -> list[dict]:
        """The other devices of the group, with a password that only the two of them get."""
        with self._secrets_lock:
            pairs = self._secret(INTRODUCTIONS)
            size = len(pairs)
            found = []
            for peer in self.store.peers():
                if peer.device_id == device_id:
                    continue
                pair = "|".join(sorted((peer.device_id, device_id)))
                found.append(
                    {
                        "id": peer.device_id,
                        "fingerprint": peer.fingerprint,
                        "paired_at": peer.paired_at,
                        # The two of them exchange it for one of their own when they talk.
                        "token": pairs.setdefault(pair, secrets.token_urlsafe(32)),
                        "me": {
                            "name": peer.name,
                            "kind": peer.kind,
                            "port": peer.port,
                            "addresses": peer.addresses,
                        },
                    }
                )
            if len(pairs) != size:
                self.settings.set_secret(INTRODUCTIONS, json.dumps(pairs))
        return found

    def _meet(self, introductions: object, teller: str) -> None:
        if not isinstance(introductions, list):
            return
        for item in introductions[:50]:
            with self._members:
                if not self.store.peer(teller):
                    return  # It was removed in the meantime.
                self._meet_one(item, teller)

    def _meet_one(self, item: object, teller: str) -> None:
        try:
            device_id, fingerprint, token = str(item["id"]), str(item["fingerprint"]), str(item["token"])
            paired_at, about = _past(item["paired_at"]), _clean_about(item["me"], "")
        except (KeyError, TypeError, ValueError, LinkError):
            return
        if not DEVICE_ID.fullmatch(device_id) or not SHA256.fullmatch(fingerprint):
            return
        if (
            device_id in (self.device_id, teller)
            or not paired_at
            or self.store.removed().get(device_id, "") >= paired_at
            or not 40 <= len(token) <= 200
            or token.startswith(PRIVATE)
        ):
            return
        peer = self.store.peer(device_id)
        if peer and peer.fingerprint != fingerprint:
            return
        with self._secrets_lock:
            if any(known.startswith(PRIVATE) for known in self._secret(TOKENS).get(device_id, [])):
                return  # The two already talk with a password that the teller does not know.
            met = self._secret(MET)
            # One for each teller, so that none of them can push out the password of another.
            if met.get(device_id, {}).get(teller) != token:
                met.setdefault(device_id, {})[teller] = token
                self.settings.set_secret(MET, json.dumps(met))
        if not peer:
            self.store.allow_again(device_id)
            # The clock of the teller may be ahead, and a removal made here has to be later than this.
            self.store.save_peer(
                device_id, fingerprint=fingerprint, paired_at=min(paired_at, _now()), **about
            )
            self.store.set_brought(device_id, teller)
            self._drop_taken_out(device_id)
            self._tell("devices")

    # Files

    def shared_folders(self) -> list[SharedFolder]:
        folders = [*self._library_folders(), SharedFolder(self.downloads_dir, "Baixados")]
        folders += [SharedFolder(path, path.name or str(path)) for path in self.chosen_folders()]
        return folders

    def chosen_folders(self) -> list[Path]:
        try:
            found = [str(path) for path in json.loads(self.settings.get("link.folders") or "[]")]
        except (ValueError, TypeError):
            return []
        # Also here, because the list may come from an old copy of the data.
        return [Path(path) for path in found if not self._has_data(Path(path))]

    def _has_data(self, folder: Path) -> bool:
        """The Taskfy folder holds the keys of this device."""
        data_dir = self.store.path.parent.resolve()
        return data_dir.is_relative_to(folder) or folder.is_relative_to(data_dir)

    def share_folder(self, folder: Path) -> None:
        folder = folder.expanduser().resolve()
        if not folder.is_dir():
            raise ValidationError("Pasta não encontrada.")
        if self._has_data(folder):
            raise ValidationError(
                "Esta pasta contém os dados do Taskfy. Escolha uma pasta mais específica."
            )
        chosen = self.chosen_folders()
        if folder not in chosen:
            self._save_folders([*chosen, folder])

    def unshare_folder(self, folder: Path) -> None:
        self._save_folders([path for path in self.chosen_folders() if path != folder])

    def _save_folders(self, folders: list[Path]) -> None:
        self.settings.set("link.folders", json.dumps([str(path) for path in folders]))
        self.refresh_soon(files=True)

    def scan_library(self) -> None:
        self._last_scan = time.monotonic()
        if self.library.scan(self._stopped.is_set if self.running() else lambda: False):
            self._tell("library")

    def _library_version(self) -> str:
        with self.store.scope() as db:
            row = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(modified), 0), COALESCE(MAX(rowid), 0) "
                "FROM files WHERE device_id = ?",
                (self.device_id,),
            ).fetchone()
        return "-".join(str(value) for value in row)

    def _serve_library(self, request: Request) -> dict:
        data = request.json()
        self.library.replace_list(request.device_id, data.get("files"))
        self._library_versions[request.device_id] = str(data.get("version") or "")
        self._tell("library")
        return {}

    def _serve_file(self, request: Request) -> FileReply:
        path, name = self.library.path_of(request.params["file_id"])
        return FileReply(path, content_type(name))

    def _serve_upload(self, request: Request) -> dict:
        """Keep a file sent in pieces. The answer says where the next piece starts."""
        sha256 = request.params["sha256"]
        try:
            position, size = int(request.query["position"]), int(request.query["size"])
        except (KeyError, ValueError) as exc:
            raise LinkError("Pedido inválido.") from exc
        if not SHA256.fullmatch(sha256) or position < 0 or size < 0:
            raise LinkError("Pedido inválido.")
        with self._receiving:
            if self.received(sha256):
                return {"position": size}
            self.downloads_dir.mkdir(parents=True, exist_ok=True)
            partial = self.downloads_dir / f"{sha256}.envio.part"
            done = partial.stat().st_size if partial.exists() else 0
            if done > size:
                partial.unlink()
                done = 0
            # The first request only asks what is already here, so an interrupted file continues.
            if position != done or (size and not request.body):
                return {"position": done}
            if done + len(request.body) > size:
                raise LinkError("Pedido inválido.")
            if size - done > shutil.disk_usage(self.downloads_dir).free - 500_000_000:
                raise LinkError("Não há espaço livre neste computador.", 507)
            with partial.open("ab") as file:
                file.write(request.body)
            done += len(request.body)
            if done == size:
                if hash_file(partial) != sha256:
                    partial.unlink()
                    raise LinkError("O arquivo chegou diferente. Envie de novo.")
                name = safe_name(request.query.get("name", ""))
                target = free_path(self.downloads_dir / name)
                partial.rename(target)
                _mark_as_received(target)
                self._arrived[sha256] = target
                self.refresh_soon(files=True)
        return {"position": done}

    def received(self, sha256: str) -> Path | None:
        """Where a file of this device is, also one that has just arrived."""
        path = self._arrived.get(sha256)
        if path and path.is_file():
            return path
        with self.store.scope() as db:
            rows = db.execute("SELECT path FROM files WHERE device_id = ? AND sha256 = ?", (self.device_id, sha256)).fetchall()
        return next((Path(row["path"]) for row in rows if Path(row["path"]).is_file()), None)

    def send_file(
        self,
        device_id: str,
        path: Path,
        progress: Callable[[int, int], None] = lambda _done, _size: None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> str:
        """Copy a file of this computer to another one, from where a previous try stopped. The answer is its hash."""
        size = path.stat().st_size
        if not (sha256 := hash_file(path, cancelled)):
            raise LinkError("Envio cancelado.")
        place = f"/files/{sha256}?size={size}&name={quote(path.name, safe='')}"
        done, piece = -1, b""
        with path.open("rb") as file:
            while done < size:
                if cancelled():
                    raise LinkError("Envio cancelado.")
                # The first question only says what is already there.
                with self.request(device_id, "POST", f"{place}&position={max(done, 0)}", body=piece) as response:
                    now = int(json.loads(response.read())["position"])
                if not 0 <= now <= size or (piece and now <= done):
                    raise LinkError("O arquivo mudou durante o envio. Tente de novo.")
                done = now
                progress(done, size)
                file.seek(done)
                piece = file.read(SENT_PIECE)
                if done < size and not piece:
                    raise LinkError("O arquivo mudou durante o envio. Tente de novo.")
        return sha256

    def find_item(self, sha256: str) -> LibraryItem:
        for item in self.library.items():
            if item.sha256 == sha256:
                return item
        raise LinkError("Nenhum aparelho tem mais este arquivo.", 404)

    def open_remote(self, sha256: str, headers: dict[str, str]) -> Response:
        """Read a file straight from a device that has it."""
        item = self.find_item(sha256)
        copies = sorted(item.copies, key=lambda copy: not self.online(copy.device_id))
        for copy in copies:
            if copy.device_id != self.device_id:
                with suppress(LinkError):
                    return self.request(
                        copy.device_id, "GET", f"/files/{copy.file_id}", headers=headers
                    )
        raise UnreachableError("O aparelho que tem este arquivo está desligado ou fora de alcance.")

    def fetch_file(
        self,
        device_id: str,
        place: str,
        name: str,
        size: int,
        progress: Callable[[int, int], None] = lambda _done, _size: None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> Path:
        """Copy what another device gives at the address `place`, without the library knowing it."""
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        partial = self.downloads_dir / f"{secrets.token_hex(8)}.part"
        try:
            with self.request(device_id, "GET", place) as response:
                done = _receive(response, partial, "wb", size, progress, cancelled)
            if done != size:
                raise UnreachableError("A conexão caiu no meio do arquivo. Tente de novo.")
            target = free_path(self.downloads_dir / safe_name(name))
            partial.rename(target)
        finally:
            partial.unlink(missing_ok=True)
        _mark_as_received(target)
        self.refresh_soon(files=True)
        return target

    def stream_url(self, sha256: str) -> str:
        """Address on this computer that plays or shows a file that is on another device."""
        return self.relay.url(sha256, self.find_item(sha256).name)

    def download(
        self,
        sha256: str,
        progress: Callable[[int, int], None] = lambda _done, _size: None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> Path:
        """Copy a file to this device. A download that stopped continues where it was."""
        item = self.find_item(sha256)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        partial = self.downloads_dir / f"{sha256}.part"
        done = partial.stat().st_size if partial.exists() else 0
        if done >= item.size:
            partial.unlink(missing_ok=True)
            done = 0
        with self.open_remote(sha256, {"Range": f"bytes={done}-"} if done else {}) as response:
            mode = "ab" if response.status == 206 else "wb"
            done = _receive(response, partial, mode, item.size, progress, cancelled)
        if done < item.size:
            raise UnreachableError("A conexão caiu. O download continua de onde parou.")
        if hash_file(partial) != sha256:
            partial.unlink(missing_ok=True)
            raise LinkError("O arquivo mudou no outro aparelho. Atualize a lista e tente de novo.")
        target = free_path(self.downloads_dir / safe_name(item.name))
        partial.rename(target)
        _mark_as_received(target)
        self.refresh_soon(files=True)
        return target


def _receive(response: Response, target: Path, mode: str, size: int, progress, cancelled) -> int:
    with target.open(mode) as file:
        done = file.tell()
        while done <= size and (chunk := response.read(CHUNK)):
            if cancelled():
                raise LinkError("Download cancelado.")
            file.write(chunk)
            done += len(chunk)
            progress(done, size)
    return done


def _mark_as_received(path: Path) -> None:
    """The same mark of a browser. With it, Windows checks and asks before it runs a program from another device."""
    if sys.platform == "win32" and kind_of(path) == "other":
        # A disk without NTFS has nowhere to keep it.
        with suppress(OSError), open(f"{path}:Zone.Identifier", "w", encoding="ascii") as file:
            file.write("[ZoneTransfer]\nZoneId=3\n")


def free_path(path: Path) -> Path:
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def _new_token() -> str:
    return PRIVATE + secrets.token_urlsafe(32)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _past(moment: object) -> str:
    """A moment told by another device, or nothing when it is not one.

    These are compared as text. One in the future would win over every removal that the person makes later.
    """
    try:
        found = datetime.fromisoformat(str(moment)).astimezone(UTC)
    except (ValueError, OverflowError):
        return ""
    return found.isoformat(timespec="microseconds") if found <= datetime.now(UTC) + CLOCKS_APART else ""


def _records(data: dict) -> list[dict]:
    records = data.get("records")
    if not isinstance(records, list):
        raise LinkError("O outro aparelho enviou dados inválidos.")
    return records


def _clean_about(about: object, seen_address: str) -> dict:
    try:
        name = str(about["name"]).strip()[:60] or "Aparelho"
        kind = about["kind"] if about["kind"] in DEVICE_KINDS else "computer"
        port = int(about.get("port") or 0)
        given = [
            str(a)
            for a in about.get("addresses") or []
            if re.fullmatch(r"[0-9a-zA-Z.:\-]{1,253}", str(a))
        ]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise LinkError("O outro aparelho enviou dados inválidos.") from exc
    if not 0 <= port < 65536:
        port = 0
    addresses = list(dict.fromkeys([seen_address, *given] if seen_address else given))[:8]
    return {"name": name, "kind": kind, "port": port, "addresses": addresses}
