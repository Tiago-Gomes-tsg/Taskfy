from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QComboBox, QLineEdit, QSlider, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.services.spotify_service import LIKED, PERIODS, Item, Playing
from taskfy.integrations.spotify import REDIRECT
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.picture_list import Entry, PictureList
from taskfy.ui.components.seek_slider import SeekSlider
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    confirm,
    label,
    last_line,
    page_layout,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import run_in_background

DASHBOARD = "https://developer.spotify.com/dashboard"
POLL_MS = 5000
STEPS = (
    ("1. Entre no site do Spotify para desenvolvedores", "Use a sua conta normal, a mesma do Premium. É grátis."),
    ("2. Escolha Create app", "Em nome e descrição, escreva Taskfy. O site fica vazio."),
    ("3. Em Redirect URIs, cole o endereço abaixo e escolha Add", REDIRECT),
    ("4. Marque Web API, aceite os termos e salve", "Os termos são entre você e o Spotify."),
    ("5. Copie o Client ID e volte para cá", "O Client secret não é necessário. Não copie nem mostre a ninguém."),
)


class SpotifyPage(QWidget):
    """The person's Spotify: plays in their own program, so it counts in their account."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.spotify_service
        self.now: Playing | None = None
        self.items: list[Item] = []
        self.context = ""
        self.view = "search"
        self._request = 0
        self._polling = False
        self._cancelled = False
        self.tabs = tab_bar(
            (
                ("search", "Procurar", "search"),
                ("playlists", "Playlists", "list"),
                ("top", "Mais ouvidas", "star"),
                ("recent", "Histórico", "timer"),
            ),
            self.set_view,
        )
        self.leave_button = button("Desconectar", self.confirm_leave)
        root = page_layout(self, "Spotify", *self.tabs.values(), self.leave_button)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_steps())
        self.stack.addWidget(self._build_music())
        root.addWidget(self.stack, 1)
        self.poll = QTimer(self)
        self.poll.setInterval(POLL_MS)
        self.poll.timeout.connect(self.read_player)
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._advance)

    # Connecting

    def _build_steps(self) -> QWidget:
        area, column = scroll_column()
        frame, layout = card("Conectar a sua conta")
        layout.addWidget(
            label(
                "A música toca no programa do Spotify deste computador e conta na sua conta normalmente. "
                "O cadastro abaixo é feito uma vez, no site deles, e pede conta Premium."
            )
        )
        for title, detail in STEPS:
            layout.addSpacing(4)
            layout.addWidget(label(title, "TaskTitle"))
            layout.addWidget(label(detail))
        layout.addSpacing(8)
        self.connect_button = button("Conectar", self.ask_connect, "check", primary=True)
        layout.addLayout(
            row(
                button("Abrir o site", lambda: _browse(DASHBOARD), "right"),
                button("Copiar endereço", self.copy_address, "copy"),
                self.connect_button,
                1,
            )
        )
        self.connect_status = label("")
        layout.addWidget(self.connect_status)
        column.addWidget(frame)
        column.addStretch(1)
        return area

    def copy_address(self) -> None:
        QGuiApplication.clipboard().setText(REDIRECT)
        toast(self, "Endereço copiado.")

    def ask_connect(self) -> None:
        if self.connect_button.text() == "Cancelar":
            self._cancelled = True
            return
        open_form(
            self,
            "Conectar ao Spotify",
            [Field("client_id", "Client ID", self.service.client_id(), limit=64, hint="32 letras e números")],
            lambda values: self.connect_account(values["client_id"]),
            "Conectar",
        )

    def connect_account(self, client_id: str) -> None:
        self._cancelled = False
        self.connect_button.setText("Cancelar")
        self.connect_status.setText("Aceite o acesso na página que abriu no navegador.")

        def finish(message: str) -> None:
            self.connect_button.setText("Conectar")
            self.connect_status.setText(message)

        def done(_result: object) -> None:
            finish("")
            toast(self, "Spotify conectado.")
            self.refresh()

        run_in_background(
            self,
            lambda: self.service.connect(client_id, lambda: self._cancelled),
            done,
            lambda error: finish(last_line(error, "A conexão não foi concluída.")),
        )

    def confirm_leave(self) -> None:
        def leave() -> None:
            self.service.disconnect()
            self.now, self.items = None, []
            self.refresh()

        confirm(
            self,
            "Desconectar o Spotify?",
            "O Taskfy apaga o acesso guardado neste computador. Para tirar também do lado do Spotify, "
            "remova o Taskfy em Aplicativos, na página da sua conta.",
            "Desconectar",
            leave,
        )

    # Music

    def _build_music(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Música, artista ou álbum")
        self.search.setAccessibleName("Procurar no Spotify")
        self.search.returnPressed.connect(self.load)
        self.back_button = button("", lambda: self.set_view("playlists"), "left", tooltip="Voltar às playlists")
        self.heading = ElidedLabel("", "SectionTitle")
        self.kind = QComboBox()
        self.kind.setAccessibleName("Ranking")
        self.kind.addItem("Músicas", "tracks")
        self.kind.addItem("Artistas", "artists")
        self.period = QComboBox()
        self.period.setAccessibleName("Período")
        for key, text in PERIODS.items():
            self.period.addItem(text, key)
        for choice in (self.kind, self.period):
            choice.currentIndexChanged.connect(lambda _index: self.load())
        filters = row(self.back_button, self.heading, self.search, self.kind, self.period)
        filters.setStretch(1, 1)
        filters.setStretch(2, 3)
        layout.addLayout(filters)
        self.list = PictureList("Spotify", QSize(44, 44), grid=False, placeholder="music")
        self.list.itemActivated.connect(lambda _item: self.play_chosen())
        self.list.currentItemChanged.connect(lambda *_items: self._show_buttons())
        layout.addWidget(self.list, 1)
        self.empty = EmptyState("", "")
        self.empty_title, self.empty_text = self.empty.title, self.empty.description
        layout.addWidget(self.empty, 1)
        self.play_button = button("Tocar", self.play_chosen, "play", primary=True)
        self.queue_button = button("Pôr na fila", self.queue_chosen, "plus")
        self.open_button = button("Abrir no Spotify", self.open_chosen, "right")
        layout.addLayout(row(self.play_button, self.queue_button, self.open_button, 1, label("Dados do Spotify", wrap=False)))
        layout.addWidget(self._build_player())
        return view

    def _build_player(self) -> QWidget:
        frame, layout = card()
        self.title, self.artist = ElidedLabel("", "TaskTitle"), ElidedLabel("", "Muted")
        self.like_button = button("", self.toggle_like, "heart", tooltip="Curtir")
        self.shuffle_button = button("Aleatório", self.toggle_shuffle)
        self.shuffle_button.setCheckable(True)
        self.toggle_button = button("", self.toggle, "play", tooltip="Tocar")
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(self.title)
        names.addWidget(self.artist)
        head = row(
            names,
            self.like_button,
            button("", lambda: self.act(self.service.previous), "previous", tooltip="Anterior"),
            self.toggle_button,
            button("", lambda: self.act(self.service.next), "next", tooltip="Próxima"),
            self.shuffle_button,
        )
        head.setStretch(0, 1)
        layout.addLayout(head)
        self.elapsed, self.total = label("0:00", wrap=False), label("0:00", wrap=False)
        self.seek = SeekSlider()
        self.seek.setAccessibleName("Posição da música")
        self.seek.seek_requested.connect(lambda value: self._later("seek", value))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(90)
        self.volume.setAccessibleName("Volume do Spotify")
        self.volume.setToolTip("Volume do Spotify")
        self.volume.actionTriggered.connect(lambda _action: self._later("volume", self.volume.sliderPosition()))
        self.device = QComboBox()
        self.device.setAccessibleName("Onde toca")
        self.device.setToolTip("Onde toca")
        self.device.setMinimumWidth(110)
        self.device.setMaximumWidth(170)
        self.device.activated.connect(lambda _index: self.move())
        line = row(self.elapsed, self.seek, self.total, self.volume, self.device)
        line.setStretch(1, 1)
        layout.addLayout(line)
        # Dragging sends many values, and only the last one matters.
        self._wanted: dict[str, int] = {}
        self._send = QTimer(self)
        self._send.setSingleShot(True)
        self._send.setInterval(250)
        self._send.timeout.connect(self._send_wanted)
        self._liked_uri, self._liked = "", False
        return frame

    def refresh(self) -> None:
        connected = self.service.connected()
        self.stack.setCurrentIndex(int(connected))
        self.leave_button.setVisible(connected)
        for tab in self.tabs.values():
            tab.setVisible(connected)
        if connected:
            self.set_view(self.view)
            self._show_player()
            self.read_player()
            self.read_devices()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.poll.start()
        self.clock.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.poll.stop()
        self.clock.stop()

    # Lists

    def set_view(self, view: str) -> None:
        self.view = view
        self.context = ""
        check_tab(self.tabs, view)
        self.load()

    def load(self) -> None:
        view, service, context = self.view, self.service, self.context
        self.search.setVisible(view == "search")
        self.heading.setVisible(view != "search")
        self.kind.setVisible(view == "top")
        self.period.setVisible(view == "top")
        self.back_button.setVisible(view == "playlists" and bool(context))
        if view == "search":
            text = self.search.text()
            read, nothing = lambda: service.search(text), "Escreva o que quer ouvir e aperte Enter."
        elif view == "top":
            kind, period = self.kind.currentData(), self.period.currentData()
            read, nothing = lambda: service.top(kind, period), "O Spotify ainda não tem um ranking para este período."
            self.heading.setText("Ranking calculado pelo Spotify")
        elif view == "recent":
            read, nothing = service.recent, "O que você ouvir aparece aqui."
            self.heading.setText("Últimas 50 músicas")
        elif context:
            read, nothing = lambda: service.tracks(context), "Esta playlist está vazia ou o Spotify não deixa ler."
        else:
            read, nothing = self._read_playlists, "Você ainda não tem playlists."
            self.heading.setText("Suas playlists")
        self._request += 1
        request = self._request
        self._show_items([], "Buscando no Spotify...")

        def ready(items: object) -> None:
            if request == self._request:
                self._show_items(items, nothing)

        def failed(error: str) -> None:
            if request == self._request:
                self._show_items([], last_line(error, "O Spotify não respondeu."))
                self._check_connection()

        run_in_background(self, read, ready, failed)

    def _read_playlists(self) -> list[Item]:
        return [Item(LIKED, "Músicas curtidas", "", "", "https://open.spotify.com/collection/tracks"), *self.service.playlists()]

    def _show_items(self, items: list[Item], nothing: str) -> None:
        self.items = items
        ranked = self.view == "top"
        self.list.set_entries(
            Entry(str(index), _line(item, index + 1 if ranked else 0), item.cover or None)
            for index, item in enumerate(items)
        )
        self.list.setVisible(bool(items))
        self.empty.setVisible(not items)
        self.empty_title.setText("" if items else "Spotify")
        self.empty_text.setText(nothing)
        self._show_buttons()

    def chosen(self) -> Item | None:
        index = self.list.currentRow()
        return self.items[index] if 0 <= index < len(self.items) else None

    def _show_buttons(self) -> None:
        item = self.chosen()
        playlist = bool(item) and self._is_playlist(item)
        self.play_button.setText("Ver músicas" if playlist else "Tocar")
        self.play_button.setEnabled(bool(item))
        self.queue_button.setEnabled(bool(item) and ":track:" in item.uri)
        self.open_button.setEnabled(bool(item) and bool(item.link))

    def _is_playlist(self, item: Item) -> bool:
        return self.view == "playlists" and not self.context

    def play_chosen(self) -> None:
        if not (item := self.chosen()):
            return
        if self._is_playlist(item):
            self.context = item.uri
            self.heading.setText(item.title)
            self.load()
        elif ":artist:" in item.uri:
            self.act(lambda: self.service.play(context=item.uri))
        elif self.context and self.context != LIKED:
            context = self.context
            self.act(lambda: self.service.play(context=context, start=item.uri))
        else:
            # The rest of the list goes on after the chosen one.
            uris = [other.uri for other in self.items[self.list.currentRow() :]]
            self.act(lambda: self.service.play(uris))

    def queue_chosen(self) -> None:
        if item := self.chosen():
            self.act(lambda: self.service.add_to_queue(item.uri), f"Na fila: {item.title}")

    def open_chosen(self) -> None:
        if item := self.chosen():
            _browse(item.link)

    # Player

    def act(self, work: Callable[[], object], message: str = "") -> None:
        def done(_result: object) -> None:
            if message:
                toast(self, message)
            QTimer.singleShot(400, self, self.read_player)  # Spotify takes a moment to tell the new state.

        def failed(error: str) -> None:
            toast(self, last_line(error, "O Spotify não respondeu."))
            self._check_connection()

        run_in_background(self, work, done, failed)

    def _check_connection(self) -> None:
        if not self.service.connected() and self.stack.currentIndex():
            self.refresh()
            self.connect_status.setText("O acesso ao Spotify venceu ou foi retirado. Conecte de novo.")

    def read_player(self) -> None:
        if self._polling or not self.service.connected():
            return
        self._polling = True

        def ready(now: object) -> None:
            self._polling = False
            self.now = now
            self._show_player()

        def failed(_error: str) -> None:
            self._polling = False
            self._check_connection()

        run_in_background(self, self.service.playing, ready, failed)

    def read_devices(self) -> None:
        def ready(devices: object) -> None:
            self.device.clear()
            for key, name in devices:
                self.device.addItem(name, key)
            self._show_device()

        run_in_background(self, self.service.devices, ready)

    def _show_device(self) -> None:
        if self.now and self.now.device_id:
            if self.device.findData(self.now.device_id) < 0:
                self.device.addItem(self.now.device, self.now.device_id)
            self.device.setCurrentIndex(self.device.findData(self.now.device_id))
        self.device.setEnabled(self.device.count() > 0)

    def _show_player(self) -> None:
        now = self.now
        item = now.item if now else None
        self.title.setText(item.title if item else "Nada tocando")
        self.artist.setText(item.detail if item else "Aperte tocar para continuar de onde parou.")
        playing = bool(now and now.playing)
        self.toggle_button.setIcon(icon("pause" if playing else "play"))
        self.toggle_button.setToolTip("Pausar" if playing else "Tocar")
        self.toggle_button.setAccessibleName(self.toggle_button.toolTip())
        self.shuffle_button.setChecked(bool(now and now.shuffle))
        self.like_button.setEnabled(bool(item))
        self.seek.setEnabled(bool(item))
        self.volume.setEnabled(bool(now) and now.volume is not None)
        if not self._wanted and not self.seek.isSliderDown():
            self.seek.setRange(0, item.duration if item else 0)
            self.seek.setValue(now.position if now else 0)
        if now and now.volume is not None and "volume" not in self._wanted and not self.volume.isSliderDown():
            self.volume.setValue(now.volume)
        self.total.setText(_clock(item.duration if item else 0))
        self.elapsed.setText(_clock(self.seek.value()))
        self._show_device()
        self._read_like(item.uri if item else "")

    def _advance(self) -> None:
        if self.now and self.now.playing and not self.seek.isSliderDown() and "seek" not in self._wanted:
            self.seek.setValue(min(self.seek.maximum(), self.seek.value() + 1000))
            self.elapsed.setText(_clock(self.seek.value()))

    def toggle(self) -> None:
        self.act(self.service.pause if self.now and self.now.playing else self.service.play)

    def toggle_shuffle(self) -> None:
        wanted = self.shuffle_button.isChecked()
        self.act(lambda: self.service.set_shuffle(wanted))

    def move(self) -> None:
        key = self.device.currentData()
        self.act(lambda: self.service.move_to(key))

    def _later(self, name: str, value: int) -> None:
        self._wanted[name] = value
        self._send.start()

    def _send_wanted(self) -> None:
        wanted, self._wanted = self._wanted, {}
        if "seek" in wanted:
            self.act(lambda: self.service.seek(wanted["seek"]))
        if "volume" in wanted:
            self.act(lambda: self.service.set_volume(wanted["volume"]))

    def _read_like(self, uri: str) -> None:
        if uri == self._liked_uri:
            return
        self._liked_uri = uri
        self._show_like(False)
        if uri:
            run_in_background(
                self,
                lambda: self.service.is_liked(uri),
                lambda liked: self._show_like(bool(liked)) if uri == self._liked_uri else None,
            )

    def _show_like(self, liked: bool) -> None:
        self._liked = liked
        self.like_button.setIcon(icon("heart_full", "primary") if liked else icon("heart"))
        self.like_button.setToolTip("Tirar das curtidas" if liked else "Curtir")
        self.like_button.setAccessibleName(self.like_button.toolTip())

    def toggle_like(self) -> None:
        uri, liked = self._liked_uri, not self._liked
        if uri:
            self._show_like(liked)
            self.act(lambda: self.service.set_liked(uri, liked))




def _browse(address: str) -> None:
    QDesktopServices.openUrl(QUrl(address))


def _clock(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    return f"{minutes}:{seconds:02d}"


def _line(item: Item, place: int) -> str:
    text = f"{place}. {item.title}" if place else item.title
    if item.detail:
        text += f"\n{item.detail}"
    if item.played_at:
        with suppress(ValueError):
            text += f" · {datetime.fromisoformat(item.played_at).astimezone():%d/%m, %H:%M}"
    return text
