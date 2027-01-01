"""The extensions of this computer, used from the phone.

Reading only asks that the phone is one of the devices of the person. Bringing a program of somebody else to this
computer also asks for the permission to control it, which is off until the person turns it on here.
"""

from __future__ import annotations

import base64
import logging
import secrets
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.services.extension_service import is_ours
from taskfy.core.services.reading_service import ReadingService
from taskfy.integrations.catalogs.extension_engine import SERVER
from taskfy.link.errors import LinkError
from taskfy.link.service import LinkService

logger = logging.getLogger(__name__)
PICTURES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}
ALLOWED = "control.remote"  # The same permission as in taskfy/ui/control_remote.py.
REFUSAL = (
    "Falta liberar no computador: em Aparelhos, ligue o controle pelos seus aparelhos. Uma extensão é um programa que "
    "roda nele."
)
KEPT_WORKS = 20


class Works:
    """What takes longer than the phone waits for an answer. It asks again until the work ends."""

    def __init__(self):
        self._found: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()

    def start(self, name: tuple, work: Callable[[], dict]) -> str:
        with self._lock:
            # The phone repeats a request when it loses the answer.
            for key, item in self._found.items():
                if item["name"] == name and not item["done"]:
                    return key
            key = secrets.token_hex(8)
            item = self._found[key] = {"name": name, "done": False, "result": None, "error": ""}
            ended = [old for old, other in self._found.items() if other["done"]]
            for old in ended[: max(0, len(self._found) - KEPT_WORKS)]:
                del self._found[old]
        threading.Thread(target=self._run, args=(item, work), name="extensoes", daemon=True).start()
        return key

    @staticmethod
    def _run(item: dict, work: Callable[[], dict]) -> None:
        try:
            item["result"] = work()
        except TaskfyError as exc:
            item["error"] = str(exc)
        except Exception:
            logger.exception("Um pedido do celular sobre as extensões falhou")
            item["error"] = "Não deu certo. Tente de novo."
        item["done"] = True

    def look(self, key: str) -> dict:
        with self._lock:
            item = self._found.get(key)
        if not item:
            raise NotFoundError("O Taskfy do computador foi reaberto. Tente de novo.")
        return {"done": item["done"], "result": item["result"] if item["done"] else None, "error": item["error"]}


def connect(reading: ReadingService, link: LinkService) -> None:
    service, works = reading.extensions, Works()

    def url_of(request) -> str:
        url = str(request.json().get("url") or "")
        if not is_ours(url):
            raise ValidationError("Endereço inválido.")
        return url

    def show(request) -> dict:
        feed = service.feed(url_of(request))
        return {"title": feed.title, "next": feed.next_url, "search": feed.search_url, "entries": [asdict(item) for item in feed.entries]}

    def picture(request) -> dict:
        data, kind = service.picture(url_of(request))
        return {"type": kind if kind in PICTURES else "image/jpeg", "data": base64.b64encode(data).decode("ascii")}

    def chapter(request) -> dict:
        return {"count": service.page_count(url_of(request))}

    def following(request) -> dict:
        entry = service.following(url_of(request))
        return {"entry": asdict(entry) if entry else None}

    def about(_request) -> dict:
        return {
            "home": service.home(), "ready": service.ready(), "size": SERVER.size, "folder": str(service.folder()),
            "allowed": service.settings.get_bool(ALLOWED),
        }  # fmt: skip

    def add(url: str, download: bool) -> dict:
        if not service.ready():
            if not download:
                raise ValidationError("Falta o leitor de extensões neste computador.")
            if not service.install():
                raise ValidationError("O download foi cancelado no computador.")
        repository, name = reading.add_extension_store(url)
        return {"url": repository.url, "title": repository.name, "name": name}

    def everything() -> dict:
        return {"links": [asdict(item) for item in service.stores()], "extensions": [asdict(item) for item in service.extensions()]}

    def start(request) -> dict:
        if not service.settings.get_bool(ALLOWED):
            raise LinkError(REFUSAL, 403)
        asked = request.json()
        action, value = str(asked.get("action") or ""), str(asked.get("value") or "").strip()

        def change() -> dict:
            service.change(value, action)
            return {}

        def take_out() -> dict:
            service.remove_store(value)
            return {}

        found = {
            "add": lambda: add(value, asked.get("download") is True), "list": everything, "remove_link": take_out,
            "install": change, "update": change, "uninstall": change,
        }.get(action)  # fmt: skip
        if not found or (not value and action != "list") or len(value) > 2000:
            raise ValidationError("Pedido inválido.")
        return {"work": works.start((action, value), found)}

    def look(request) -> dict:
        return works.look(str(request.json().get("work") or "")) | {"percent": service.engine.progress}

    for path, answer in (
        ("abrir", show), ("imagem", picture), ("capitulo", chapter), ("seguinte", following),
        ("sobre", about), ("fazer", start), ("andamento", look),
    ):  # fmt: skip
        link.routes.add("POST", f"/extensoes/{path}", answer)
