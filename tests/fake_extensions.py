"""A pretend reader of extensions, with invented works, that answers like the real one."""

from __future__ import annotations

import base64
import re

from taskfy.core.errors import ValidationError

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
LINK = "https://repositorio.example/index.min.json"
SOURCE = "4595661374524923178"
PACKAGE = "exemplo.extensao.teste"


class FakeEngine:
    def __init__(self, *, ready: bool = True):
        self.progress = None
        self.here = ready
        self.open = True
        self.stores: list[dict] = []
        self.installed = False
        self.asked: list[tuple[str, dict]] = []
        self.pictures: list[str] = []
        self.chapters = [
            {"id": 10 + n, "name": f"Capítulo {n}", "scanlator": "Grupo A", "uploadDate": "1767225600000", "sourceOrder": n, "chapterNumber": float(n)}
            for n in (1, 2, 3)
        ]

    def ready(self, _folder) -> bool:
        return self.here

    def install(self, folder) -> bool:
        folder.mkdir(parents=True, exist_ok=True)
        self.here = True
        return True

    def cancel_install(self) -> None:
        pass

    def remove(self, folder, *more) -> None:
        for name in more:
            (folder / name).unlink(missing_ok=True)
        self.here = False

    def running(self) -> bool:
        return self.open

    def picture(self, _folder, path: str) -> tuple[bytes, str]:
        self.pictures.append(path)
        return PNG, "image/png"

    def ask(self, folder, query: str, values: dict | None = None) -> dict:
        values = values or {}
        self.asked.append((query, values))
        name = re.search(r"\{\s*(\w+)", query).group(1)
        return getattr(self, f"_{name}")(values, query)

    def _extensionStores(self, _values, _query):  # noqa: N802
        return {"extensionStores": {"nodes": self.stores}}

    def _addExtensionStore(self, values, _query):  # noqa: N802
        if values["url"] != LINK:
            raise ValidationError("Failed to connect")
        store = {"name": "Repositório de teste", "indexUrl": values["url"]}
        self.stores = [store]
        return {"addExtensionStore": {"extensionStore": store}}

    def _removeExtensionStore(self, _values, _query):  # noqa: N802
        self.stores = []
        return {"removeExtensionStore": None}

    def _fetchExtensions(self, _values, _query):  # noqa: N802
        common = {"versionName": "1.4.1", "hasUpdate": False, "storeIndexUrl": LINK}
        found = [
            {"pkgName": PACKAGE, "name": "Fonte de Teste", "lang": "pt-BR", "isInstalled": self.installed, "contentWarning": "SAFE"},
            {"pkgName": "exemplo.outra", "name": "Another", "lang": "en", "isInstalled": False, "contentWarning": "MIXED"},
        ]
        return {"fetchExtensions": {"extensions": [item | common for item in found] if self.stores else []}}

    def _updateExtension(self, values, query):  # noqa: N802
        assert values["id"] == PACKAGE
        self.installed = "uninstall" not in query
        return {"updateExtension": {}}

    def _sources(self, _values, _query):
        found = [{"id": "0", "displayName": "Local source", "lang": "x", "iconUrl": ""}]
        if self.installed:
            found.append({"id": SOURCE, "displayName": "Fonte de Teste (PT-BR)", "lang": "pt-BR", "iconUrl": f"/api/v1/extension/icon/{PACKAGE}"})
        return {"sources": {"nodes": found}}

    def _fetchSourceManga(self, values, _query):  # noqa: N802
        assert values["source"] == SOURCE
        titles = {1: "Aventura Inventada", 2: "Outra História"} if values["page"] == 1 else {3: "Terceira"}
        if values["type"] == "SEARCH":
            titles = {number: title for number, title in titles.items() if values["query"] in title}
        mangas = [{"id": n, "title": t, "author": "Autora", "thumbnailUrl": f"/api/v1/manga/{n}/thumbnail"} for n, t in titles.items()]
        return {"fetchSourceManga": {"hasNextPage": values["type"] == "POPULAR" and values["page"] == 1, "mangas": mangas}}

    def _fetchChapters(self, _values, _query):  # noqa: N802
        return {"fetchChapters": {"chapters": self.chapters}}

    def _manga(self, _values, _query):
        return {"manga": {"title": "Aventura Inventada", "author": "Autora"}}

    def _fetchChapterPages(self, values, _query):  # noqa: N802
        return {"fetchChapterPages": {"pages": [f"/api/v1/manga/1/chapter/{values['id']}/page/{n}" for n in range(3)]}}

    def _chapter(self, values, _query):
        found = next(item for item in self.chapters if item["id"] == values["id"])
        return {"chapter": found | {"manga": {"title": "Aventura Inventada", "author": "Autora", "chapters": {"nodes": self.chapters}}}}
