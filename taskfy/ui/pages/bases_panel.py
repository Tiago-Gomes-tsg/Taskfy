from __future__ import annotations

import posixpath
from collections.abc import Callable
from datetime import datetime
from typing import NamedTuple

from PySide6.QtCore import QSize, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHeaderView,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.bases import (
    KINDS,
    Base,
    Row,
    Shelf,
    Table,
    bare,
    editable,
    set_property,
    starting,
)
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.vault import BASE, Stamp, Vault
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import button, confirm, label, last_line, open_modal, row, toast
from taskfy.ui.pages.deck_panel import show_menu
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

PATH = Qt.ItemDataRole.UserRole
SETTING = "notes.base"  # The base that was open.
SPECIAL = (("Etiqueta", "tag"), ("Pasta", "folder"), ("Tem link para", "link"))
TESTS = (
    ("é", "=="), ("não é", "!="), ("contém", "has"), ("não contém", "lacks"), ("maior que", ">"), ("menor que", "<"),
    ("a partir de", ">="), ("até", "<="), ("tem valor", "filled"), ("está vazio", "empty"),
)  # fmt: skip
FILE_COLUMNS = ("name", "folder", "tags", "mtime", "ctime", "links", "backlinks", "size")
CARD = QSize(220, 112)


class Found(NamedTuple):
    paths: list[str]
    path: str
    base: Base | None
    stamp: Stamp
    index: int
    table: Table | None
    names: list[str]
    problem: str


class Cards(QListWidget):
    """The notes as cards or as a list. As cards, the heading of a group takes a line of its own."""

    def fit(self) -> None:
        if self.viewMode() != QListView.ViewMode.IconMode:
            return
        size = QSize(self.viewport().width() - 2 * self.spacing() - 4, 34)
        for index in range(self.count()):
            item = self.item(index)
            if item.data(PATH) is None and item.sizeHint() != size:
                item.setSizeHint(size)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit()


