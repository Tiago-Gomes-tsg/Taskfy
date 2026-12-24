"""Who may be tested. Every scan passes here before a single packet leaves."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from taskfy.core.errors import ValidationError

THIS_PC, LOCAL, INTERNET = "this_pc", "local", "internet"
PLACES = {THIS_PC: "Este computador", LOCAL: "Rede local", INTERNET: "Internet"}
BASES = {
    "own": "É meu",
    "authorized": "Tenho autorização do dono",
    "lab": "É um laboratório de treino",
}
LARGEST_NETWORK = 256


@dataclass(frozen=True)
class Target:
    host: str
    address: str
    place: str
    url: str = ""


@dataclass(frozen=True)
class Authorization:
    """What the person declared right before the scan."""

    basis: str
    address: str
    note: str = ""
    confirmed: bool = False


def _resolve(host: str) -> str:
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise ValidationError(f"Não encontrei o endereço de {host}.") from exc
    # IPv4 first: it is what the lessons use.
    found.sort(key=lambda item: item[0] != socket.AF_INET)
    return str(found[0][4][0])


def _place(address: str) -> str:
    ip = ipaddress.ip_address(address.partition("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback:
        return THIS_PC
    if ip.is_multicast or ip.is_unspecified or ip.is_link_local or str(ip) == "255.255.255.255":
        raise ValidationError("Esse endereço é reservado e não pode ser alvo.")
    if ip.is_private:
        return LOCAL
    if not ip.is_global:
        raise ValidationError("Esse endereço é reservado e não pode ser alvo.")
    return INTERNET


def parse(text: str, resolve: Callable[[str], str] = _resolve) -> Target:
    """One device, by name, address or link. Lists and ranges are refused."""
    text = text.strip()
    if not text:
        raise ValidationError("Informe o alvo.")
    if any(mark in text for mark in ", ;*\n\t"):
        raise ValidationError("Informe um alvo de cada vez.")
    is_link = "://" in text
    if not is_link and "/" in text:
        raise ValidationError("Informe um aparelho só. Para ver a rede toda, use Descobrir aparelhos.")
    try:
        # A bare IPv6 address needs brackets to become a link.
        bare = f"[{text}]" if not is_link and text.count(":") > 1 and not text.startswith("[") else text
        parts = urlsplit(bare if is_link else f"//{bare}")
        host, port = parts.hostname, parts.port
    except ValueError as exc:
        raise ValidationError("Esse endereço não é válido.") from exc
    if not host or (is_link and parts.scheme not in {"http", "https"}):
        raise ValidationError("Esse endereço não é válido.")
    address = resolve(host)
    url = text if is_link else ""
    if not is_link and port:
        url = f"http://{parts.netloc}"
    return Target(host, address, _place(address), url)


def parse_network(text: str) -> ipaddress.IPv4Network:
    try:
        network = ipaddress.ip_network(text.strip(), strict=False)
    except ValueError as exc:
        raise ValidationError("Informe a rede assim: 192.168.0.0/24.") from exc
    if network.version != 4 or not network.is_private or network.is_loopback or network.is_link_local:
        raise ValidationError("Só dá para procurar aparelhos numa rede particular, como a da sua casa.")
    if network.num_addresses > LARGEST_NETWORK:
        raise ValidationError("Essa rede é grande demais. Use no máximo 256 endereços (/24).")
    return network


def require(authorization: Authorization | None, address: str, place: str) -> None:
    """Refuse a scan nobody took responsibility for. Only this computer needs no declaration."""
    if place == THIS_PC:
        return
    if (
        authorization is None
        or not authorization.confirmed
        or authorization.basis not in BASES
        or authorization.address != address
    ):
        raise ValidationError("Confirme que o alvo é seu ou que você tem autorização.")
    if place == INTERNET and len(authorization.note.strip()) < 3:
        raise ValidationError("Para um alvo na internet, escreva quem autorizou ou de qual laboratório ele é.")
