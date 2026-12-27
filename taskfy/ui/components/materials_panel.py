"""The folder of study materials: courses with their classes in order, and photos, prints and documents."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QFrame, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import Material
from taskfy.core.services.material_service import MaterialService, moment_text
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.homework_panel import ask_homework
from taskfy.ui.components.open_folder import warn_if_open
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    label,
    last_line,
    open_modal,
    refills,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.pages.deck_panel import show_menu
from taskfy.ui.utils.file_picker import pick_any_files, pick_folder
from taskfy.ui.utils.worker import run_in_background

MAX_ROWS = 200
KIND_NAMES = {"video": "Vídeo", "music": "Áudio", "image": "Imagem", "book": "Livro", "document": "Documento", "other": "Arquivo"}
DOCUMENTS = ("document", "book", "image")  # Opened in the program of the person. Others could run something.


class MaterialsPanel(QWidget):
    changed = Signal()
    watch_requested = Signal(object)  # A Material.
    reading_changed = Signal()  # Sent from the thread that reads.

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.service: MaterialService = services.material_service
        self.voice = services.voice_service
        self._scanning = self._copying = False
        self.service.changed = self.reading_changed.emit
        self.reading_changed.connect(self._reading_changed)
        self._tick = QTimer(self)  # While the speech recognition is downloaded.
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._show_status)
        self.stack = QStackedWidget()
        self.empty = EmptyState(
            "Uma pasta para as suas aulas",
            "Escolha uma pasta em qualquer disco. Cada pasta dentro dela vira um curso, com as aulas na ordem: aula 1, aula 2, aula 10."
            " Seus outros aparelhos conectados também veem os arquivos.",
            "Escolher pasta",
        )
        self.empty.action_requested.connect(self.choose_folder)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self._build_list())
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.stack)

    def _build_list(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        self.course = QComboBox()
        self.course.setAccessibleName("Curso")
        self.course.setMinimumWidth(300)
        self.course.currentIndexChanged.connect(lambda _index: self._refresh_rows())
        self.more = button("", self._show_more, "more", tooltip="Opções da pasta")
        add = button("Adicionar arquivos", self.add_files, "upload", primary=True)
        root.addLayout(row(self.course, button("Novo curso", self.new_course, "plus"), 1, add, self.more))
        self.status = label()
        self.stop_button = button("Parar", self.voice.cancel_install, "stop")
        status = row(self.status, self.stop_button)
        status.setStretch(0, 1)
        root.addLayout(status)
        scroll, self.rows = scroll_column()
        root.addWidget(scroll, 1)
        return page

    # Folder

    def choose_folder(self) -> None:
        folder = pick_folder(self, "Pasta de materiais", self.service.folder() or Path.home())
        if folder:
            warn_if_open(self, folder, lambda: self._use_folder(folder))

    def _use_folder(self, folder: Path) -> None:
        try:
            self.service.choose(folder)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.refresh()

    def _show_more(self) -> None:
        show_menu(self, self.more, [("Abrir a pasta", "folder", self._open_folder), ("Escolher outra pasta", "edit", self.choose_folder)])

    def _open_folder(self) -> None:
        if (folder := self.service.folder()) and folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            toast(self, "A pasta não está disponível. O disco está conectado?")

    def new_course(self) -> None:
        def save(values: dict) -> None:
            self.service.new_course(values["name"])
            self._fill_courses(" ".join(values["name"].split()))

        open_form(self, "Novo curso", [Field("name", "Nome", limit=80, hint="Ex.: Redes de computadores")], save, "Criar")

    def add_files(self) -> None:
        if self._copying:
            toast(self, "Espere a cópia que está em andamento.")
            return
        paths = pick_any_files(self, "Adicionar ao curso")
        if not paths:
            return
        course = self.course.currentData() or ""

        def done(_count) -> None:
            self._copying = False
            self.refresh()

        def failed(error: str) -> None:
            done(0)
            toast(self, last_line(error, "Não foi possível copiar os arquivos."))

        self._copying = True
        self._show_status()
        run_in_background(self, lambda: self.service.add_files(course, paths), done, failed)

    # Showing

    def refresh(self) -> None:
        self.stack.setCurrentIndex(int(bool(self.service.folder() or self.service.courses())))
        self._fill_courses()
        if self._scanning:
            return
        self._scanning = True

        def done(changed: bool) -> None:
            self._scanning = False
            if changed:
                self._fill_courses()

        def failed(_error: str) -> None:
            self._scanning = False

        run_in_background(self, self.service.scan, done, failed)

    def _fill_courses(self, chosen: str | None = None) -> None:
        chosen = self.course.currentData() if chosen is None else chosen
        self.course.blockSignals(True)
        self.course.clear()
        for name, items in self.service.courses():
            lessons = [item for item in items if item.kind == "video"]
            seen = sum(bool(item.seen_at) for item in lessons)
            self.course.addItem((name or "Sem curso").replace("/", " › ") + (f"  ({seen} de {len(lessons)})" if lessons else ""), name)
        self.course.setCurrentIndex(max(0, self.course.findData(chosen)))
        self.course.blockSignals(False)
        self._refresh_rows()

    def _reading_changed(self) -> None:
        self._refresh_rows()
        self.changed.emit()

    def _show_status(self) -> None:
        installing = self.voice.progress is not None
        folder = self.service.folder()
        if installing:
            text = f"Baixando o reconhecimento de voz: {self.voice.progress}%"
        elif self._copying:
            text = "Copiando os arquivos. Os originais ficam onde estão."
        elif folder and not folder.is_dir():
            text = f"A pasta {folder} não está disponível. O disco está conectado?"
        else:
            text = str(folder or "Estes materiais estão em outro aparelho seu. Escolha uma pasta para ter os daqui.")
        self.status.setText(text)
        self.stop_button.setVisible(installing)

    @refills(lambda self: self.rows)
    def _refresh_rows(self) -> None:
        self._show_status()
        clear_layout(self.rows)
        course = self.course.currentData()
        items = next((items for name, items in self.service.courses() if name == course), [])
        notebooks = {item.id: item.name for item in self.services.notebook_service.list_notebooks()}
        jobs = {job.material.id: job for job in self.service.jobs()}
        for item in items[:MAX_ROWS]:
            self.rows.addWidget(self._row(item, notebooks.get(item.notebook_id, ""), jobs.get(item.id)))
        if len(items) > MAX_ROWS:
            self.rows.addWidget(label(f"E mais {len(items) - MAX_ROWS}. Separe em pastas para ver todos."))
        if not items:
            self.rows.addWidget(label("Nada neste curso ainda. Adicione vídeos, fotos, prints ou documentos, ou copie para a pasta."))
        self.rows.addStretch(1)

    def _row(self, item: Material, notebook: str, job) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        about = [KIND_NAMES.get(item.kind, "Arquivo")]
        if item.seen_at:
            about.append("Visto")
        elif item.stopped_at:
            about.append(f"Parou em {moment_text(item.stopped_at)}")
        about += [notebook and f"Caderno {notebook}", "" if item.for_ai else "Só para mim"]
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(item.title, "TaskTitle"))
        texts.addWidget(ElidedLabel("  ·  ".join(filter(None, about)), "Muted"))
        layout = row()
        if job:
            text = job.error or ("Na fila para ser lido" if job.percent is None else f"Lendo o conteúdo: {job.percent}%")
            texts.addWidget(label(text, "" if job.error else "Muted"))
        layout.addLayout(texts, 1)
        if job:
            layout.addWidget(button("Fechar aviso" if job.error else "Parar", lambda: self.service.cancel(item.id), "close"))
        if item.kind in ("video", "music"):
            layout.addWidget(button("Assistir" if item.kind == "video" else "Ouvir", lambda: self.watch_requested.emit(item), "play"))
        elif item.kind in DOCUMENTS:
            layout.addWidget(button("Abrir", lambda: self._open(item), "right"))
        seen = button("", lambda: self._mark_seen(item), "check", tooltip="Marcar como não visto" if item.seen_at else "Marcar como visto")
        if item.seen_at:
            seen.setIcon(icon("check", "primary"))
        layout.addWidget(seen)
        more = button("", lambda: self._show_options(item, more), "more", tooltip=f"Opções de {item.title}")
        layout.addWidget(more)
        layout.setContentsMargins(14, 8, 10, 9)
        frame.setLayout(layout)
        return frame

    def _open(self, item: Material) -> None:
        try:
            address = self.service.address(item)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        url = QUrl(address) if address.startswith("http://") else QUrl.fromLocalFile(address)
        QDesktopServices.openUrl(url)

    # What can be done with one

    def _show_options(self, item: Material, anchor: QWidget) -> None:
        options = []
        if self.service.can_read(item):
            options.append(("Usar em um caderno", "notebook", lambda: self.use(item)))
        options += [
            ("Marcar dever de casa", "calendar", lambda: self.give_homework(item)),
            ("Deixar só para mim" if item.for_ai else "Liberar para a IA", "lock" if item.for_ai else "agent", lambda: self._switch_ai(item)),
            ("Subir na ordem", "up", lambda: self._move(item, -1)),
            ("Descer na ordem", "down", lambda: self._move(item, 1)),
        ]
        show_menu(self, anchor, options)

    def give_homework(self, item: Material) -> None:
        if item.kind != "video":
            ask_homework(self, self.services, lambda _made: self.changed.emit(), notebook_id=item.notebook_id)
        else:
            ask_homework(self, self.services, lambda _made: self.changed.emit(), material=item)

    def _switch_ai(self, item: Material) -> None:
        self.service.set_for_ai(item, not item.for_ai)
        toast(self, "Agora só você usa este material." if item.for_ai else "A IA já pode usar este material.")
        self._refresh_rows()
        self.changed.emit()

    def _move(self, item: Material, step: int) -> None:
        self.service.move(item, step)
        self._refresh_rows()

    def _mark_seen(self, item: Material) -> None:
        self.service.mark_seen(item, not item.seen_at)
        self._fill_courses()
        self.changed.emit()

    def use(self, item: Material) -> None:
        if self.service.needs_voice(item) and self.service.path(item):
            self._offer_voice(lambda: self.use(item))
            return
        notebooks = self.services.notebook_service.list_notebooks()
        if not notebooks:
            toast(self, "Crie um caderno antes, na aba Cadernos.")
            return
        speech = item.kind in ("video", "music")
        text = (
            "O Taskfy ouve o vídeo uma vez, neste computador, e guarda o texto. Pode levar alguns minutos, e só a fala é entendida."
            if speech
            else "O Taskfy lê o arquivo uma vez, neste computador, e guarda o texto."
        )
        known = {notebook.id for notebook in notebooks}
        fields = [
            Field("about", "", text + " A IA recebe só os trechos ligados a cada pergunta.", "note"),
            Field("notebook", "Caderno", item.notebook_id if item.notebook_id in known else notebooks[0].id, "choice",
                  options=tuple((notebook.name, notebook.id) for notebook in notebooks)),
            Field("for_ai", "Quem usa", item.for_ai, "choice", options=(("Eu e a IA", True), ("Só eu, na busca do caderno", False))),
        ]  # fmt: skip

        def save(values: dict) -> None:
            self.service.use(item, values["notebook"], for_ai=values["for_ai"])
            self.changed.emit()

        open_form(self, item.title, fields, save, "Usar")

    def _offer_voice(self, then: Callable[[], object]) -> None:
        if self.voice.progress is not None:
            toast(self, "O reconhecimento de voz está sendo baixado. Tente quando terminar.")
            return

        def install() -> None:
            self._tick.start()
            run_in_background(self, self.voice.install, done, failed)

        def done(installed: bool) -> None:
            self._tick.stop()
            self._show_status()
            if installed and self.isVisible():
                then()

        def failed(error: str) -> None:
            self._tick.stop()
            self._show_status()
            toast(self, last_line(error, "O reconhecimento de voz não foi instalado."))

        dialog = ConfirmDialog(
            "Baixar o reconhecimento de voz?",
            f"Para entender a fala dos vídeos, o Taskfy usa um programa que roda aqui, sem internet e de graça. São cerca de {self.voice.megabytes} MB, uma vez só.",
            confirm_text="Baixar",
        )
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(overlay.close)
        dialog.confirmed.connect(install)


