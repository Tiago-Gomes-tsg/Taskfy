from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import AnimeEpisode, AnimeSeries
from taskfy.core.services.anime_service import OFFICIAL_SITES, WATCHED_AT
from taskfy.integrations.anime.youtube import FEED_LIMIT
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, FormDialog, open_form
from taskfy.ui.components.video_player import VideoPlayer, clock
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    check_tab,
    clear_layout,
    confirm,
    label,
    last_line,
    open_modal,
    page_layout,
    refills,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.image_utils import read_image
from taskfy.ui.utils.file_picker import pick_folder
from taskfy.ui.utils.outside import open_site
from taskfy.ui.utils.worker import run_in_background

COVER_SIZE = (96, 54)
KIND_NAMES = {
    "folder": "Seus vídeos",
    "youtube": "YouTube",
    "service": "Serviço oficial",
    "jellyfin": "Seu servidor",
}


class AnimePage(QWidget):
    """Anime from links, folders and the user's server, with what was already watched."""

    data_changed = Signal()

    def __init__(self, services, audio_controller=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.service = services.anime_service
        self.audio_controller = audio_controller
        self.series: AnimeSeries | None = None
        self.episode: AnimeEpisode | None = None
        self._finished = False
        self._covers: dict[int, QPixmap] = {}
        self._cover_pool = QThreadPool(self)
        self._cover_pool.setMaxThreadCount(3)
        self._build()

    def _build(self) -> None:
        self.mode_buttons = tab_bar(
            (("library", "Meus animes", "play"), ("official", "Onde assistir", "search")), self.show_view
        )
        root = page_layout(
            self,
            "Anime",
            *self.mode_buttons.values(),
            button("Escolher pasta", self.add_folder, "list"),
            button("Colar link", self.add_link, "plus", primary=True),
        )
        self.stack = QStackedWidget()
        self.views: dict[str, QWidget] = {}
        library, self.library_items = scroll_column()
        official, self.official_items = scroll_column()
        self.player = VideoPlayer(self.services)
        self.player.position_saved.connect(self._save_position)
        self.player.finished.connect(self._video_finished)
        self.player.back_requested.connect(lambda: self.show_view("series"))
        self.player.next_requested.connect(self.play_next)
        for key, view in (
            ("library", library),
            ("official", official),
            ("series", self._build_series()),
            ("player", self.player),
        ):
            self.views[key] = view
            self.stack.addWidget(view)
        root.addWidget(self.stack, 1)
        self.mode_buttons["library"].setChecked(True)

    def _build_series(self) -> QWidget:
        view = QWidget()
        self.series_title = ElidedLabel("", "SectionTitle")
        self.series_status = label("", "Muted", wrap=False)
        head = row(
            button("", lambda: self.show_view("library"), "left", tooltip="Voltar"),
            self.series_title,
            self.series_status,
        )
        head.setStretch(1, 1)
        self.continue_button = button("Continuar", self.continue_series, "play", primary=True)
        self.count_button = button("Quantidade de episódios", self.edit_count, "list")
        self.source_button = button("Abrir na internet", self.open_source, "right")
        actions = row(
            self.continue_button,
            self.source_button,
            self.count_button,
            1,
            button("", self.rename, "edit", tooltip="Mudar o título"),
            button("", self.confirm_remove, "delete", tooltip="Tirar da lista"),
        )
        self.series_notice = label("")
        scroll, self.episode_items = scroll_column()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(head)
        layout.addLayout(actions)
        layout.addWidget(self.series_notice)
        layout.addWidget(scroll, 1)
        return view

    # Views

    def current_view(self) -> str:
        return next(key for key, view in self.views.items() if view is self.stack.currentWidget())

    def show_view(self, key: str) -> None:
        if self.current_view() == "player" and key != "player":
            self.player.close_video()
            self.episode = None
        check_tab(self.mode_buttons, "official" if key == "official" else "library")
        self.stack.setCurrentWidget(self.views[key])
        self.refresh()

    def refresh(self) -> None:
        view = self.current_view()
        if view == "library":
            self._show_library()
        elif view == "official":
            self._show_official()
        elif view == "series":
            self._show_series()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.player.pause()
        super().hideEvent(event)

    @refills(lambda self: self.library_items)
    def _show_library(self) -> None:
        clear_layout(self.library_items)
        found = self.service.list_series()
        for series in found:
            self.library_items.addWidget(self._series_row(series))
        if not found:
            empty = EmptyState(
                "Nenhum anime ainda",
                "Cole o link de uma playlist do YouTube, de um serviço oficial ou do seu servidor Jellyfin, "
                "ou escolha uma pasta com vídeos.",
                "Ver onde assistir",
            )
            empty.action_requested.connect(lambda: self.show_view("official"))
            self.library_items.addWidget(empty)
        self.library_items.addStretch(1)

    def _series_row(self, series: AnimeSeries) -> QFrame:
        frame, layout = _row_frame()
        cover = QLabel()
        cover.setFixedSize(*COVER_SIZE)
        cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover.setPixmap(icon("play", "muted").pixmap(22, 22))
        self._load_cover(cover, series)
        layout.addWidget(cover)
        layout.addLayout(_texts(series.title, f"{KIND_NAMES[series.kind]}  ·  {_progress(series)}"), 1)
        layout.addWidget(button("Abrir", lambda: self.open_series(series.id), "right"))
        return frame

    def _load_cover(self, cover: QLabel, series: AnimeSeries) -> None:
        if series.id in self._covers:
            cover.setPixmap(self._covers[series.id])
            return
        if not series.cover_url:
            return
        ratio = self.devicePixelRatioF()

        def read() -> QImage:
            image = read_image(self.service.cover(series))
            if image.isNull():
                return image
            width, height = (round(side * ratio) for side in COVER_SIZE)
            return image.scaled(
                width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )

        def ready(image: QImage) -> None:
            if image.isNull():
                return
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(ratio)
            self._covers[series.id] = pixmap
            if isValid(cover):
                cover.setPixmap(pixmap)

        run_in_background(self, read, ready, pool=self._cover_pool)

    @refills(lambda self: self.official_items)
    def _show_official(self) -> None:
        clear_layout(self.official_items)
        if ready := self.service.missing_ready():
            self.official_items.addWidget(label("Prontos para adicionar", "SectionTitle"))
            self.official_items.addWidget(
                label("Séries grátis do Anime Sato, o canal oficial da Sato Company no YouTube.")
            )
        for name, url, text in ready:
            frame, layout = _row_frame()
            layout.addLayout(_texts(name, text), 1)
            add = button("Adicionar", lambda: None, "plus")
            add.clicked.connect(lambda _checked=False, u=url, b=add: self._add_ready(u, b))
            layout.addWidget(add)
            self.official_items.addWidget(frame)
        self.official_items.addWidget(label("Sites oficiais", "SectionTitle"))
        self.official_items.addWidget(
            label("Abrem no navegador, com a sua conta. Cole o link de uma série para marcar o que já viu.")
        )
        for name, url, text in OFFICIAL_SITES:
            frame, layout = _row_frame()
            layout.addLayout(_texts(name, text), 1)
            layout.addWidget(button("Abrir site", lambda u=url: self._browse(u), "right"))
            self.official_items.addWidget(frame)
        self.official_items.addStretch(1)

    # Adding

    def _add_ready(self, url: str, source: QPushButton) -> None:
        source.setEnabled(False)
        source.setText("Adicionando...")

        def failed(error: str) -> None:
            toast(self, last_line(error, "Não foi possível adicionar."))
            if isValid(source):
                source.setEnabled(True)
                source.setText("Adicionar")

        def added(found: list[AnimeSeries]) -> None:
            toast(self, f"Na sua lista: {found[0].title}")
            self.refresh()

        run_in_background(self, lambda: self.service.add(url), added, failed)

    def add_link(self) -> None:
        dialog = FormDialog(
            "Colar link",
            [
                Field("address", "Link", "", limit=2000, hint="YouTube, serviço oficial ou seu Jellyfin"),
                Field("username", "Usuário", "", hint="Só para o seu servidor Jellyfin"),
                Field("password", "Senha", "", hint="Só para o seu servidor Jellyfin"),
            ],
            "Adicionar",
        )
        dialog.inputs["password"].setEchoMode(dialog.inputs["password"].EchoMode.Password)
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)

        def submit() -> None:
            values = dialog.values()
            dialog.setEnabled(False)

            def added(found: list[AnimeSeries]) -> None:
                if isValid(overlay):
                    overlay.close()
                self._added(found)

            def failed(error: str) -> None:
                if isValid(dialog):
                    dialog.setEnabled(True)
                    dialog.notice.show_message(last_line(error, "Não foi possível adicionar."), timeout_ms=0)

            run_in_background(self, lambda: self.service.add(**values), added, failed)

        dialog.submitted.connect(submit)

    def add_folder(self) -> None:
        path = pick_folder(self, "Escolher pasta com vídeos", Path.home())
        if path:
            run_in_background(
                self,
                lambda: [self.service.add_folder(path)],
                self._added,
                lambda error: toast(self, last_line(error, "Não foi possível abrir a pasta.")),
            )

    def _added(self, found: list[AnimeSeries]) -> None:
        if len(found) == 1:
            self.open_series(found[0].id)
        else:
            self.show_view("library")
            toast(self, f"{len(found)} títulos na sua lista.")

    # Series

    def open_series(self, series_id: int) -> None:
        try:
            self.series = self.service.get(series_id)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.show_view("series")
        self._look_for_episodes(series_id)

    def _look_for_episodes(self, series_id: int) -> None:
        def still_open() -> bool:
            return self.current_view() == "series" and self.series is not None and self.series.id == series_id

        def failed(error: str) -> None:
            if still_open():
                self.series_notice.setText(last_line(error, "Não foi possível procurar episódios novos."))
                self.series_notice.show()

        run_in_background(
            self, lambda: self.service.refresh(series_id), lambda _none: still_open() and self._show_series(), failed
        )

    @refills(lambda self: self.episode_items)
    def _show_series(self) -> None:
        try:
            self.series = self.service.get(self.series.id)
        except TaskfyError:  # removed, or a backup was restored
            self.show_view("library")
            return
        series, episodes = self.series, self.service.episodes(self.series.id)
        self.series_title.setText(series.title)
        self.series_status.setText(_progress(series))
        self.continue_button.setEnabled(series.watched_count < len(episodes))
        self.continue_button.setText("Continuar" if series.watched_count else "Assistir")
        self.count_button.setVisible(series.kind == "service")
        self.source_button.setVisible(bool(self.service.source_page(series)))
        notice = ""
        if series.kind == "service":
            notice = "Os episódios abrem no site oficial. Informe quantos são para marcar cada um que você já viu."
        elif series.kind == "youtube" and len(episodes) >= FEED_LIMIT:
            notice = (
                "O YouTube informa só parte das playlists longas. Se faltar algum episódio, abra a playlist "
                "na internet."
            )
        self.series_notice.setText(notice)
        self.series_notice.setVisible(bool(notice))
        clear_layout(self.episode_items)
        for episode in episodes:
            self.episode_items.addWidget(self._episode_row(episode))
        if not episodes:
            self.episode_items.addWidget(label("Procurando episódios..."))
        self.episode_items.addStretch(1)

    def _episode_row(self, episode: AnimeEpisode) -> QFrame:
        frame, layout = _row_frame()
        if episode.watched_at:
            status = "Visto"
        elif episode.position_ms:
            status = f"Parou em {clock(episode.position_ms)}"
        else:
            status = "Não visto"
        layout.addLayout(_texts(episode.title, status), 1)
        layout.addWidget(button("Assistir", lambda: self.play(episode.id), "play"))
        watched = bool(episode.watched_at)
        layout.addWidget(
            button(
                "",
                lambda: self._set_watched(episode.id, not watched),
                "restore" if watched else "check",
                tooltip="Marcar como não visto" if watched else "Marcar como visto",
            )
        )
        return frame

    def _set_watched(self, episode_id: int, watched: bool) -> None:
        self.service.set_watched(episode_id, watched)
        if self.current_view() == "series":
            self._show_series()

    def edit_count(self) -> None:
        def save(values: dict) -> None:
            self.service.set_episode_count(self.series.id, values["count"])
            self._show_series()

        count = Field("count", "Episódios", max(1, self.series.episode_count), "number", limit=2000)
        open_form(self, "Quantidade de episódios", [count], save)

    def rename(self) -> None:
        def save(values: dict) -> None:
            self.service.rename(self.series.id, values["title"])
            self._show_series()

        open_form(self, "Mudar o título", [Field("title", "Título", self.series.title)], save)

    def confirm_remove(self) -> None:
        series = self.series

        def remove() -> None:
            self.service.remove(series.id)
            self.show_view("library")
            toast(self, "Tirado da lista.")

        confirm(
            self,
            "Tirar da lista?",
            f"{series.title}\n\nA marcação do que você já viu é apagada. Os arquivos de vídeo não mudam.",
            "Tirar da lista",
            remove,
        )

    def open_source(self) -> None:
        self._browse(self.service.source_page(self.series))

    # Watching

    def continue_series(self) -> None:
        if episode := self.service.next_episode(self.series.id):
            self.play(episode.id)

    def play_next(self) -> None:
        if self.episode and (episode := self.service.next_episode(self.series.id, self.episode.id)):
            self.play(episode.id)

    def play(self, episode_id: int) -> None:
        try:
            target = self.service.target(episode_id)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        if self.audio_controller:
            self.audio_controller.pause()
        if not target.in_app:
            self._browse(target.address)
            self.window().toast(
                "Aberto no navegador.", "Marcar como visto", lambda: self._set_watched(episode_id, True)
            )
            return
        # The position of the video that is open is saved before it changes.
        self.player.close_video()
        self.episode = next(item for item in self.service.episodes(self.series.id) if item.id == episode_id)
        self._finished = False
        self.stack.setCurrentWidget(self.player)
        self.player.open(
            f"{self.series.title}: {self.episode.title}",
            target.address,
            self.episode.position_ms,
            has_next=self.service.next_episode(self.series.id, episode_id) is not None,
        )

    def _save_position(self, position: int, duration: int) -> None:
        if not self.episode or self._finished:
            return
        # An episode seen again stays as watched, and the mark does not lose the place of the credits.
        if self.episode.watched_at and position < duration * WATCHED_AT:
            return
        self.service.save_position(self.episode.id, position, duration)

    def _video_finished(self) -> None:
        if not self.episode:
            return
        self.service.set_watched(self.episode.id, True)
        self._finished = True
        if self.service.next_episode(self.series.id, self.episode.id):
            self.play_next()
        else:
            self.show_view("series")

    def _browse(self, url: str) -> None:
        open_site(url)


def _progress(series: AnimeSeries) -> str:
    if not series.episode_count:
        return "Abra para ver os episódios"
    return f"{series.watched_count} de {series.episode_count} vistos"


def _texts(title: str, text: str) -> QVBoxLayout:
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(ElidedLabel(title, "TaskTitle"))
    texts.addWidget(ElidedLabel(text, "Muted"))
    return texts


def _row_frame() -> tuple[QFrame, QHBoxLayout]:
    frame = QFrame()
    frame.setObjectName("TaskCard")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(12, 7, 10, 7)
    layout.setSpacing(12)
    return frame, layout
