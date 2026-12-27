"""Finds other Taskfy devices on the local network. It only tells name, id and port."""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
import threading
import time
from collections.abc import Callable
from contextlib import suppress

from taskfy.link.knock import is_near

logger = logging.getLogger(__name__)

DISCOVERY_PORT = 47811
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
MOST_ANSWERS = 64
QUESTION = b"taskfy-quem-esta-ai-1"


def own_addresses() -> list[str]:
    found = []
    with suppress(OSError):
        for *_ignored, address in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if not address[0].startswith(("127.", "169.254.")) and address[0] not in found:
                found.append(address[0])
    # Other devices keep only the first addresses, and this one works anywhere.
    if (private := tailscale_address(found)) and found[0] != private:
        found.remove(private)
        found.insert(1, private)
    return found


def tailscale_address(addresses: list[str]) -> str:
    """The address that reaches this device from any network, when Tailscale is on."""
    return next((item for item in addresses if ipaddress.ip_address(item) in TAILSCALE), "")


class Beacon:
    """Answers when another device asks who is there."""

    def __init__(self, describe: Callable[[], dict], port: int = DISCOVERY_PORT):
        self._describe = describe
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Two people may have Taskfy open in the same computer. The question goes to the whole network, so both hear it.
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind(("", port))
        self.port = self._socket.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._listen, name="taskfy-beacon", daemon=True).start()

    def _listen(self) -> None:
        while not self._closed:
            try:
                data, sender = self._socket.recvfrom(256)
                # Devices are only looked for on the local network, so nobody else is told the name of this one.
                if data == QUESTION and is_near(sender[0]):
                    self._socket.sendto(json.dumps(self._describe()).encode(), sender)
            except OSError:
                if not self._closed:
                    time.sleep(0.2)

    def stop(self) -> None:
        self._closed = True
        self._socket.close()


def find_devices(
    seconds: float = 1.5, port: int = DISCOVERY_PORT, addresses: list[str] | None = None
) -> list[dict]:
    """Ask on every network this device is on."""
    sockets = []
    for address in addresses if addresses is not None else own_addresses():
        with suppress(OSError):
            asking = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            asking.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            asking.settimeout(0.1)
            asking.bind((address, 0))
            asking.sendto(
                QUESTION, ("127.0.0.1" if address == "127.0.0.1" else "255.255.255.255", port)
            )
            sockets.append(asking)
    # Anybody can answer with the id of another device, so each place that answers is kept.
    found: dict[tuple, dict] = {}
    limit = time.monotonic() + seconds
    while sockets and time.monotonic() < limit:
        for asking in sockets:
            with suppress(OSError, ValueError, KeyError, TypeError):
                data, sender = asking.recvfrom(2048)
                answer = json.loads(data)
                device_id, answered_port = str(answer["id"]), int(answer["port"])
                if re.fullmatch(r"[0-9a-f]{32}", device_id) and 0 < answered_port < 65536:
                    if len(found) >= MOST_ANSWERS:
                        break
                    found[device_id, sender[0], answered_port] = {
                        "id": device_id,
                        "name": str(answer["name"])[:60],
                        "address": sender[0],
                        "port": answered_port,
                    }
    for asking in sockets:
        asking.close()
    return list(found.values())
