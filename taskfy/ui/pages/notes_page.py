from __future__ import annotations

import posixpath
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.memory import BRIEF_LIMIT, FOLDER, SETTING, Remembered
from taskfy.core.shared_notes import MISSING
from taskfy.core.text import fold
from taskfy.core.time_utils import local_today
from taskfy.core.vault import Hit, Links, Note, Stamp, Vault, clean_title, known_vaults
from taskfy.core.vault_text import parse, toggle_task
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.note_editor import NoteEditor
from taskfy.ui.components.note_map import NoteMap, prepare
from taskfy.ui.components.note_reader import NoteReader
from taskfy.ui.components.open_folder import warn_if_open
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    check_tab,
    clear_layout,
    confirm,
    label,
    last_line,
    page_layout,
    refills,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.pages.bases_panel import BasesPanel
from taskfy.ui.pages.deck_panel import show_menu
from taskfy.ui.utils.file_picker import pick_folder
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

PATH = Qt.ItemDataRole.UserRole
MAP_SETTING = "notes.map"
SAVE_MS, SEARCH_MS, LOOK_MS = 900, 200, 4000
SIDE_FROM = 960  # Width of the page that leaves room for the panel at the right.


class NotesPage(QWidget):
    """The notes of a folder of Markdown files, the same that Obsidian opens, and the memory of the AI, kept there too."""

    data_changed = Signal()
    agent_requested = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.agent_service
        self.settings = services.settings_service
        self.shared = services.shared_notes
        self.vault: Vault | None = None
        self.notes: dict[str, Note] = {}
        self.path = ""  # Of the open note.
        self.editing = False
        self._stamp = Stamp(0, 0)
        self._saved = ""  # The text that is in the file.
        self._dirty = self._locked = self._looking = self._loaded = False
        self._shown: object = None
        self._searches = self._maps = 0
        # One at a time and in order, so that an old answer never comes after a new one.
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

        self.tabs = tab_bar((("notes", "Notas", "note"), ("map", "Mapa", "globe"), ("bases", "Bases", "table"), ("memory", "Memória da IA", "agent")), self.show_tab)
        self.today_button = button("Nota do dia", self.open_today, "calendar")
        self.new_button = button("Nova nota", self.create_note, "plus", primary=True)
        self.folder_button = button("", self._show_folder_menu, "more", tooltip="Pasta das notas")
        root = page_layout(self, "Notas", *self.tabs.values(), self.today_button, self.new_button, self.folder_button)
        self.panels = {"notes": self._build_notes(), "map": self._build_map(), "bases": self._build_bases(), "memory": self._build_memory()}
        self.welcome = self._build_welcome()
        self.stack = QStackedWidget()
        for panel in (self.welcome, *self.panels.values()):
            self.stack.addWidget(panel)
        self.notice, self._quiet = self._build_notice(), ""
        root.addWidget(self.notice)
        root.addWidget(self.stack, 1)

        self._save_timer = self._timer(SAVE_MS, self.flush)
        self._search_timer = self._timer(SEARCH_MS, self._search)
        self._look_timer = QTimer(self)
        self._look_timer.setInterval(LOOK_MS)
        self._look_timer.timeout.connect(self._look)
        for keys, callback in (("Ctrl+E", self._toggle_mode), ("Ctrl+O", self.search.setFocus), ("Ctrl+S", self.flush)):
            QShortcut(QKeySequence(keys), self, activated=callback, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QApplication.instance().aboutToQuit.connect(self.flush)
        self.tab = "notes"

    def _timer(self, wait: int, callback) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(wait)
        timer.timeout.connect(callback)
        return timer

    # Building

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        empty = EmptyState(
            "Suas notas, ligadas umas às outras",
            "Escolha a pasta do Obsidian ou comece uma nova. As notas são arquivos comuns no seu computador, e a IA do"
            " Taskfy usa a mesma pasta para lembrar das coisas entre as conversas.",
        )
        column.addWidget(empty)
        self.waiting = label("")
        self.waiting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self.waiting)
        self.choices = row()
        column.addLayout(self.choices)
        column.addStretch(1)
        return page

    def _build_notice(self) -> QWidget:
        """What to do when the folder and the other devices do not have the same notes."""
        notice = QFrame()
        notice.setObjectName("Card")
        self.notice_text = label("")
        self.join_button = button("", lambda: self._settle(self.shared.join), "check", primary=True)
        self.delete_button = button("Apagar também nos outros", lambda: self._settle(self.shared.accept_missing), "delete")
        self.later_button = button("Agora não", self._hide_notice)
        buttons = row(self.join_button, self.delete_button, self.later_button)
        buttons.addStretch()
        layout = QVBoxLayout(notice)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.addWidget(self.notice_text)
        layout.addLayout(buttons)
        notice.hide()
        return notice

    def _show_notice(self, state: str) -> None:
        self.notice.setVisible(bool(state) and state != self._quiet)
        if not state:
            return
        gone = state == MISSING
        self.notice_text.setText(
            "Muitas notas sumiram desta pasta. Elas continuam nos outros aparelhos e pararam de ser atualizadas até você escolher."
            if gone
            else "Os outros aparelhos têm notas que não estão nesta pasta. Ao juntar, nada é apagado, e uma nota diferente dos dois lados fica com as duas versões."
        )
        self.join_button.setText("Trazer de volta" if gone else "Juntar")
        self.delete_button.setVisible(gone)
        self._state = state

    def _hide_notice(self) -> None:
        self._quiet = self._state
        self.notice.hide()

    def _settle(self, work) -> None:
        self.flush()
        self.notice.hide()

        def failed(error: str) -> None:
            toast(self, last_line(error, "Não foi possível juntar as notas."))

        run_in_background(self, work, lambda _result: self._look(), failed, self._pool)

    def _build_notes(self) -> QWidget:
        page = QWidget()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar, ou #etiqueta")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda: self._search_timer.start())
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setAccessibleName("Pastas e notas")
        self.tree.itemClicked.connect(self._tree_chosen)
        self.tree.itemActivated.connect(self._tree_chosen)
        self.results = QListWidget()
        self.results.setAccessibleName("Notas encontradas")
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.itemClicked.connect(lambda item: self._result_chosen(item))
        self.results.itemActivated.connect(lambda item: self._result_chosen(item))
        self.lists = QStackedWidget()
        self.lists.addWidget(self.tree)
        self.lists.addWidget(self.results)
        self.count = label("", wrap=False)
        left = QWidget()
        left.setFixedWidth(230)
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addWidget(self.lists, 1)
        column.addWidget(self.count)

        self.title = ElidedLabel("", "SectionTitle")
        self.state = label("", wrap=False)
        self.mode_button = button("Editar", self._toggle_mode, "edit")
        self.more_button = button("", self._show_note_menu, "more", tooltip="Mais opções")
        header = row(self.title, self.state, self.mode_button, self.more_button)
        header.setStretch(0, 1)
        self.reader = NoteReader()
        self.reader.note_requested.connect(self.follow)
        self.reader.tag_requested.connect(self.show_tag)
        self.reader.task_toggled.connect(self._toggle_task)
        self.editor = NoteEditor()
        self.editor.textChanged.connect(self._typed)
        self.editor.link_followed.connect(self.follow)
        self.body = QStackedWidget()
        self.body.addWidget(self.reader)
        self.body.addWidget(self.editor)
        self.note_panel = QWidget()
        middle = QVBoxLayout(self.note_panel)
        middle.setContentsMargins(0, 0, 0, 0)
        middle.addLayout(header)
        middle.addWidget(self.body, 1)
        self.nothing = EmptyState("Nenhuma nota aberta", "Escolha uma ao lado ou crie uma nova.", projection=False)
        self.middle = QStackedWidget()
        self.middle.addWidget(self.nothing)
        self.middle.addWidget(self.note_panel)

        self.side, self.about = scroll_column()
        self.side.setFixedWidth(210)
        layout = row(left, self.middle, self.side, spacing=16)
        layout.setStretch(1, 1)
        layout.setContentsMargins(0, 0, 0, 0)
        page.setLayout(layout)
        return page

    def _build_map(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        self.map_text = label()
        self.map = NoteMap()
        self.map.restore(self.settings.get(MAP_SETTING) or "")
        self.map.note_chosen.connect(self.open_note)
        self.map.arranged.connect(lambda: self.settings.set(MAP_SETTING, self.map.state()))
        self.map_tabs = tab_bar((("flat", "2D", "table"), ("globe", "3D", "globe")), self.show_map_as)
        check_tab(self.map_tabs, "globe" if self.map.deep else "flat")
        column.addLayout(
            row(
                *self.map_tabs.values(),
                button("Centralizar", self.map.center, "center", tooltip="Mostrar o mapa inteiro de novo"),
                button("Organizar", self.map.organize, "restore", tooltip="Desfazer o que você arrastou"),
                1,
            )
        )
        column.addWidget(self.map_text)
        column.addWidget(self.map, 1)
        return page

    def _build_bases(self) -> QWidget:
        self.bases = BasesPanel(self.settings, self._pool, self._path_from)
        self.bases.note_chosen.connect(self.open_note)
        self.bases.notes_changed.connect(self._look)
        return self.bases

    def _build_memory(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        self.memory_on = QCheckBox("Usar a memória nas conversas")
        self.memory_on.toggled.connect(self._memory_toggled)
        self.memory_text = label()
        scroll, self.memories = scroll_column()
        column.addWidget(self.memory_on)
        column.addWidget(self.memory_text)
        column.addWidget(scroll, 1)
        return page

    # Page

    def refresh(self) -> None:
        vault = self.service.vault()
        if (vault.folder if vault else None) != (self.vault.folder if self.vault else None):
            self.flush()
            self._forget_folder()
        self.vault = vault
        self.bases.use(vault)
        for widget in (*self.tabs.values(), self.today_button, self.new_button, self.folder_button):
            widget.setVisible(vault is not None)
        if not vault:
            self._fill_choices()
            self.notice.hide()
            count = self.shared.waiting()
            many = f"{count} notas de outros aparelhos esperam" if count > 1 else "Uma nota de outro aparelho espera"
            self.waiting.setText(f"{many} por uma pasta neste computador." if count else "")
            self.stack.setCurrentWidget(self.welcome)
            return
        self.show_tab(self.tab)
        if self.path and not self.editing:
            self._show_text()  # The colours may be of another theme.
        self.editor.colors.rehighlight()
        self._look()

    def _forget_folder(self) -> None:
        self.notes, self.path, self._shown, self._dirty, self._loaded = {}, "", None, False, False
        self._quiet = ""
        self.search.clear()
        self.tree.clear()
        self.middle.setCurrentWidget(self.nothing)
        clear_layout(self.about)

    def show_tab(self, key: str) -> None:
        self.tab = key
        check_tab(self.tabs, key)
        self.stack.setCurrentWidget(self.panels[key])
        if key == "map":
            self.flush()
            self._draw_map()
        elif key == "bases":
            self.flush()
            self.bases.refresh()
        elif key == "memory":
            self._fill_memory()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._look_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._look_timer.stop()
        self.flush()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.side.setVisible(self.width() >= SIDE_FROM)

    # The folder

    def _fill_choices(self) -> None:
        clear_layout(self.choices)
        self.choices.addStretch(1)
        for folder in known_vaults()[:3]:
            self.choices.addWidget(button(f"Usar {folder.name}", lambda folder=folder: warn_if_open(self, folder, lambda: self.use_folder(folder)), "check"))
        self.choices.addWidget(button("Escolher pasta", self.pick_folder, "folder"))
        self.choices.addWidget(button("Criar pasta nova", self.create_folder, "plus", primary=True))
        self.choices.addStretch(1)

    def _show_folder_menu(self) -> None:
        show_menu(
            self,
            self.folder_button,
            [
                ("Trocar de pasta", "folder", self.pick_folder),
                ("Criar pasta nova", "plus", self.create_folder),
                ("Deixar de usar esta pasta", "close", lambda: self.use_folder(None)),
            ],
        )

    def pick_folder(self) -> None:
        if folder := pick_folder(self, "Pasta das notas", Path.home()):
            warn_if_open(self, folder, lambda: self.use_folder(folder))

    def create_folder(self) -> None:
        if folder := pick_folder(self, "Onde criar a pasta de notas", Path.home() / "Documents"):
            warn_if_open(self, folder, lambda: self.use_folder(folder / "Notas do Taskfy", create=True))

    def use_folder(self, folder: Path | None, *, create: bool = False) -> None:
        self.flush()
        try:
            self.service.use_vault(folder, create=create)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        self.refresh()

    def _look(self) -> None:
        """See what changed in the folder: Obsidian and the AI write in it too."""
        if self._looking or not self.vault:
            return
        self._looking, vault = True, self.vault

        def done(found: tuple[dict[str, Note], str]) -> None:
            notes, state = found
            self._looking = False
            if self.vault and vault.folder == self.vault.folder:
                self._loaded = True
                self._show_notice(state)
                self._found(notes)
                if self.tab == "bases":
                    self.bases.refresh()

        def failed(error: str) -> None:
            self._looking = False
            toast(self, last_line(error, "Não foi possível ler as notas."))

        if not self._loaded:
            self.count.setText("Lendo as notas…")
        run_in_background(self, lambda: (vault.index(), self.shared.state()), done, failed, self._pool)

    def _found(self, notes: dict[str, Note]) -> None:
        shown = tuple((path, note.stamp) for path, note in notes.items())
        if shown == self._shown:
            return
        names_changed = set(notes) != set(self.notes) or self._shown is None
        self._shown, self.notes = shown, notes
        self.count.setText("1 nota" if len(notes) == 1 else f"{len(notes)} notas")
        if names_changed:
            self._fill_tree()
            links = Links(notes)
            self.editor.set_names(sorted((links.shortest(path) for path in notes), key=fold))
        self._follow_disk()
        self._fill_about()
        if self.search.text().strip():
            self._search()
        if self.tab == "map":
            self._draw_map()
        elif self.tab == "memory":
            self._fill_memory()

    def _follow_disk(self) -> None:
        """Show what someone else wrote in the open note. What is being typed here is never replaced."""
        if not self.path or self._dirty or not self.vault:
            return
        stamp = self.vault.stamp(self.path)
        if stamp is None:
            self._close_note()
        elif stamp != self._stamp:
            place = self.reader.verticalScrollBar().value()
            cursor = self.editor.textCursor().position()
            if self._load(self.path):
                self.reader.verticalScrollBar().setValue(place)
                moved = self.editor.textCursor()
                moved.setPosition(min(cursor, len(self.editor.toPlainText())))
                self.editor.setTextCursor(moved)

    # The list

    def _fill_tree(self) -> None:
        def folders(item: QTreeWidgetItem):
            for index in range(item.childCount()):
                child = item.child(index)
                if not child.data(0, PATH):
                    yield child
                    yield from folders(child)

        def place(item: QTreeWidgetItem) -> str:
            names = []
            while item:
                names.insert(0, item.text(0))
                item = item.parent()
            return "/".join(names)

        top = self.tree.invisibleRootItem()
        opened = {place(item) for item in folders(top) if item.isExpanded()}
        scroll = self.tree.verticalScrollBar().value()
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        folder = QIcon(icon("folder").pixmap(16, 16))  # The same when it is open.
        made: dict[str, QTreeWidgetItem] = {"": top}
        paths = sorted(self.notes, key=lambda path: [(index == path.count("/"), fold(part)) for index, part in enumerate(path.split("/"))])
        for path in paths:
            parent, so_far = top, ""
            for part in path.split("/")[:-1]:
                so_far = f"{so_far}/{part}" if so_far else part
                if so_far not in made:
                    made[so_far] = QTreeWidgetItem(parent, [part])
                    made[so_far].setIcon(0, folder)
                parent = made[so_far]
            item = QTreeWidgetItem(parent, [posixpath.basename(path)[:-3]])
            item.setData(0, PATH, path)
            item.setToolTip(0, plain_tip(path[:-3]))
        for name, item in made.items():
            if name in opened:
                item.setExpanded(True)
        self.tree.setUpdatesEnabled(True)
        self.tree.verticalScrollBar().setValue(scroll)
        self._mark_open()

    def _mark_open(self) -> None:
        pending = [self.tree.invisibleRootItem()]
        while pending:
            item = pending.pop()
            if self.path and item.data(0, PATH) == self.path:
                self.tree.setCurrentItem(item)
                return
            pending += [item.child(index) for index in range(item.childCount())]
        self.tree.setCurrentItem(None)

    def _tree_chosen(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        if path := item.data(0, PATH):
            self.open_note(path)
        else:
            item.setExpanded(not item.isExpanded())

    def _search(self) -> None:
        text = self.search.text().strip()
        self._searches += 1
        number, vault = self._searches, self.vault
        if not text or not vault:
            self.lists.setCurrentWidget(self.tree)
            return

        def done(found: list[Hit]) -> None:
            if number != self._searches:
                return
            self.results.clear()
            for hit in found:
                item = QListWidgetItem(f"{posixpath.basename(hit.path)[:-3]}\n{hit.line}")
                item.setData(PATH, hit.path)
                item.setData(PATH + 1, hit.heading)
                item.setToolTip(plain_tip(f"{hit.path[:-3]}\n{hit.line}"))
                self.results.addItem(item)
            if not found:
                item = QListWidgetItem("Nada encontrado.")
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                self.results.addItem(item)
            self.lists.setCurrentWidget(self.results)

        run_in_background(self, lambda: vault.search(text, 50), done, lambda error: toast(self, last_line(error, "A busca falhou.")), self._pool)

    def _result_chosen(self, item: QListWidgetItem) -> None:
        if path := item.data(PATH):
            self.open_note(path, item.data(PATH + 1) or "")

    def show_tag(self, tag: str) -> None:
        self.show_tab("notes")
        self.search.setText(f"#{tag}")
        self._search()

    # The open note

    def open_note(self, path: str, heading: str = "", *, edit: bool = False) -> None:
        self.show_tab("notes")
        if path != self.path:
            self.flush()
            if self._dirty or not self._load(path):
                return  # What was typed could not be saved, so it stays on the screen.
        self.middle.setCurrentWidget(self.note_panel)
        self._set_mode((edit or self.editing) and not self._locked)
        self._mark_open()
        self._fill_about()
        if heading:
            self._go_to(heading)

    def _load(self, path: str) -> bool:
        self._locked = False
        try:
            text, stamp = self.vault.open(path)
        except TaskfyError as exc:
            toast(self, str(exc))
            stamp = self.vault.stamp(path)
            if stamp is None:
                return False
            text, self._locked = self.vault.read(path), True
        self.path, self._stamp, self._dirty, self._saved = path, stamp, False, text
        blocked = self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(blocked)
        self.title.setText(posixpath.basename(path)[:-3])
        self.mode_button.setEnabled(not self._locked)
        self.state.setText("Só leitura" if self._locked else "")
        self._show_text()
        return True

    def _show_text(self) -> None:
        self.reader.show_note(self.vault, self.path, self.editor.toPlainText())

    def _close_note(self) -> None:
        self.path, self._dirty = "", False
        self._save_timer.stop()
        self.middle.setCurrentWidget(self.nothing)
        clear_layout(self.about)

    def _typed(self) -> None:
        # Qt also says that the text changed when only its colours did.
        if self.path and not self._locked and self.editor.toPlainText() != self._saved:
            self._dirty = True
            self.state.setText("Editando…")
            self._save_timer.start()

    def flush(self) -> None:
        """Save what was typed. When it fails, the text stays here and the next try is soon."""
        self._save_timer.stop()
        if not self._dirty or not self.vault or not self.path:
            return
        try:
            text = self.editor.toPlainText()
            self._stamp, clash = self.vault.save(self.path, text, self._stamp)
        except (TaskfyError, OSError):
            self.state.setText("Não foi possível salvar")
            toast(self, "A nota não foi salva. O texto continua aqui. Veja se a pasta das notas está acessível.")
            return
        self._dirty, self._saved = False, text
        self.state.setText("Salva")
        if clash:
            toast(self, "Esta nota também mudou fora daqui. A outra versão está na pasta .trash das notas.")

    def _set_mode(self, editing: bool) -> None:
        self.editing = editing
        self.mode_button.setText("Ler" if editing else "Editar")
        self.mode_button.setIcon(icon("book" if editing else "edit"))
        self.body.setCurrentWidget(self.editor if editing else self.reader)
        if editing:
            self.editor.setFocus()

    def _toggle_mode(self) -> None:
        if not self.path or self._locked:
            return
        if self.editing:
            self.flush()
            self._show_text()
            self._fill_about()
        self._set_mode(not self.editing)

    def _toggle_task(self, index: int) -> None:
        if self._locked:
            return
        place = self.reader.verticalScrollBar().value()
        text = toggle_task(self.editor.toPlainText(), index)
        if text == self.editor.toPlainText():
            return
        self.editor.setPlainText(text)
        self.flush()
        self._show_text()
        self.reader.verticalScrollBar().setValue(place)

    def _go_to(self, heading: str) -> None:
        headings = parse(self.editor.toPlainText()).headings
        wanted = fold(heading.rpartition("#")[2].strip())
        index = next((number for number, item in enumerate(headings) if fold(item.text) == wanted), None)
        if index is not None:
            self._show_heading(index)

    def _show_heading(self, index: int) -> None:
        headings = parse(self.editor.toPlainText()).headings
        if index < len(headings):
            if self.editing:
                self.editor.go_to_line(headings[index].line)
            else:
                self.reader.go_to(headings, index)

    def follow(self, target: str) -> None:
        """Open the note of a link. As in Obsidian, a link to a note that does not exist creates it."""
        name, _mark, heading = target.partition("#")
        name = name.strip()
        if not name:
            self._go_to(heading)
            return
        found = Links(self.notes).resolve(name, self.path) or self.vault.resolve(name, self.path)
        if not found:
            try:
                folder, _slash, title = name.removesuffix(".md").rpartition("/")
                found = self.vault.write(posixpath.join(folder, clean_title(title)), "")
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            toast(self, f"A nota “{posixpath.basename(found)[:-3]}” foi criada.")
            self.open_note(found, edit=True)
            self._look()
            return
        self.open_note(found, heading)

    # Creating and changing

    def _path_from(self, text: str) -> str:
        parts = [clean_title(part) for part in text.replace("\\", "/").split("/") if part.strip()]
        if not parts:
            raise ValidationError("Escreva o nome da nota.")
        return "/".join(parts)

    def create_note(self) -> None:
        folder = posixpath.dirname(self.path)
        if folder == FOLDER:
            folder = ""

        def save(values: dict) -> None:
            path = self.vault.write(self._path_from(values["name"]), "")
            QTimer.singleShot(0, self, lambda: self.open_note(path, edit=True))
            self._look()

        hint = "Ex.: Ideias/Aplicativo. Antes da barra vai a pasta."
        open_form(self, "Nova nota", [Field("name", "Nome", f"{folder}/" if folder else "", hint=hint)], save, "Criar")

    def open_today(self) -> None:
        try:
            path = self.vault.daily(local_today())
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        self.open_note(path, edit=True)
        self._look()

    def _show_note_menu(self) -> None:
        name = Links(self.notes).shortest(self.path)
        show_menu(
            self,
            self.more_button,
            [
                ("Conversar com a IA sobre esta nota", "agent", self.talk),
                ("Mudar nome ou pasta", "edit", self.rename_note),
                ("Copiar link", "copy", lambda: self._copy(f"[[{name}]]")),
                ("Apagar", "delete", self.delete_note),
            ],
        )

    def talk(self) -> None:
        self.flush()
        self.agent_requested.emit(f"Sobre a minha nota “{self.path[:-3]}”:")

    def _copy(self, text: str) -> None:
        QApplication.clipboard().setText(text)
        toast(self, "Copiado.")

    def rename_note(self) -> None:
        def save(values: dict) -> None:
            self.flush()
            if self._dirty:
                raise ValidationError("A nota ainda não foi salva. Tente de novo.")
            try:
                path = self.vault.rename(self.path, self._path_from(values["name"]))
            except OSError as exc:
                raise ValidationError("Não foi possível mudar o nome. Veja se a nota está aberta em outro programa.") from exc
            self._load(path)
            self._look()

        open_form(self, "Mudar nome ou pasta", [Field("name", "Nome", self.path[:-3], hint="Os links para ela são corrigidos.")], save)

    def delete_note(self) -> None:
        self.flush()
        path = self.path
        try:
            kept = self.vault.remove(path)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        self._close_note()
        self._look()

        def undo() -> None:
            try:
                self.vault.restore(kept, path)
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            self.open_note(path)
            self._look()

        if show := getattr(self.window(), "toast", None):
            show("A nota foi para a pasta .trash das notas.", "Desfazer", undo)

    # Beside the note

    @refills(lambda self: self.about)
    def _fill_about(self) -> None:
        clear_layout(self.about)
        note = self.notes.get(self.path)
        if not note:
            self.about.addStretch(1)
            return
        parsed = parse(self.editor.toPlainText())
        if parsed.headings:
            self.about.addWidget(label("Nesta nota", "GroupTitle", wrap=False))
            for index, item in enumerate(parsed.headings[:60]):
                self.about.addWidget(self._line("  " * (item.level - 1) + item.text, lambda index=index: self._show_heading(index)))
        links = Links(self.notes)
        # From what is in memory: reading the folder here would hold the window.
        citing = [item for item in self.notes.values() if item.path != self.path and any(links.resolve(link, item.path) == self.path for link in item.parsed.links)]
        self.about.addWidget(label("Citada em", "GroupTitle", wrap=False))
        for item in citing[:40]:
            self.about.addWidget(self._line(item.name, lambda path=item.path: self.open_note(path)))
        if not citing:
            self.about.addWidget(label("Nenhuma nota ainda."))
        if parsed.tags:
            self.about.addWidget(label("Etiquetas", "GroupTitle", wrap=False))
            for tag in parsed.tags[:30]:
                self.about.addWidget(self._line(f"#{tag}", lambda tag=tag: self.show_tag(tag)))
        self.about.addStretch(1)

    def _line(self, text: str, callback) -> QWidget:
        line = button("", callback)
        line.setObjectName("")
        line.setProperty("buttonRole", "nav")
        line.setText(line.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 170).replace("&", "&&"))
        line.setToolTip(plain_tip(text.strip()))
        line.setAccessibleName(text.strip())
        return line

    # Map

    def show_map_as(self, kind: str) -> None:
        check_tab(self.map_tabs, kind)
        self.map.use_globe(kind == "globe")

    def _draw_map(self) -> None:
        self._maps += 1
        number, vault = self._maps, self.vault
        self.map.current = self.path

        def done(found) -> None:
            if number != self._maps:
                return
            self.map.show_notes(found)
            text = "Arraste o fundo para mover ou girar, e um ponto para levá-lo. A roda aproxima e mostra mais nomes. Clique abre a nota. A outra cor é a memória da IA."
            if not found.notes:
                text = "Ainda não há notas. Ligue uma à outra escrevendo [[nome da nota]]."
            elif found.left_out:
                text += f" Aparecem as {len(found.notes)} mais ligadas; {found.left_out} ficaram de fora."
            self.map_text.setText(text)

        run_in_background(self, lambda: prepare(*vault.edges()), done, lambda error: toast(self, last_line(error, "O mapa não abriu.")), self._pool)

    # Memory

    def _memory_toggled(self, on: bool) -> None:
        if on != self.settings.get_bool(SETTING, True):
            self.settings.set_bool(SETTING, on)
            self._fill_memory()

    @refills(lambda self: self.memories)
    def _fill_memory(self) -> None:
        on = self.settings.get_bool(SETTING, True)
        self.memory_on.setChecked(on)
        clear_layout(self.memories)
        items = [self.service.memory.item(note) for path, note in self.notes.items() if path.startswith(f"{FOLDER}/")]
        self.memory_text.setText(
            f"A IA guarda aqui o que vale para as próximas conversas. Cada conversa começa só com os assuntos, em até"
            f" {BRIEF_LIMIT} letras, e ela lê o resto quando precisa. Você pode mudar ou apagar qualquer um."
            if on
            else "Desligada: as conversas começam sem estas notas, e a IA não guarda nada novo. O que já existe continua aqui."
        )
        for item in items:
            self.memories.addWidget(self._memory_row(item))
        if not items:
            self.memories.addWidget(EmptyState("Nada guardado ainda", "Diga em uma conversa: “lembre que…”.", projection=False))
        self.memories.addStretch(1)

    def _memory_row(self, item: Remembered) -> QFrame:
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(item.subject, "TaskTitle"))
        texts.addWidget(ElidedLabel(item.summary, "Muted"))
        forget = button("", lambda: self.confirm_forget(item), "delete", tooltip=f"Esquecer {item.subject}")
        layout = row(texts, button("Abrir", lambda: self.open_note(item.path), "right"), forget)
        layout.setStretch(0, 1)
        layout.setContentsMargins(14, 8, 10, 9)
        frame = QFrame()
        frame.setObjectName("TaskCard")
        frame.setLayout(layout)
        return frame

    def confirm_forget(self, item: Remembered) -> None:
        def forget() -> None:
            try:
                self.vault.remove(item.path)
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            if self.path == item.path:
                self._close_note()
            self._look()

        confirm(self, "Esquecer?", f"“{item.subject}” sai da memória da IA. A nota vai para a pasta .trash das notas.", "Esquecer", forget)
