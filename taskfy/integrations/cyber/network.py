"""Small network tools written with plain sockets, so that each step can be read and studied.

None of them tries passwords, exploits a flaw or hides itself. They only ask what is there.
"""

from __future__ import annotations

import ctypes
import http.client
import ipaddress
import socket
import ssl
import struct
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from threading import Event, Thread
from urllib.parse import urljoin, urlsplit, urlunsplit

import psutil
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from taskfy.core.errors import ValidationError

Progress = Callable[[int, int], None]
SITE_SECONDS = 40
AGENT = "Taskfy (estudo de seguranca)"


def _nothing(_done: int, _total: int) -> None:
    pass


def local_network() -> str:
    """The network of the interface that reaches the internet, never larger than a /24."""
    address = local_address()
    for items in psutil.net_if_addrs().values():
        for item in items:
            if item.family == socket.AF_INET and item.address == address and item.netmask:
                network = ipaddress.ip_network(f"{address}/{item.netmask}", strict=False)
                if network.num_addresses > 256:
                    network = ipaddress.ip_network(f"{address}/24", strict=False)
                return str(network)
    return ""


def local_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # Choosing a route sends nothing. The address is reserved for documentation.
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return ""


def _arp(address: str) -> str:
    """Ask the local network who has this address. The answer is the hardware address."""
    destination = struct.unpack("<L", socket.inet_aton(address))[0]
    buffer, size = (ctypes.c_ubyte * 6)(), ctypes.c_ulong(6)
    failed = ctypes.windll.iphlpapi.SendARP(destination, 0, ctypes.byref(buffer), ctypes.byref(size))
    if failed or size.value != 6:
        return ""
    return ":".join(f"{part:02X}" for part in buffer)


def _name(address: str) -> str:
    try:
        return socket.gethostbyaddr(address)[0]
    except OSError:
        return ""


def discover(network: ipaddress.IPv4Network, stop: Event, progress: Progress = _nothing) -> list[dict]:
    if sys.platform != "win32":
        raise ValidationError("Procurar aparelhos só funciona no Windows por enquanto.")
    own = local_address()
    addresses = [str(address) for address in network.hosts()]
    found = []
    with ThreadPoolExecutor(64) as pool:
        def ask(address: str) -> tuple[str, str]:
            return address, "" if stop.is_set() else _arp(address)

        for done, (address, hardware) in enumerate(pool.map(ask, addresses), 1):
            if hardware or address == own:
                found.append({"address": address, "hardware": hardware, "own": address == own})
            progress(done, len(addresses))
        _check_stop(stop)
        for item, name in zip(found, pool.map(_name, [item["address"] for item in found]), strict=True):
            item["name"] = name
            # The second bit of the first byte says the address was made up instead of coming from the factory.
            item["random"] = bool(item["hardware"]) and bool(int(item["hardware"][:2], 16) & 2)
    return found


def _check_stop(stop: Event) -> None:
    if stop.is_set():
        raise ValidationError("Você parou a varredura.")


def _knock(address: str, port: int, wait: float) -> tuple[str, str]:
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as connection:
        connection.settimeout(wait)
        try:
            connection.connect((address, port))
        except TimeoutError:
            return "filtered", ""
        except ConnectionRefusedError:
            return "closed", ""
        except OSError:
            return "filtered", ""
        # Some services introduce themselves as soon as someone connects.
        try:
            connection.settimeout(0.8)
            banner = connection.recv(120).decode("ascii", errors="replace")
        except OSError:
            banner = ""
        return "open", "".join(char for char in banner if char.isprintable() and char != "\ufffd").strip()


def scan_ports(
    address: str, ports: list[int], stop: Event, progress: Progress = _nothing, *, gentle: bool = False
) -> dict:
    """Complete one ordinary connection per port. `gentle` keeps it slow, for a target on the internet."""
    # Windows insists for about 2 seconds before it accepts a "no", so less than that calls a closed port filtered.
    workers, wait = (8, 3.0) if gentle else (200, 3.0)

    def knock(port: int) -> tuple[int, str, str]:
        if stop.is_set():
            return port, "", ""
        if gentle:
            time.sleep(0.1)
        return port, *_knock(address, port, wait)

    states, found = {"open": 0, "closed": 0, "filtered": 0}, []
    with ThreadPoolExecutor(workers) as pool:
        for done, (port, state, banner) in enumerate(pool.map(knock, ports), 1):
            if state:
                states[state] += 1
            if state == "open":
                found.append({"port": port, "banner": banner})
            progress(done, len(ports))
    _check_stop(stop)
    return {"states": states, "ports": found}


def _masked(url: str) -> str:
    """An address without its passwords, which are kept in the history and in the backups otherwise."""
    try:
        parts = urlsplit(url)
        host = parts.netloc.rpartition("@")[2]
    except ValueError:
        return ""
    query = "&".join(name + ("=***" if mark else "") for name, mark, _value in (item.partition("=") for item in parts.query.split("&")))
    return urlunsplit((parts.scheme, host, parts.path, query, ""))


