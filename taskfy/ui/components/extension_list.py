"""The repositories of extensions that the person added, and what each one offers."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget
from shiboken6 import isValid

from taskfy.core.services.extension_service import Extension, Store
from taskfy.core.text import fold
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    last_line,
    row,
    toast,
)
from taskfy.ui.utils.worker import run_in_background

SHOWN = 60
EVERY, INSTALLED = "", "installed"
RISK = (
    "Uma extensão é um programa feito por outra pessoa e tem o mesmo acesso que os outros programas deste computador. "
    "O Taskfy não confere o que ela faz nem se as obras têm licença. Use só repositórios em que você confia."
)


class ExtensionList(QWidget):
    add_requested = Signal()

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.stores: list[Store] = []
        self.found: list[Extension] = []
        self.shown = SHOWN
        self._working: set[str] = set()
        self.languages = QComboBox()
        self.languages.setAccessibleName("Idioma das extensões")
        self.languages.currentIndexChanged.connect(lambda _index: self._draw_again())
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar extensão")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self._draw_again())
        self.tools = QWidget()
        tools = row(self.search, self.languages)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setStretch(0, 1)
        self.tools.setLayout(tools)
        self.store_rows, self.rows = QVBoxLayout(), QVBoxLayout()
        self.notice = label("Carregando...")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(label(RISK, "Muted"))
        layout.addLayout(self.store_rows)
        layout.addWidget(self.tools)
        layout.addWidget(self.notice)
        layout.addLayout(self.rows)
        self.tools.hide()
        self.reload()

    def reload(self) -> None:
        def ready(result: tuple[list[Store], list[Extension]]) -> None:
            self.stores, self.found = result
            self._draw_stores()
            self._list_languages()
            self._draw()

        def failed(error: str) -> None:
            self.notice.setText(last_line(error, "Não foi possível ler as extensões."))
            self.notice.show()

        run_in_background(self, lambda: (self.service.stores(), self.service.extensions()), ready, failed)

    def _draw_stores(self) -> None:
        clear_layout(self.store_rows)
        for store in self.stores:
            frame, layout = _frame()
            layout.addLayout(_texts(store.name, store.url), 1)
            layout.addWidget(button("", lambda s=store: self._remove_store(s), "delete", tooltip="Remover este link"))
            self.store_rows.addWidget(frame)
        self.store_rows.addLayout(row(button("Adicionar outro link", self.add_requested.emit, "plus"), 1))

    def _remove_store(self, store: Store) -> None:
        def remove() -> None:
            run_in_background(
                self, lambda: self.service.remove_store(store.url), lambda _none: self.reload(),
                lambda error: toast(self, last_line(error, "Não foi possível remover.")),
            )  # fmt: skip

        confirm(self, "Remover este link?", f"{store.name}\n\nAs extensões já instaladas continuam.", "Remover", remove)

    def _list_languages(self) -> None:
        chosen = self.languages.currentData() if self.languages.count() else None
        codes = sorted({item.language for item in self.found})
        self.languages.blockSignals(True)
        self.languages.clear()
        self.languages.addItem("Todos os idiomas", EVERY)
        self.languages.addItem("Instaladas", INSTALLED)
        for code in codes:
            self.languages.addItem({"all": "Vários idiomas"}.get(code, code), code)
        wanted = chosen if chosen is not None else next((code for code in ("pt-BR", "pt") if code in codes), EVERY)
        self.languages.setCurrentIndex(max(0, self.languages.findData(wanted)))
        self.languages.blockSignals(False)

    def _draw_again(self) -> None:
        self.shown = SHOWN
        self._draw()

    def matching(self) -> list[Extension]:
        language, words = self.languages.currentData(), fold(self.search.text()).split()
        return [
            item for item in self.found
            if (language == EVERY or item.installed or item.language == language)
            and (language != INSTALLED or item.installed)
            and all(word in fold(item.name) for word in words)
        ]  # fmt: skip

    def _draw(self) -> None:
        clear_layout(self.rows)
        self.tools.setVisible(bool(self.found))
        items = self.matching()
        self.notice.setVisible(not items)
        self.notice.setText("Nenhuma extensão com este filtro." if self.found else "Os links adicionados não têm nenhuma extensão.")
        for item in items[: self.shown]:
            self.rows.addWidget(self._row(item))
        if len(items) > self.shown:
            self.rows.addLayout(row(1, button("Mostrar mais", self._show_more, "download"), 1))

    def _show_more(self) -> None:
        self.shown += SHOWN
        QTimer.singleShot(0, self._draw)  # The button that was clicked is one of the rows.

    def _row(self, item: Extension) -> QFrame:
        frame, layout = _frame()
        details = [item.language, item.version, *(["conteúdo adulto"] if item.adult else [])]
        layout.addLayout(_texts(item.name, ", ".join(details)), 1)
        if item.package in self._working:
            layout.addWidget(label("Aguarde...", wrap=False))
            return frame
        if item.installed and item.has_update:
            layout.addWidget(button("Atualizar", lambda: self._change(item, "update"), "download"))
        if item.installed:
            layout.addWidget(button("Remover", lambda: self._change(item, "uninstall"), "delete"))
        else:
            layout.addWidget(button("Instalar", lambda: self._change(item, "install"), "download", primary=True))
        return frame

    def _change(self, item: Extension, action: str) -> None:
        self._working.add(item.package)
        QTimer.singleShot(0, self._draw)

        def ended(message: str) -> None:
            self._working.discard(item.package)
            toast(self, message)
            if isValid(self):
                self.reload()

        done = {"install": "Extensão instalada", "update": "Extensão atualizada", "uninstall": "Extensão removida"}[action]
        run_in_background(
            self, lambda: self.service.change(item.package, action), lambda _none: ended(f"{done}: {item.name}"),
            lambda error: ended(last_line(error, "Não deu certo. Tente de novo.")),
        )  # fmt: skip


def _texts(title: str, detail: str) -> QVBoxLayout:
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(ElidedLabel(title, "TaskTitle"))
    texts.addWidget(ElidedLabel(detail, "Muted"))
    return texts


def _frame() -> tuple[QFrame, QHBoxLayout]:
    frame = QFrame()
    frame.setObjectName("TaskCard")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(12, 7, 10, 7)
    layout.setSpacing(12)
    return frame, layout
