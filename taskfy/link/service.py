from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from taskfy.core.errors import ValidationError
from taskfy.core.services.settings_service import SettingsService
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
    safe_name,
)
from taskfy.link.pairing import CODE_LENGTH, PairingDesk, clean_code, proof
from taskfy.link.relay import Relay
from taskfy.link.store import LinkStore, Peer
from taskfy.link.sync import SyncEngine

logger = logging.getLogger(__name__)

DEFAULT_PORT = 47810
TOKENS = "link.tokens"
INTRODUCTIONS = "link.introductions"
DEVICE_ID = re.compile(r"[0-9a-f]{32}")
DEVICE_KINDS = ("computer", "phone")
SYNC_EVERY = 30
SCAN_EVERY = 300
ONLINE_SECONDS = 90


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
        port: int = DEFAULT_PORT,
        discovery_port: int = discovery.DISCOVERY_PORT,
        host: str = "0.0.0.0",
    ):
        self.settings = settings
        self.downloads_dir = data_dir / "arquivos"
        self._library_folders = library_folders
        self._preferred_port = port
        self._discovery_port = discovery_port
        self._host = host
        self.identity = load_identity(data_dir / "secrets", settings.secrets)
        self.store = LinkStore(data_dir / "link.sqlite3")
        self.library = Library(self.store, self.identity.device_id, self.shared_folders, titles)
        self.sync = SyncEngine(db_path, self.store, self.identity.device_id, self.library.hashes)
        self.desk = PairingDesk()
        self.door = Door()
        self.relay = Relay(self.open_remote)
        self.routes = Routes()
        self.routes.add("POST", "/pair", self._serve_pair, public=True)
        self.routes.add("POST", "/pair/ask", self._serve_ask, public=True)
        self.routes.add("POST", "/pair/show", self._serve_show, public=True)
        self.routes.add("POST", "/pair/wait", self._serve_wait, public=True)
        self.routes.add("POST", "/sync", self._serve_sync)
        self.routes.add("GET", "/library", lambda _request: {"files": self.library.own_list()})
        self.routes.add("POST", "/library", self._serve_library)
        self.routes.add("GET", "/files/<file_id>", self._serve_file)
        self.routes.add("POST", "/files/<sha256>", self._serve_upload)

        self._listeners: list[Callable[[str], None]] = []
        self._server: LinkServer | None = None
        self._beacon: discovery.Beacon | None = None
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._stopped.set()
        self._syncing = threading.Lock()
        self._secrets_lock = threading.RLock()
        self._receiving = threading.Lock()
        self._last_scan = 0.0
        self._seen: dict[str, float] = {}
        self._library_versions: dict[str, str] = {}

    # State

    @property
    def device_id(self) -> str:
        return self.identity.device_id

    @property
    def name(self) -> str:
        return self.settings.get("link.name") or default_name()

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
        self._server = LinkServer(
            self.identity, self.routes, self._authorize, self._preferred_port, self._host
        )
        self._server.start()
        try:
            self._beacon = discovery.Beacon(self._describe, self._discovery_port)
        except OSError:
            logger.warning(
                "Outro programa usa a porta de descoberta. O pareamento pede o endereço."
            )
        self._stopped.clear()
        threading.Thread(target=self._work, name="taskfy-sync", daemon=True).start()

    def stop(self) -> None:
        self._stopped.set()
        self._wake.set()
        self.desk.close()
        self.door.close()
        self.relay.stop()
        if self._beacon:
            self._beacon.stop()
            self._beacon = None
        if self._server:
            self._server.stop()
            self._server = None
        self._seen.clear()

    def _work(self) -> None:
        stopped = self._stopped
        while not stopped.is_set():
            self._wake.clear()
            try:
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
            return self._secret(TOKENS).get(device_id, [])

    def _add_token(self, device_id: str, token: str, *, replace: bool = False) -> None:
        with self._secrets_lock:
            tokens = self._secret(TOKENS)
            known = [] if replace else tokens.get(device_id, [])
            if token not in known:
                tokens[device_id] = [token, *known][:5]
                self.settings.set_secret(TOKENS, json.dumps(tokens))

    def _drop_tokens(self, device_id: str) -> None:
        with self._secrets_lock:
            tokens = self._secret(TOKENS)
            tokens.pop(device_id, None)
            self.settings.set_secret(TOKENS, json.dumps(tokens))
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
        self, address: str, port: int, show: Callable[[str], None], given_up: threading.Event
    ) -> Peer | None:
        """Enter without a code. `show` receives the number that the other screen shows too."""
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
        while not given_up.wait(1):
            answer = send("/pair/wait", ticket)
            if answer.get("token"):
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
        knock = self.door.begin(device_id, certificate, about, promise)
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
        token = secrets.token_urlsafe(32)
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
        token = secrets.token_urlsafe(32)
        self._admit(device_id, client_cert, about, token, request.address)
        return {"id": self.device_id, "proof": answer, "token": token, "me": self._about_me()}

    def _admit(
        self, device_id: str, fingerprint: str, about: dict, token: str, address: str
    ) -> None:
        if not DEVICE_ID.fullmatch(device_id) or not SHA256.fullmatch(fingerprint):
            raise LinkError("O outro aparelho enviou dados inválidos.")
        self.store.allow_again(device_id)
        self._add_token(device_id, token, replace=True)
        self.store.save_peer(
            device_id,
            fingerprint=fingerprint,
            paired_at=_now(),
            epoch="",
            received_seq=0,
            sent_seq=0,
            **_clean_about(about, address),
        )
        self._saw(device_id)

    def remove_device(self, device_id: str) -> None:
        """The device stops being accepted here now, and on the others as soon as they sync."""
        self._remove(device_id, _now())
        self._wake.set()

    def _remove(self, device_id: str, removed_at: str) -> None:
        self._drop_tokens(device_id)
        self.store.remove_peer(device_id, removed_at)
        self._seen.pop(device_id, None)
        self._library_versions.pop(device_id, None)
        self._tell("devices")

    def _saw(self, device_id: str) -> None:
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
        body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
        addresses = list(peer.addresses)
        for attempt in range(2):
            for address in addresses:
                try:
                    response = self._try_tokens(
                        peer, address, method, path, body, headers or {}, timeout
                    )
                except UnreachableError:
                    continue
                if address != peer.addresses[0] if peer.addresses else True:
                    others = [known for known in peer.addresses if known != address]
                    self.store.save_peer(device_id, addresses=[address, *others][:8])
                self._saw(device_id)
                return response
            if attempt:
                break
            # The router may have given the device another address.
            found = [d for d in self.nearby() if d["id"] == device_id]
            if not found:
                break
            addresses = [found[0]["address"]]
            if found[0]["port"] != peer.port:
                self.store.save_peer(device_id, port=found[0]["port"])
                peer = self.store.peer(device_id) or peer
        raise UnreachableError(f"{peer.name} está desligado ou fora de alcance.")

    def _try_tokens(self, peer: Peer, address, method, path, body, headers, timeout) -> Response:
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
                    peer.port,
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
            except ValueError as exc:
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
        finally:
            self._syncing.release()

    def _sync_with(self, device_id: str) -> None:
        self.sync.collect()
        for _round in range(10_000):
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
            if self.sync.apply(_records(answer)):
                self._tell("data")
            self.store.save_peer(device_id, sent_seq=position, received_seq=int(answer["position"]))
            self._take_news(device_id, answer)
            if not more and not answer["more"]:
                break
        if self._library_versions.get(device_id) != answer["library"]:
            self.library.replace_list(
                device_id, self.ask(device_id, "GET", "/library").get("files")
            )
            self._library_versions[device_id] = answer["library"]
            self._tell("library")

    def _serve_sync(self, request: Request) -> dict:
        data = request.json()
        device_id = request.device_id
        self._saw(device_id)
        about = _clean_about(data.get("me") or {}, request.address)
        peer = self.store.peer(device_id)
        if peer and not about["port"]:
            about.pop("addresses")
        self.store.save_peer(device_id, **about)
        self._learn_removed(data.get("removed"), device_id)
        if self.sync.apply(_records(data)):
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
        about["addresses"] = list(dict.fromkeys([*peer.addresses[:1], *about["addresses"]]))[:8]
        self.store.save_peer(device_id, **about)
        self._learn_removed(answer.get("removed"), device_id)
        self._meet(answer.get("introductions"))

    def _learn_removed(self, removed: object, teller: str) -> None:
        if not isinstance(removed, dict):
            return
        known = self.store.removed()
        for device_id, moment in removed.items():
            if not DEVICE_ID.fullmatch(device_id) or device_id in (self.device_id, teller):
                continue
            peer = self.store.peer(device_id)
            if (peer and peer.paired_at <= str(moment)) or (
                not peer and known.get(device_id, "") < str(moment)
            ):
                self._remove(device_id, str(moment))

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

    def _meet(self, introductions: object) -> None:
        if not isinstance(introductions, list):
            return
        removed = self.store.removed()
        for item in introductions[:50]:
            try:
                device_id, fingerprint, token = (
                    str(item["id"]),
                    str(item["fingerprint"]),
                    str(item["token"]),
                )
                paired_at, about = str(item["paired_at"]), _clean_about(item["me"], "")
            except (KeyError, TypeError, ValueError, LinkError):
                continue
            if not DEVICE_ID.fullmatch(device_id) or not SHA256.fullmatch(fingerprint):
                continue
            if (
                device_id == self.device_id
                or removed.get(device_id, "") >= paired_at
                or len(token) < 40
            ):
                continue
            peer = self.store.peer(device_id)
            if peer and peer.fingerprint != fingerprint:
                continue
            self._add_token(device_id, token)
            if not peer:
                self.store.allow_again(device_id)
                self.store.save_peer(
                    device_id, fingerprint=fingerprint, paired_at=paired_at, **about
                )
                self._tell("devices")

    # Files

    def shared_folders(self) -> list[SharedFolder]:
        folders = [*self._library_folders(), SharedFolder(self.downloads_dir, "Baixados")]
        folders += [SharedFolder(path, path.name or str(path)) for path in self.chosen_folders()]
        return folders

    def chosen_folders(self) -> list[Path]:
        return [Path(path) for path in json.loads(self.settings.get("link.folders") or "[]")]

    def share_folder(self, folder: Path) -> None:
        folder = folder.expanduser().resolve()
        if not folder.is_dir():
            raise ValidationError("Pasta não encontrada.")
        # The Taskfy folder holds the keys of this device.
        data_dir = self.store.path.parent.resolve()
        if data_dir.is_relative_to(folder) or folder.is_relative_to(data_dir):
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
            if self._has_file(sha256):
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
                partial.rename(free_path(self.downloads_dir / name))
                self.refresh_soon(files=True)
        return {"position": done}

    def _has_file(self, sha256: str) -> bool:
        with self.store.scope() as db:
            rows = db.execute(
                "SELECT path FROM files WHERE device_id = ? AND sha256 = ?",
                (self.device_id, sha256),
            ).fetchall()
        return any(Path(row["path"]).is_file() for row in rows)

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


def free_path(path: Path) -> Path:
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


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