@contextmanager
def _cut_after(seconds: float, stop: Event | None):
    """Ends the connections in the list when the time is over or the person stops. A site can send a byte a minute."""
    connections: list[socket.socket] = []
    done, limit = Event(), time.monotonic() + seconds

    def watch() -> None:
        while not done.wait(0.2):
            if time.monotonic() > limit or (stop and stop.is_set()):
                for connection in connections[:]:
                    with suppress(OSError, ValueError):
                        socket.socket.shutdown(connection, socket.SHUT_RDWR)

    Thread(target=watch, name="limite-do-site", daemon=True).start()
    try:
        yield connections
    finally:
        done.set()


def check_site(url: str, address: str, stop: Event | None = None) -> dict:
    with _cut_after(SITE_SECONDS, stop) as connections:
        try:
            return _check_site(url, address, connections)
        except ValidationError:
            if stop:
                _check_stop(stop)
            raise


def _check_site(url: str, address: str, connections: list[socket.socket]) -> dict:
    """Open one page the way a browser does and keep what matters for security."""
    parts = urlsplit(url)
    secure = parts.scheme == "https"
    port = parts.port or (443 if secure else 80)
    facts: dict = {"url": _masked(url), "secure": secure}
    connection = _connect(address, port)
    connections.append(connection)
    try:
        if secure:
            connection, facts["certificate"] = _encrypt(connection, address, port, parts.hostname or "", connections)
            facts["tls"] = connection.version() or ""
        client = http.client.HTTPConnection(parts.hostname or address, port, timeout=10)
        client.sock = connection
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        client.request("GET", path, headers={"User-Agent": AGENT, "Accept": "text/html"})
        response = client.getresponse()
        facts["status"] = response.status
        facts["headers"] = {
            key.lower(): value for key, value in response.getheaders() if key.lower() != "set-cookie"
        }
        facts["cookies"] = [_cookie(value) for value in response.headers.get_all("Set-Cookie") or []]
        if 300 <= response.status < 400 and (target := response.headers.get("Location")):
            facts["redirect"] = _masked(urljoin(url, target))
            facts["headers"]["location"] = facts["redirect"]
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise ValidationError("O site não respondeu como esperado.") from exc
    finally:
        connection.close()
    return facts


def _connect(address: str, port: int) -> socket.socket:
    try:
        return socket.create_connection((address, port), timeout=10)
    except OSError as exc:
        raise ValidationError(f"Nada respondeu na porta {port} de {address}.") from exc


def _encrypt(
    connection: socket.socket, address: str, port: int, host: str, connections: list[socket.socket]
) -> tuple[ssl.SSLSocket, dict]:
    problem = ""

    def greet(context: ssl.SSLContext, plain: socket.socket) -> ssl.SSLSocket:
        found = context.wrap_socket(plain, server_hostname=host, do_handshake_on_connect=False)
        connections.append(found)
        found.do_handshake()
        return found

    try:
        wrapped = greet(ssl.create_default_context(), connection)
    except ssl.SSLCertVerificationError as exc:
        # Routers and labs sign their own certificate. Say so and go on: nothing secret is sent.
        problem = exc.verify_message or "certificado recusado"
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        wrapped = greet(context, _connect(address, port))
    raw = wrapped.getpeercert(binary_form=True)
    return wrapped, {"problem": problem, **(_certificate(raw) if raw else {})}


def _certificate(raw: bytes) -> dict:
    certificate = x509.load_der_x509_certificate(raw)
    key = certificate.public_key()
    kind = "RSA" if isinstance(key, rsa.RSAPublicKey) else "ECDSA" if isinstance(key, ec.EllipticCurvePublicKey) else ""
    names = certificate.issuer.get_attributes_for_oid(x509.NameOID.ORGANIZATION_NAME)
    names = names or certificate.issuer.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    return {
        "issuer": str(names[0].value) if names else "",
        "days": (certificate.not_valid_after_utc - datetime.now(UTC)).days,
        "key": f"{kind} de {key.key_size} bits" if kind else "",
    }


def _cookie(value: str) -> dict:
    name, *options = [part.strip() for part in value.split(";")]
    flags = {option.partition("=")[0].lower() for option in options}
    # The value of a cookie can be a session. Only its name is kept.
    return {
        "name": name.partition("=")[0],
        "secure": "secure" in flags,
        "httponly": "httponly" in flags,
        "samesite": "samesite" in flags,
    }


def times_leaked(digest: str) -> int:
    """How many times a password shows up in known leaks. Only 5 characters of its SHA-1 leave the computer."""
    prefix, rest = digest[:5].upper(), digest[5:].upper()
    client = http.client.HTTPSConnection("api.pwnedpasswords.com", timeout=10)
    try:
        client.request("GET", f"/range/{prefix}", headers={"User-Agent": "Taskfy", "Add-Padding": "true"})
        response = client.getresponse()
        if response.status != 200:
            raise ValidationError("O serviço de senhas vazadas não respondeu. Tente mais tarde.")
        lines = response.read().decode("ascii", errors="replace").splitlines()
    except (OSError, http.client.HTTPException) as exc:
        raise ValidationError("Não consegui falar com o serviço de senhas vazadas.") from exc
    finally:
        client.close()
    counts = dict(line.split(":", 1) for line in lines if ":" in line)
    return int(counts.get(rest, 0))