class BasesPanel(QWidget):
    """The bases of the folder of notes: tables made of the notes and of their properties."""

    note_chosen = Signal(str)
    notes_changed = Signal()

    def __init__(self, settings, pool: QThreadPool, clean_path: Callable[[str], str], parent=None):
        super().__init__(parent)
        self.settings, self._pool, self._clean_path = settings, pool, clean_path
        self.vault: Vault | None = None
        self.path, self.index = settings.get(SETTING) or "", 0
        self.base: Base | None = None
        self.table_data: Table | None = None
        self.names: list[str] = []
        self._stamp, self._seen, self._asked = Stamp(0, 0), None, 0

        self.choice, self.views = QComboBox(), QComboBox()
        self.choice.setAccessibleName("Base")
        self.views.setAccessibleName("Visão")
        self.choice.setMinimumWidth(170)
        self.choice.activated.connect(lambda _index: self.open_base(self.choice.currentData()))
        self.views.activated.connect(self.show_view)
        self.filter_button = button("Filtros", self.edit_filters, "search")
        self.column_button = button("Colunas", self.edit_columns, "table")
        self.more_button = button("", self._show_more, "more", tooltip="Mais opções da base")
        self.new_button = button("Nova base", self.create, "plus")
        self.count = label("", wrap=False)
        self.tools = [self.views, self.filter_button, self.column_button, self.more_button, self.count]
        top = row(self.choice, self.views, self.filter_button, self.column_button, self.more_button, self.count, 1, self.new_button)

        self.table = QTableWidget()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("Notas da base")
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self.sort_by)
        self.table.itemActivated.connect(self._cell_chosen)
        self.cards = Cards()
        self.cards.setObjectName("BaseCards")
        self.cards.setAccessibleName("Notas da base")
        self.cards.setMovement(QListView.Movement.Static)
        self.cards.setResizeMode(QListView.ResizeMode.Adjust)
        self.cards.itemActivated.connect(lambda item: self.note_chosen.emit(item.data(PATH)) if item.data(PATH) else None)
        self.nothing = EmptyState(
            "Suas notas em tabela",
            "Uma base junta as notas de uma pasta ou de uma etiqueta e mostra as propriedades delas em colunas, para"
            " ordenar, filtrar e agrupar. São os mesmos arquivos .base do Obsidian.",
            projection=False,
        )
        self.wrong = QWidget()
        self.wrong_text = label("")
        self.wrong_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column = QVBoxLayout(self.wrong)
        column.addStretch(1)
        column.addWidget(self.wrong_text)
        column.addLayout(row(1, button("Editar como texto", self.edit_text, "edit"), 1))
        column.addStretch(1)
        self.body = QStackedWidget()
        for widget in (self.nothing, self.wrong, self.table, self.cards):
            self.body.addWidget(widget)
        self.tip = label("")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addLayout(top)
        root.addWidget(self.tip)
        root.addWidget(self.body, 1)
        for widget in (self.choice, *self.tools, self.tip):
            widget.hide()

    # Reading

    def use(self, vault: Vault | None) -> None:
        if (vault.folder if vault else None) != (self.vault.folder if self.vault else None):
            self._seen = None
        self.vault = vault

    def refresh(self, *, force: bool = False) -> None:
        """Make the table again, when the notes or the base changed."""
        if not (vault := self.vault):
            return
        self._asked += 1
        number, wanted, index, seen = self._asked, self.path, self.index, None if force else self._seen

        def work() -> tuple[object, Found] | None:
            files, notes = vault.files((BASE,)), vault.index()
            key = (wanted, index, tuple(files.items()), tuple((path, note.stamp) for path, note in notes.items()))
            return None if key == seen else (key, _find(vault, files, notes, wanted, index))

        def done(result) -> None:
            if result and number == self._asked:
                self._seen, found = result
                self._show(found)

        def failed(error: str) -> None:
            self.wrong_text.setText(last_line(error, "A base não abriu."))
            self.body.setCurrentWidget(self.wrong)

        run_in_background(self, work, done, failed, self._pool)

    def _show(self, found: Found) -> None:
        self.path, self.base, self._stamp, self.index, self.table_data, self.names = found.path, found.base, found.stamp, found.index, found.table, found.names
        self.choice.clear()
        for path in found.paths:
            self.choice.addItem(path[: -len(BASE)], path)
        self.choice.setCurrentIndex(self.choice.findData(found.path))
        self.choice.setVisible(bool(found.paths))
        self.views.clear()
        self.views.addItems(found.base.names() if found.base else [])
        self.views.setCurrentIndex(found.index)
        for widget in self.tools:
            widget.setVisible(found.base is not None)
        self.more_button.setVisible(bool(found.path))
        self.tip.setVisible(found.table is not None)
        if found.problem:
            self.wrong_text.setText(found.problem)
            self.body.setCurrentWidget(self.wrong)
        elif not found.table:
            self.body.setCurrentWidget(self.nothing)
        else:
            self._fill(found.table)

    def _fill(self, table: Table) -> None:
        shown = len(table.rows)
        self.count.setText(f"{shown} de {table.total} notas" if shown < table.total else "1 nota" if shown == 1 else f"{shown} notas")
        tip = "Dois cliques no nome abrem a nota, e em outra coluna mudam o valor. Clique no título da coluna para ordenar." if table.kind == "table" else ""
        if table.problem:
            tip = f"Uma coluna não pôde ser calculada. {table.problem}"
        elif not shown:
            tip = "Nenhuma nota passa nos filtros desta visão."
        self.tip.setText(tip)
        self.tip.setVisible(bool(tip))
        if table.kind == "table":
            self._fill_table(table)
        else:
            self._fill_cards(table)

    def _fill_table(self, table: Table) -> None:
        place = self.table.verticalScrollBar().value()
        self.table.setUpdatesEnabled(False)
        self.table.clear()
        self.table.clearSpans()
        self.table.setColumnCount(len(table.columns))
        ways = dict(self.base.sorting(self.index)[:1])
        self.table.setHorizontalHeaderLabels([f"{title}{ {'ASC': '  ↑', 'DESC': '  ↓'}.get(ways.get(prop), '')}" for prop, title in table.columns])
        self.table.setRowCount(len(table.rows) + sum(bool(name) for name, _rows in table.groups))
        line = 0
        for name, rows in table.groups:
            if name:
                item = QTableWidgetItem(f"{name}  ({len(rows)})")
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                self.table.setItem(line, 0, item)
                if len(table.columns) > 1:
                    self.table.setSpan(line, 0, 1, len(table.columns))
                line += 1
            for found in rows:
                for column, text in enumerate(found.texts):
                    item = QTableWidgetItem(" ".join(text.split()))
                    item.setData(PATH, found)
                    if len(text) > 24:
                        item.setToolTip(plain_tip(text[:1000]))
                    self.table.setItem(line, column, item)
                line += 1
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.resizeColumnsToContents()
        for column in range(len(table.columns)):
            self.table.setColumnWidth(column, max(90, min(340, self.table.columnWidth(column) + 12)))
        header.setStretchLastSection(True)
        self.table.setUpdatesEnabled(True)
        self.table.verticalScrollBar().setValue(place)
        self.body.setCurrentWidget(self.table)

    def _fill_cards(self, table: Table) -> None:
        cards = table.kind == "cards"
        self.cards.clear()
        self.cards.setViewMode(QListView.ViewMode.IconMode if cards else QListView.ViewMode.ListMode)
        self.cards.setMovement(QListView.Movement.Static)
        self.cards.setWordWrap(cards)
        self.cards.setSpacing(5 if cards else 0)
        self.cards.setProperty("cards", cards)
        self.cards.style().unpolish(self.cards)
        self.cards.style().polish(self.cards)
        for name, rows in table.groups:
            if name:
                item = QListWidgetItem(f"{name}  ({len(rows)})")
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.cards.addItem(item)
            for found in rows:
                first, *rest = [" ".join(text.split()) for text in found.texts]
                if cards:
                    titles = [title for _prop, title in table.columns[1:]]
                    text = "\n".join([first, *(f"{title}: {value[:60]}" for title, value in zip(titles, rest, strict=True) if value)][:5])
                else:
                    text = "  ·  ".join(value for value in [first, *rest] if value)
                item = QListWidgetItem(text or posixpath.basename(found.path)[:-3])
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
                item.setData(PATH, found.path)
                item.setToolTip(plain_tip(found.path[:-3]))
                if cards:
                    item.setSizeHint(CARD)
                self.cards.addItem(item)
        self.body.setCurrentWidget(self.cards)
        self.cards.fit()

    # Choosing

    def open_base(self, path: str) -> None:
        self.path, self.index = path, 0
        self.settings.set(SETTING, path)
        self.refresh(force=True)

    def show_view(self, index: int) -> None:
        self.index = index
        self.refresh(force=True)

    def _cell_chosen(self, item: QTableWidgetItem) -> None:
        found: Row | None = item.data(PATH)
        if not found or not self.table_data:
            return
        prop, title = self.table_data.columns[item.column()]
        if prop.startswith("file."):
            self.note_chosen.emit(found.path)
        elif prop.startswith("formula."):
            toast(self, "Esta coluna é uma fórmula, calculada das outras.")
        else:
            self.edit_value(found, prop, title, found.values[item.column()])

    # Changing

    def save(self) -> bool:
        """Write the base. True when it was saved."""
        try:
            self._stamp, clash = self.vault.save(self.path, self.base.text(), self._stamp)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return False
        if clash:
            toast(self, "Outro programa mudou esta base. A versão dele foi para a pasta .trash das notas.")
        self.refresh(force=True)
        return True

    def sort_by(self, column: int) -> None:
        if self.base and self.table_data:
            self.base.sort_by(self.index, self.table_data.columns[column][0])
            self.save()

    def edit_value(self, found: Row, prop: str, title: str, value: object) -> None:
        def save(values: dict) -> None:
            try:
                text, stamp = self.vault.open(found.path)
                self.vault.save(found.path, set_property(text, prop, values["value"]), stamp)
            except OSError as exc:
                raise ValidationError("Não foi possível salvar a nota.") from exc
            self.notes_changed.emit()
            self.refresh(force=True)

        hint = "Separe com vírgulas" if isinstance(value, list) else "Vazio tira o valor. Data: 2027-01-31"
        field = Field("value", title, editable(value), limit=2000, hint=hint)
        if isinstance(value, bool):
            field = Field("value", title, "true" if value else "false", "choice", options=(("Sim", "true"), ("Não", "false")))
        open_form(self, posixpath.basename(found.path)[:-3], [field], save)

    def create(self) -> None:
        def save(values: dict) -> None:
            path = f"{self._clean_path(values['name'])}{BASE}"
            base = starting(values["kind"], values["value"], Shelf(self.vault.index().values()))
            self.open_base(self.vault.write(path, base.text()))

        kinds = (("Todas", ""), ("As de uma pasta", "folder"), ("As que têm uma etiqueta", "tag"))
        fields = [
            Field("name", "Nome", hint="Ex.: Livros"),
            Field("kind", "Quais notas", "", "choice", options=kinds),
            Field("value", "Pasta ou etiqueta", hint="Deixe vazio para todas"),
        ]
        open_form(self, "Nova base", fields, save, "Criar")

    def _show_more(self) -> None:
        entries = [
            ("Nova visão", "plus", self.add_view),
            ("Mudar esta visão", "edit", self.edit_view),
            ("Apagar esta visão", "close", self.delete_view),
        ] if self.base else []  # fmt: skip
        if self.base and len(self.base.views) < 2:
            entries.pop()
        show_menu(
            self,
            self.more_button,
            [*entries, ("Mudar nome da base", "edit", self.rename), ("Editar como texto", "note", self.edit_text), ("Apagar a base", "delete", self.delete)],
        )

    def _view_form(self, title: str, name: str, kind: str, group: str, limit: int, done: Callable[[dict], None]) -> None:
        groups = (("Sem grupos", ""), *((self.base.title(prop), prop) for prop in self._properties()))
        fields = [
            Field("name", "Nome", name, limit=80),
            Field("kind", "Mostrar como", kind, "choice", options=tuple((text, key) for key, text in KINDS.items())),
            Field("group", "Agrupar por", group, "choice", options=groups),
            Field("limit", "Até quantas notas", limit, "number", 1000, "0 mostra todas"),
        ]

        def save(values: dict) -> None:
            if not values["name"].strip():
                raise ValidationError("Escreva o nome da visão.")
            done(values)
            self.save()

        open_form(self, title, fields, save)

    def add_view(self) -> None:
        def done(values: dict) -> None:
            self.index = self.base.add_view(values["name"].strip(), values["kind"], self.index)
            self._set_view(values)

        self._view_form("Nova visão", "", "cards", "", 0, done)

    def edit_view(self) -> None:
        view = self.base.views[self.index]
        limit = view.get("limit")
        self._view_form(
            "Mudar esta visão", self.base.names()[self.index], view.get("type") if view.get("type") in KINDS else "table", self.base.grouping(self.index),
            limit if isinstance(limit, int) and 0 < limit <= 1000 else 0, self._set_view,
        )  # fmt: skip

    def _set_view(self, values: dict) -> None:
        view = self.base.views[self.index]
        view["name"] = values["name"].strip()
        # A view of a kind that only Obsidian draws keeps it, unless another one is chosen.
        if values["kind"] != "table" or view.get("type") in KINDS:
            view["type"] = values["kind"]
        self.base.group_by(self.index, values["group"])
        view.pop("limit", None)
        if values["limit"]:
            view["limit"] = values["limit"]

    def delete_view(self) -> None:
        def run() -> None:
            del self.base.views[self.index]
            self.index = 0
            self.save()

        confirm(self, "Apagar esta visão?", f"“{self.base.names()[self.index]}” sai da base. As notas não mudam.", "Apagar", run)

    def rename(self) -> None:
        def save(values: dict) -> None:
            try:
                path = self.vault.rename(self.path, f"{self._clean_path(values['name'])}{BASE}")
            except OSError as exc:
                raise ValidationError("Não foi possível mudar o nome.") from exc
            self.open_base(path)

        open_form(self, "Mudar nome da base", [Field("name", "Nome", self.path[: -len(BASE)])], save)

    def edit_text(self) -> None:
        try:
            text, stamp = self.vault.open(self.path)
        except TaskfyError as exc:
            toast(self, str(exc))
            return

        def save(values: dict) -> None:
            Base(values["text"])
            try:
                self.vault.save(self.path, values["text"], stamp)
            except OSError as exc:
                raise ValidationError("Não foi possível salvar a base.") from exc
            self.refresh(force=True)

        dialog = open_form(self, "Editar como texto", [Field("text", "Texto", text, "text")], save)
        dialog.setFixedWidth(680)
        dialog.inputs["text"].setFixedHeight(380)

    def delete(self) -> None:
        path = self.path

        def run() -> None:
            try:
                self.vault.remove(path)
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            self.open_base("")

        confirm(self, "Apagar esta base?", f"“{path[: -len(BASE)]}” vai para a pasta .trash das notas. As notas dela não mudam.", "Apagar", run)

    # Columns and filters

    def _properties(self) -> list[str]:
        """What a column may show: of the notes, of the files and the formulas."""
        known = [*(f"file.{name}" for name in FILE_COLUMNS), *self.names, *(f"formula.{name}" for name in self.base.formulas)]
        return list(dict.fromkeys([*known, *self.base.columns(self.index)]))

    def edit_columns(self) -> None:
        dialog = _Dialog("Colunas", "Marque as que aparecem. Arraste para mudar a ordem.")
        items = QListWidget()
        items.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        items.setAccessibleName("Colunas")
        items.setFixedHeight(320)
        now = self.base.columns(self.index)
        for prop in [*now, *(item for item in self._properties() if item not in now)]:
            item = QListWidgetItem(self.base.title(prop))
            item.setData(PATH, prop)
            item.setCheckState(Qt.CheckState.Checked if prop in now else Qt.CheckState.Unchecked)
            items.addItem(item)
        dialog.content.addWidget(items)
        overlay = open_modal(self, dialog)

        def save() -> None:
            chosen = [items.item(index) for index in range(items.count())]
            self.base.show(self.index, [item.data(PATH) for item in chosen if item.checkState() == Qt.CheckState.Checked])
            overlay.close()
            self.save()

        dialog.accepted.connect(save)
        dialog.cancelled.connect(overlay.close)
        self.dialog = dialog

    def edit_filters(self) -> None:
        form = self.base.filter_form(self.index)
        if form is None:
            toast(self, "Este filtro é mais complexo do que o formulário mostra. Mude em Editar como texto.")
            self.edit_text()
            return
        dialog = FilterDialog(*form, [(self.base.title(prop), prop) for prop in self._properties()], shared=bool(self.base.data.get("filters")))
        overlay = open_modal(self, dialog)

        def save() -> None:
            self.base.set_filters(self.index, *dialog.values())
            overlay.close()
            self.save()

        dialog.accepted.connect(save)
        dialog.cancelled.connect(overlay.close)
        self.dialog = dialog


