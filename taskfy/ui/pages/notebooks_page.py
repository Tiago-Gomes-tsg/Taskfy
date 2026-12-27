from __future__ import annotations

import html
import re
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.memory import FOLDER
from taskfy.core.models.entities import (
    Book,
    Citation,
    Material,
    Notebook,
    NotebookEntry,
    NotebookSource,
)
from taskfy.core.services.material_service import moment_of
from taskfy.core.services.notebook_service import NOTE
from taskfy.core.text import fold
from taskfy.core.time_utils import format_day, local_day
from taskfy.ui.components.achievements import AchievementList
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.homework_panel import HomeworkPanel, ask_homework
from taskfy.ui.components.materials_panel import MaterialsPanel
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.video_player import VideoPlayer
from taskfy.ui.components.widgets import (
    PAGE_MARGINS,
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    last_line,
    open_modal,
    refills,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.pages.deck_panel import show_menu
from taskfy.ui.themes import theme
from taskfy.ui.utils.file_picker import pick_notebook_files
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

KINDS = {"answer": "Resposta da IA", "search": "Trechos encontrados", "summary": "Resumo da IA", "note": "Anotação"}
QUOTE = 280
GUIDE = (
    ("1. Crie um caderno", "Um caderno guarda um assunto, como uma matéria ou uma prova. Clique em Novo caderno e dê um nome."),
    ("2. Adicione as fontes", "Fontes são o que você quer estudar: PDF, EPUB, Word, texto colado, livros da Estante ou suas notas."
     " Clique em Adicionar, no quadro Fontes. Páginas escaneadas são só imagens e não funcionam."),
    ("3. Pergunte", "Escreva como falaria com um professor: “qual é a diferença entre TCP e UDP?”. A resposta usa só as suas fontes."),
    ("4. Confira", "Os números como [1] mostram de onde veio cada parte. Clique neles para ler o trecho original."),
    ("5. Guarde o que importa", "Resumir mostra os pontos principais. Criar cartões faz perguntas para você revisar em Estudar."
     " Anotar guarda as suas ideias."),
    ("6. Use as suas aulas", "Em Materiais, escolha uma pasta em qualquer disco para vídeos, fotos, prints e documentos. Cada pasta"
     " dentro dela é um curso, com as aulas em ordem. Usar em um caderno transcreve a aula uma vez só, no seu computador."),
    ("7. Escolha o que a IA vê", "O cadeado deixa um material só para você: ele aparece na sua busca, e nunca vai para a IA."
     " Do resto, ela recebe só os trechos ligados à pergunta, para gastar pouco."),
    ("8. Marque o dever de casa", "É uma tarefa com dia e hora: exercícios, cartões, uma aula ou leitura. Atrasou? Mude o horário."),
    ("9. Estude com a IA", "Abre uma conversa em que a {name} explica a matéria, faz perguntas ou revisa os cartões com você."
     " Também dá para pedir direto a ela, escrevendo ou falando: “me faça perguntas do caderno de Redes”."),
)  # fmt: skip
HOMEWORK = (
    "Me passe um dever de casa do que estudei por último, como um professor. Veja antes como vão os meus estudos e os meus horários livres,"
    " e combine comigo o dia e a hora antes de marcar."
)
SEEN_AT = 0.95  # Part of a class after which it counts as seen.
WITHOUT_AI = "Agora não há uma IA conectada. A busca nas fontes e as anotações já funcionam. Para o resto, conecte uma em Agente, Conexões."
STUDY = (
    ("Explicar a matéria", "book", "Me explique a matéria do Caderno “{name}”, do básico ao mais difícil, com exemplos simples."
     " Pare de tempos em tempos para ver se eu entendi."),
    ("Me fazer perguntas", "help", "Me faça perguntas sobre o Caderno “{name}”, uma de cada vez. Espere a minha resposta,"
     " corrija com base nas fontes e, no fim, diga o que preciso rever."),
    ("Revisar meus cartões", "cards", "Revise comigo os cartões de hoje do baralho “{name}”, um de cada vez: mostre só a pergunta,"
     " espere a minha resposta, corrija e registre como me saí. Se o baralho não existir, ofereça criar cartões a partir do Caderno."),
    ("Me passar um dever de casa", "calendar", "Me passe um dever de casa do Caderno “{name}”, como um professor: monte os exercícios"
     " a partir das fontes, veja meus horários livres e combine o dia e a hora comigo antes de marcar."),
    ("Criar conquistas para mim", "star", "Veja como vão os meus estudos e crie até três conquistas possíveis para o Caderno “{name}”."),
)  # fmt: skip


class ListDialog(QWidget):
    """A scrolling list in a panel, with the buttons at the bottom."""

    closed = Signal()

    def __init__(self, title: str, text: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedSize(620, 480)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)
        root.addWidget(label(title, "DialogTitle"))
        if text:
            root.addWidget(label(text))
        scroll, self.items = scroll_column()
        root.addWidget(scroll, 1)
        self.close_button = button("Fechar", self.closed.emit)
        self.footer = row(1, self.close_button)
        root.addLayout(self.footer)
        self.initial_focus = self.close_button

    def show_over(self, page: QWidget) -> ModalOverlay:
        overlay = open_modal(page, self)
        self.closed.connect(overlay.close)
        return overlay


class NotebooksPage(QWidget):
    """Notebooks: sources about one subject on the left, questions, summaries and notes on the right."""

    data_changed = Signal()
    study_requested = Signal(str)  # What to ask the agent.

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.notebook_service
        self.agent = services.agent_service
        self.flashcards = services.flashcard_service
        self.notebook: Notebook | None = None
        self.stop: Event | None = None
        self._loading_sources = False
        self.services = services
        self.materials = services.material_service
        self.achievements = services.achievement_service
        self.lesson: Material | None = None
        self.tab = "notebooks"
        QApplication.instance().aboutToQuit.connect(self._cancel)
        self.stack = QStackedWidget()
        self.overview = self._build_overview()
        self.detail = self._build_detail()
        self.stack.addWidget(self.overview)
        self.stack.addWidget(self.detail)
        self.player = VideoPlayer(services)
        self.player.position_saved.connect(self._keep_place)
        self.player.finished.connect(self._lesson_finished)
        self.player.back_requested.connect(self._leave_lesson)
        self.player.next_requested.connect(self._next_lesson)
        self.stack.addWidget(self.player)
        self._came_from = self.overview
        root = QVBoxLayout(self)
        root.setContentsMargins(*PAGE_MARGINS)
        root.addWidget(self.stack)

    # Building

    def _build_overview(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.tabs = tab_bar(
            (
                ("notebooks", "Cadernos", "notebook"),
                ("materials", "Materiais", "folder"),
                ("homework", "Dever de casa", "calendar"),
                ("achievements", "Conquistas", "star"),
            ),
            self.show_tab,
        )
        self.new_button = button("Novo caderno", self.create_notebook, "plus", primary=True)
        root.addLayout(row(label("Cadernos", "PageTitle", wrap=False), self._help_button(), 1, self.new_button))
        root.addLayout(row(*self.tabs.values(), 1))
        scroll, self.notebooks = scroll_column()
        self.materials_panel = MaterialsPanel(self.services)
        self.materials_panel.watch_requested.connect(self.watch)
        self.materials_panel.changed.connect(self._studied)
        self.homework_panel = HomeworkPanel(self.services)
        self.homework_panel.changed.connect(self._studied)
        self.homework_panel.ai_requested.connect(lambda: self.study_requested.emit(HOMEWORK))
        achievements, self.achievement_box = scroll_column()
        self.views = {
            "notebooks": scroll, "materials": self.materials_panel, "homework": self.homework_panel, "achievements": achievements,
        }  # fmt: skip
        self.view_stack = QStackedWidget()
        for view in self.views.values():
            self.view_stack.addWidget(view)
        root.addWidget(self.view_stack, 1)
        return page

    def show_tab(self, key: str) -> None:
        self.tab = key
        check_tab(self.tabs, key)
        self.new_button.setVisible(key == "notebooks")
        self.view_stack.setCurrentWidget(self.views[key])
        self._refresh_overview()

    def _studied(self) -> None:
        """Something was seen or done: the goals are looked at, and the other pages hear about it."""
        if won := self.achievements.fresh("study"):
            toast(self, f"Conquista nova: {won[0].title}." if len(won) == 1 else f"{len(won)} conquistas novas.")
        if self.stack.currentWidget() is self.detail and self.notebook:
            self._refresh_detail()
        self.data_changed.emit()

    # Classes

    def watch(self, item: Material, second: int | None = None) -> None:
        try:
            address = self.materials.address(item)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.player.close_video()
        if self.stack.currentWidget() is not self.player:
            self._came_from = self.stack.currentWidget()
        self.lesson = self.materials.get(item.id)
        self.stack.setCurrentWidget(self.player)
        start = item.stopped_at if second is None else second
        self.player.open(item.title, address, start * 1000, has_next=self.materials.next_of(item) is not None)

    def _keep_place(self, position: int, duration: int) -> None:
        if not self.lesson:
            return
        if position < duration * SEEN_AT:
            self.materials.keep_place(self.lesson, position // 1000)
        elif not self.lesson.seen_at:
            self.materials.mark_seen(self.lesson, True)
            self.lesson = self.materials.get(self.lesson.id)
            self._studied()

    def _lesson_finished(self) -> None:
        if self.lesson:
            if not self.lesson.seen_at:
                self.materials.mark_seen(self.lesson, True)
                self._studied()
            self.lesson = None
            self._leave_lesson()

    def _next_lesson(self) -> None:
        if self.lesson and (after := self.materials.next_of(self.lesson)):
            self.watch(after)

    def _leave_lesson(self) -> None:
        self.player.close_video()
        self.lesson = None
        self.stack.setCurrentWidget(self._came_from)
        self.refresh()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.player.pause()
        super().hideEvent(event)

    def _build_detail(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.title = ElidedLabel("", "PageTitle")
        self.more = button("", self._show_more, "more", tooltip="Mais opções")
        self.homework_button = button("Dever de casa", self.give_homework, "calendar")
        self.note_button = button("Anotar", lambda: self.edit_note(None), "edit")
        back = button("", self.show_overview, "left", tooltip="Voltar")
        header = row(back, self.title, self.note_button, self.homework_button, self._help_button(), self.more)
        header.setStretch(1, 1)
        root.addLayout(header)

        self.add_button = button("Adicionar", self._show_add, "plus")
        sources, sources_layout = card()
        sources.setFixedWidth(270)
        sources_layout.addLayout(row(label("Fontes", "SectionTitle", wrap=False), 1, self.add_button))
        self.sources_status = label()
        sources_layout.addWidget(self.sources_status)
        scroll, self.sources = scroll_column()
        sources_layout.addWidget(scroll, 1)

        self.question = QLineEdit()
        self.question.setMaxLength(1000)
        self.question.returnPressed.connect(lambda: self.ask())
        self.ask_button = button("Perguntar", lambda: self.ask(), "search", primary=True)
        self.search_button = button("Só buscar", lambda: self.ask(only_search=True), tooltip="Mostrar os trechos, sem usar a IA")
        self.summary_button = button("Resumir", self.summarize, "list")
        self.cards_button = button("Criar cartões", self.suggest_cards, "copy")
        self.study_button = button("Estudar com a IA", self._show_study, "agent")
        self.stop_button = button("Parar", self._cancel, "stop")
        self.status = label()
        self.status.setAccessibleName("Situação")
        entries, self.entries = scroll_column()
        right = QVBoxLayout()
        right.setSpacing(10)
        ask = row(self.question, self.search_button, self.ask_button)
        ask.setStretch(0, 1)
        right.addLayout(ask)
        tools = row(self.study_button, self.summary_button, self.cards_button, 1)
        right.addLayout(tools)
        state = row(self.status, self.stop_button)
        state.setStretch(0, 1)
        right.addLayout(state)
        right.addWidget(entries, 1)
        body = row(sources, right, spacing=16)
        body.setStretch(1, 1)
        root.addLayout(body, 1)
        return page

    def _help_button(self) -> QWidget:
        return button("", self.show_guide, "help", tooltip="Como usar os Cadernos")

    def show_guide(self) -> None:
        dialog = ListDialog(
            "Como usar os Cadernos",
            "Você junta o material de um assunto, e a IA ajuda a estudar só com ele. É a mesma ideia do NotebookLM, do Google.",
        )
        steps = [(title, text.format(name=self.agent.name())) for title, text in GUIDE]
        if not self.service.has_ai:
            steps.append(("Falta conectar uma IA", WITHOUT_AI))
        for title, text in steps:
            frame, layout = card(name="TaskCard")
            layout.setContentsMargins(14, 9, 12, 10)
            layout.addWidget(label(title, "TaskTitle"))
            layout.addWidget(label(text, ""))
            dialog.items.addWidget(frame)
        dialog.items.addStretch(1)
        dialog.show_over(self)

    def give_homework(self) -> None:
        ask_homework(self, self.services, lambda _made: self._studied(), notebook_id=self.notebook.id)

    def _show_study(self) -> None:
        name = self.notebook.name
        show_menu(
            self,
            self.study_button,
            [(title, sign, lambda text=text: self.study_requested.emit(text.format(name=name))) for title, sign, text in STUDY],
        )

    # Navigation

    def refresh(self) -> None:
        if self.stack.currentWidget() is self.detail and self.notebook:
            try:
                self.notebook = self.service.get(self.notebook.id)
            except TaskfyError:
                self.show_overview()
                return
            self._refresh_detail()
        elif self.stack.currentWidget() is self.overview:
            self.show_tab(self.tab)

    def show_overview(self) -> None:
        self._cancel()
        self.notebook = None
        self.stack.setCurrentWidget(self.overview)
        self.show_tab("notebooks")

    def open(self, notebook: Notebook) -> None:
        self.notebook = notebook
        self.question.clear()
        self.stack.setCurrentWidget(self.detail)
        self._refresh_detail()
        self.question.setFocus()

    # Overview

    def _refresh_overview(self) -> None:
        if self.tab == "notebooks":
            self._refresh_notebooks()
        elif self.tab == "materials":
            self.materials_panel.refresh()
        elif self.tab == "homework":
            self.homework_panel.refresh()
        else:
            self._refresh_achievements()

    @refills(lambda self: self.achievement_box)
    def _refresh_achievements(self) -> None:
        clear_layout(self.achievement_box)
        self.achievement_box.addWidget(AchievementList(self.achievements, "study", lambda: self._later(self._refresh_achievements)))
        self.achievement_box.addStretch(1)

    @refills(lambda self: self.notebooks)
    def _refresh_notebooks(self) -> None:
        clear_layout(self.notebooks)
        notebooks = self.service.list_notebooks()
        for notebook in notebooks:
            self.notebooks.addWidget(self._notebook_row(notebook))
        if not notebooks:
            empty = EmptyState(
                "Um caderno para cada assunto",
                "Junte PDFs, livros e anotações, pergunte sobre eles e veja de qual trecho veio cada resposta.",
                "Novo caderno",
            )
            empty.action_requested.connect(self.create_notebook)
            self.notebooks.addWidget(empty)
        self.notebooks.addStretch(1)

    def _notebook_row(self, notebook: Notebook) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(notebook.name, "TaskTitle"))
        count = "1 fonte" if notebook.source_count == 1 else f"{notebook.source_count} fontes"
        texts.addWidget(ElidedLabel(f"{count}  ·  {format_day(local_day(notebook.updated_at))}", "Muted"))
        layout = row(texts, button("Abrir", lambda: self.open(notebook), "right"))
        layout.setStretch(0, 1)
        layout.setContentsMargins(14, 8, 10, 9)
        frame.setLayout(layout)
        return frame

    def create_notebook(self) -> None:
        open_form(
            self,
            "Novo caderno",
            [Field("name", "Assunto", limit=80, hint="Ex.: Redes de computadores")],
            # The panel closes first, so the question gets the focus.
            lambda values: self._later(self.open, self.service.create(values["name"])),
            "Criar",
        )

    def _later(self, callback, *args) -> None:
        QTimer.singleShot(0, self, lambda: callback(*args))

    def _show_more(self) -> None:
        show_menu(
            self,
            self.more,
            [("Renomear", "edit", self.rename_notebook), ("Excluir caderno", "delete", self.confirm_delete)],
        )

    def rename_notebook(self) -> None:
        def save(values: dict) -> None:
            self.service.rename(self.notebook.id, values["name"])
            self.refresh()

        open_form(self, "Renomear caderno", [Field("name", "Assunto", self.notebook.name, limit=80)], save)

    def confirm_delete(self) -> None:
        def delete() -> None:
            self.service.delete(self.notebook.id)
            self.show_overview()

        confirm(
            self,
            "Excluir caderno?",
            f"As fontes, respostas e anotações de “{self.notebook.name}” saem do Taskfy."
            " Os arquivos originais e os cartões já criados ficam.",
            "Excluir",
            delete,
        )

    # Sources

    def _refresh_detail(self) -> None:
        self.title.setText(self.notebook.name)
        clear_layout(self.sources)
        sources = self.service.sources(self.notebook.id)
        for source in sources:
            self.sources.addWidget(self._source_row(source))
        self.sources.addStretch(1)
        if not self._loading_sources:
            self.sources_status.setText("PDF, EPUB, Word, texto ou livros da Estante.")
        self.sources_status.setVisible(self._loading_sources or not sources)
        self._refresh_entries()
        self._update_buttons()

    def _source_row(self, source: NotebookSource) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(ElidedLabel(source.title, "TaskTitle"))
        kind = {"text": "Texto", NOTE: "Nota"}.get(source.kind) or source.kind.upper()
        if source.kind == NOTE and not self.service.note_stamp(source):
            kind = "Nota que não está na pasta: vale o último texto"
        texts.addWidget(label(kind if source.for_ai else f"{kind}  ·  Só para mim", wrap=False))
        lock = button(
            "", lambda: self._switch_ai(source), "lock", tooltip="Só para mim: a IA não usa esta fonte" if source.for_ai else "Liberar para a IA"
        )
        if not source.for_ai:
            lock.setIcon(icon("lock", "primary"))
        lock.setVisible(source.kind != NOTE)  # The AI reads the notes anyway, so a lock here would promise too much.
        remove = button("", lambda: self.confirm_remove(source), "delete", tooltip=f"Remover {source.title}")
        layout = row(texts, lock, remove, spacing=4)
        layout.setStretch(0, 1)
        layout.setContentsMargins(12, 6, 6, 7)
        frame.setLayout(layout)
        return frame

    def _switch_ai(self, source: NotebookSource) -> None:
        if material := self.materials.by_key(source.material):
            self.materials.set_for_ai(material, not source.for_ai)
        else:
            self.service.set_for_ai(source, not source.for_ai)
        toast(self, "Agora só você usa esta fonte." if source.for_ai else "A IA já pode usar esta fonte.")
        self._refresh_detail()

    def confirm_remove(self, source: NotebookSource) -> None:
        def remove() -> None:
            self.service.remove_source(source.id)
            self.refresh()

        confirm(
            self,
            "Remover fonte?",
            f"“{source.title}” sai deste caderno. O arquivo original fica onde está.",
            "Remover",
            remove,
        )

    def _show_add(self) -> None:
        show_menu(
            self,
            self.add_button,
            [
                ("Arquivos do computador", "upload", self.pick_files),
                ("Livros da Estante", "book", self.pick_books),
                ("Notas", "note", self.pick_notes),
                ("Colar um texto", "copy", self.paste_text),
                ("Aulas e materiais", "folder", self._open_materials),
            ],
        )

    def _open_materials(self) -> None:
        self.show_overview()
        self.show_tab("materials")

    def pick_files(self) -> None:
        self.add_files(pick_notebook_files(self))

    def add_files(self, paths: list[Path]) -> None:
        self._add([(path.name, lambda i, path=path: self.service.add_file(i, path)) for path in paths])

    def pick_books(self) -> None:
        books = self.service.available_books()
        if not books:
            toast(self, "Não há PDF nem EPUB na Estante.")
            return
        dialog = ListDialog("Livros da Estante")
        checks: list[tuple[QCheckBox, Book]] = []
        for book in books:
            check = QCheckBox(book.title.replace("&", "&&"))
            checks.append((check, book))
            dialog.items.addWidget(check)
        dialog.items.addStretch(1)
        overlay = dialog.show_over(self)

        def add() -> None:
            chosen = [book for check, book in checks if check.isChecked()]
            overlay.close()
            self._add([(book.title, lambda i, book=book: self.service.add_book(i, book)) for book in chosen])

        dialog.footer.addWidget(button("Adicionar", add, "plus", primary=True))

    def pick_notes(self) -> None:
        vault = self.service.vault()
        used = {source.title.lower() for source in self.service.sources(self.notebook.id) if source.kind == NOTE}
        paths = sorted(
            (path for path in (vault.files() if vault else ()) if not path.startswith(f"{FOLDER}/") and path[:-3].lower() not in used), key=fold
        )
        if not paths:
            toast(self, "Não há outra nota para adicionar." if vault else "Escolha primeiro a pasta das notas, na página Notas.")
            return
        dialog = ListDialog("Notas", "Quando uma nota mudar, o caderno usa o texto novo.")
        search, notes = QLineEdit(), QListWidget()
        search.setPlaceholderText("Buscar pelo nome")
        search.setClearButtonEnabled(True)
        notes.setAccessibleName("Notas")
        for path in paths:
            item = QListWidgetItem(path[:-3])
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            notes.addItem(item)
        items = [notes.item(index) for index in range(notes.count())]

        def narrow(text: str) -> None:
            for item in items:
                item.setHidden(fold(text.strip()) not in fold(item.text()))

        search.textChanged.connect(narrow)
        dialog.items.addWidget(search)
        dialog.items.addWidget(notes, 1)
        overlay = dialog.show_over(self)

        def add() -> None:
            chosen = [item.text() for item in items if item.checkState() == Qt.CheckState.Checked]
            overlay.close()
            self._add([(name, lambda i, name=name: self.service.add_note(i, name)) for name in chosen])

        dialog.footer.addWidget(button("Adicionar", add, "plus", primary=True))

    def paste_text(self) -> None:
        def save(values: dict) -> None:
            self.service.add_text(self.notebook.id, values["title"], values["text"])
            self.refresh()

        open_form(
            self, "Colar um texto", [Field("title", "Título"), Field("text", "Texto", kind="text")], save, "Adicionar"
        )

    def _add(self, jobs: list) -> None:
        """Read the sources one by one. A long PDF takes some seconds."""
        if not jobs or self._loading_sources:
            return
        notebook_id = self.notebook.id
        problems: list[str] = []

        def work() -> None:
            for _name, add in jobs:
                try:
                    add(notebook_id)
                except TaskfyError as exc:
                    problems.append(str(exc))

        def done(_result=None) -> None:
            self._finish_sources()
            if problems:
                more = f" E mais {len(problems) - 1} com problema." if len(problems) > 1 else ""
                toast(self, problems[0] + more)

        def failed(error: str) -> None:
            self._finish_sources()
            toast(self, last_line(error, "A fonte não foi adicionada."))

        self._loading_sources = True
        self.sources_status.setText(f"Lendo {jobs[0][0]}…" if len(jobs) == 1 else f"Lendo {len(jobs)} fontes…")
        self.sources_status.show()
        self._update_buttons()
        run_in_background(self, work, done, failed)

    def _finish_sources(self) -> None:
        self._loading_sources = False
        self.refresh()

    # Questions

    def _update_buttons(self) -> None:
        busy, ai = self.stop is not None, self.service.has_ai
        sources = bool(self.notebook and self.service.sources(self.notebook.id))
        self.add_button.setEnabled(not self._loading_sources)
        self.ask_button.setEnabled(sources and not busy)
        self.search_button.setVisible(ai)
        self.search_button.setEnabled(sources and not busy)
        for widget in (self.summary_button, self.cards_button, self.study_button):
            widget.setVisible(ai)
            widget.setEnabled(sources and not busy)
        self.stop_button.setVisible(busy)
        self.ask_button.setText("Perguntar" if ai else "Buscar")
        self.question.setPlaceholderText("Pergunte sobre as fontes" if ai else "Busque nas fontes")
        if not busy:
            self.status.setText("" if ai else "Sem IA ligada, a busca mostra os trechos que mais combinam.")
            self.status.setVisible(not ai)

    def _run(self, message: str, work, done) -> None:
        if self.stop is not None or not self.notebook:
            return
        notebook_id, stop = self.notebook.id, Event()
        self.stop = stop
        self.status.setText(message)
        self.status.show()
        self._update_buttons()

        def finish(handler, value) -> None:
            if self.stop is stop:
                self.stop = None
            # Whoever left the notebook does not want its result on top of another one.
            if self.notebook and self.notebook.id == notebook_id and not stop.is_set():
                handler(value)
            if self.notebook:
                self._update_buttons()

        run_in_background(
            self,
            lambda: work(notebook_id, stop),
            lambda result: finish(done, result),
            lambda error: finish(lambda text: toast(self, last_line(text, "Não foi possível responder.")), error),
        )

    def _cancel(self) -> None:
        if self.stop is not None:
            self.stop.set()
            self.stop = None
            if self.notebook:
                self._update_buttons()

    def ask(self, only_search: bool = False) -> None:
        question = self.question.text().strip()
        if not question or not self.ask_button.isEnabled():
            return

        def done(_entry: NotebookEntry) -> None:
            if self.question.text().strip() == question:
                self.question.clear()
            self._refresh_entries()

        self._run(
            "Buscando…" if only_search or not self.service.has_ai else "Lendo os trechos e escrevendo a resposta…",
            lambda notebook_id, stop: self.service.ask(notebook_id, question, stop, only_search=only_search),
            done,
        )

    def summarize(self) -> None:
        self._run("Escrevendo o resumo…", self.service.summarize, lambda _entry: self._refresh_entries())

    def suggest_cards(self) -> None:
        self._run("Escrevendo os cartões…", self.service.suggest_cards, self._choose_cards)

    def _choose_cards(self, cards: list[tuple[str, str]]) -> None:
        deck_name = self.notebook.name
        dialog = ListDialog(
            "Cartões sugeridos", f"Confira antes de salvar. Os marcados vão para o baralho {deck_name}, em Estudar."
        )
        checks = []
        for front, back in cards:
            check = QCheckBox(front.replace("&", "&&"))
            check.setChecked(True)
            check.setToolTip(plain_tip(front))
            answer = label(back)
            answer.setContentsMargins(28, 0, 0, 6)
            checks.append(check)
            dialog.items.addWidget(check)
            dialog.items.addWidget(answer)
        dialog.items.addStretch(1)
        overlay = dialog.show_over(self)

        def save() -> None:
            chosen = [pair for check, pair in zip(checks, cards, strict=True) if check.isChecked()]
            overlay.close()
            if chosen:
                deck, added = self.flashcards.import_cards(deck_name, chosen)
                toast(self, f"{added} cartões novos em {deck.name}.")
                self.data_changed.emit()

        dialog.footer.addWidget(button("Salvar cartões", save, "check", primary=True))

    # Entries

    @refills(lambda self: self.entries)
    def _refresh_entries(self) -> None:
        clear_layout(self.entries)
        for entry in self.service.entries(self.notebook.id):
            self.entries.addWidget(self._entry_card(entry))
        self.entries.addStretch(1)

    def _entry_card(self, entry: NotebookEntry) -> QFrame:
        copy = button("", lambda: self._copy(entry), "copy", tooltip="Copiar")
        delete = button("", lambda: self._delete_entry(entry), "delete", tooltip="Excluir")
        actions = [copy, delete]
        if entry.kind == "note":
            actions.insert(0, button("", lambda: self.edit_note(entry), "edit", tooltip="Editar"))
        frame, layout = card()
        layout.addLayout(row(label(KINDS[entry.kind], wrap=False), 1, *actions))
        layout.addWidget(label(entry.title, "SectionTitle"))
        if entry.body:
            layout.addWidget(self._body(entry))
        for number, citation in enumerate(entry.citations, start=1):
            layout.addWidget(self._citation(number, citation, quoted=entry.kind == "search"))
        return frame

    def _body(self, entry: NotebookEntry) -> QLabel:
        text = html.escape(entry.body).replace("\n", "<br>")
        if entry.citations:
            style = f"color:{theme.color('text')};text-decoration:underline"
            text = re.sub(r"\[(\d+)\]", rf'<a href="\1" style="{style}">[\1]</a>', text)
        body = QLabel(text)
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        body.linkActivated.connect(lambda number: self._open_number(entry, int(number)))
        return body

    def _open_number(self, entry: NotebookEntry, number: int) -> None:
        if 1 <= number <= len(entry.citations):
            self.show_citation(entry.citations[number - 1])

    def _citation(self, number: int, citation: Citation, *, quoted: bool) -> QWidget:
        place = "  ·  ".join(filter(None, (citation.title, citation.place)))
        name = ElidedLabel(f"[{number}]  {place}", "TaskTitle" if quoted else "Muted")
        see = button("Ver trecho", lambda: self.show_citation(citation))
        see.setAccessibleName(f"Ver trecho {number}")
        line = row(name, see)
        line.setStretch(0, 1)
        line.setContentsMargins(0, 0, 0, 0)
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(line)
        if quoted:
            short = citation.text if len(citation.text) <= QUOTE else citation.text[:QUOTE].rsplit(" ", 1)[0].rstrip(" .,;:") + "…"
            layout.addWidget(label(short))
        return holder

    def show_citation(self, citation: Citation) -> None:
        dialog = ListDialog(citation.title, citation.place)
        text = html.escape(self.service.context(citation)).replace("\n\n", "<br><br>")
        quote = html.escape(citation.text)
        body = QLabel(text.replace(quote, f"<b>{quote}</b>", 1))
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dialog.items.addWidget(body)
        dialog.items.addStretch(1)
        source = next((item for item in self.service.sources(self.notebook.id) if item.id == citation.source_id), None)
        lesson, second = self.materials.by_key(source.material) if source else None, moment_of(citation.place)
        if lesson and second is not None:
            watch = button("Assistir neste ponto", lambda: self.watch(lesson, second), "play", primary=True)
            watch.clicked.connect(dialog.closed)
            dialog.footer.addWidget(watch)
        dialog.show_over(self)

    def edit_note(self, entry: NotebookEntry | None) -> None:
        def save(values: dict) -> None:
            self.service.save_note(self.notebook.id, values["title"], values["body"], entry.id if entry else None)
            self._refresh_entries()

        title, body = (entry.title, entry.body) if entry else ("", "")
        open_form(
            self,
            "Editar anotação" if entry else "Nova anotação",
            [Field("title", "Título", title), Field("body", "Anotação", body, kind="text")],
            save,
        )

    def _copy(self, entry: NotebookEntry) -> None:
        places = [f"[{n}] {c.title} {c.place}".strip() for n, c in enumerate(entry.citations, start=1)]
        QApplication.clipboard().setText("\n\n".join(filter(None, (entry.title, entry.body, "\n".join(places)))))
        toast(self, "Copiado.")

    def _delete_entry(self, entry: NotebookEntry) -> None:
        def delete() -> None:
            self.service.delete_entry(entry.id)
            self._refresh_entries()

        confirm(self, "Excluir?", f"“{entry.title[:80]}” sai deste caderno.", "Excluir", delete)
