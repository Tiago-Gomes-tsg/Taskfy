"""The extensions of this computer, read from the phone. Installing and removing them is only done here."""

from __future__ import annotations

import base64
from dataclasses import asdict

from taskfy.core.errors import ValidationError
from taskfy.core.services.extension_service import ExtensionService, is_ours
from taskfy.link.service import LinkService

PICTURES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}


def connect(service: ExtensionService, link: LinkService) -> None:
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

    link.routes.add("POST", "/extensoes/abrir", show)
    link.routes.add("POST", "/extensoes/imagem", picture)
    link.routes.add("POST", "/extensoes/capitulo", chapter)
    link.routes.add("POST", "/extensoes/seguinte", following)