class _Dialog(QWidget):
    accepted = Signal()
    cancelled = Signal()

    def __init__(self, title: str, text: str):
        super().__init__()
        self.setObjectName("InlineModal")
        self.setFixedWidth(620)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(12)
        root.addWidget(label(title, "DialogTitle"))
        root.addWidget(label(text))
        self.content = QVBoxLayout()
        self.content.setSpacing(8)
        root.addLayout(self.content)
        root.addLayout(row(1, button("Cancelar", self.cancelled.emit), button("Salvar", self.accepted.emit, "check", primary=True)))


class FilterDialog(_Dialog):
    """The simple filters of a view, one in each line."""

    def __init__(self, mode: str, lines: list[tuple[str, str, str]], properties: list[tuple[str, str]], *, shared: bool):
        text = "Aparecem as notas que passam nestas condições."
        super().__init__("Filtros", f"{text} O filtro da base inteira continua valendo também." if shared else text)
        self.properties = [*((title, f"!{key}") for title, key in SPECIAL), *((title, key) for title, key in properties)]
        self.mode = QComboBox()
        self.mode.setAccessibleName("Como juntar as condições")
        self.mode.addItem("Todas as condições", "and")
        self.mode.addItem("Qualquer uma das condições", "or")
        self.mode.setCurrentIndex(self.mode.findData(mode))
        self.lines: list[tuple[QWidget, QComboBox, QComboBox, QLineEdit]] = []
        self.rows = QVBoxLayout()
        self.content.addWidget(self.mode)
        self.content.addLayout(self.rows)
        self.content.addLayout(row(button("Condição", self.add, "plus"), 1))
        for line in lines or [("", "tag", "")]:
            self.add(*line)

    def add(self, prop: str = "", test: str = "tag", value: str = "") -> None:
        names, tests, text = QComboBox(), QComboBox(), QLineEdit(value)
        for title, key in self.properties:
            names.addItem(title, key)
        key = f"!{test}" if not prop else bare(prop)
        if names.findData(key) < 0:
            names.addItem(prop, key)
        names.setCurrentIndex(names.findData(key))
        for title, key in TESTS:
            tests.addItem(title, key)
        tests.setCurrentIndex(max(0, tests.findData(test)))
        names.setAccessibleName("Propriedade")
        tests.setAccessibleName("Condição")
        text.setAccessibleName("Valor")
        text.setPlaceholderText("Valor")

        def fit() -> None:
            tests.setVisible(not names.currentData().startswith("!"))
            text.setVisible(names.currentData().startswith("!") or tests.currentData() not in ("filled", "empty"))

        names.currentIndexChanged.connect(fit)
        tests.currentIndexChanged.connect(fit)
        holder = QWidget()
        line = (holder, names, tests, text)
        layout = row(names, tests, text, button("", lambda: self.remove(line), "close", tooltip="Tirar esta condição"))
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setStretch(2, 1)
        holder.setLayout(layout)
        self.rows.addWidget(holder)
        self.lines.append(line)
        fit()

    def remove(self, line: tuple) -> None:
        self.lines.remove(line)
        line[0].hide()
        line[0].deleteLater()

    def values(self) -> tuple[str, list[tuple[str, str, str]]]:
        found = []
        for _holder, names, tests, text in self.lines:
            key, value = names.currentData(), text.text().strip()
            if key.startswith("!"):
                if value:
                    found.append(("", key[1:], value.lstrip("#") if key == "!tag" else value))
            elif value or tests.currentData() in ("filled", "empty"):
                found.append((key, tests.currentData(), value))
        return self.mode.currentData(), found


def _find(vault: Vault, files: dict[str, Stamp], notes: dict, wanted: str, index: int) -> Found:
    paths = sorted(files, key=str.lower)
    path = wanted if wanted in files else next(iter(paths), "")
    if not path:
        return Found([], "", None, Stamp(0, 0), 0, None, [], "")
    try:
        text, stamp = vault.open(path)
        base = Base(text)
    except TaskfyError as exc:
        return Found(paths, path, None, files[path], 0, None, [], str(exc))
    index = index if index < len(base.views) else 0
    shelf = Shelf(notes.values(), vault.created(notes) if "ctime" in text else None)
    try:
        return Found(paths, path, base, stamp, index, base.table(index, shelf, datetime.now()), shelf.names(), "")
    except TaskfyError as exc:
        return Found(paths, path, base, stamp, index, None, shelf.names(), str(exc))
