from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QComboBox, QSlider, QVBoxLayout, QWidget

from taskfy.ui.components.widgets import ElidedLabel, button, label, row
from taskfy.ui.icons.icon_loader import icon

VOLUME = "anime.volume"
STEP_MS = 10_000
SAVE_EVERY_MS = 10_000


class VideoPlayer(QWidget):
    """Plays one video: a file, or the address of the user's own server."""

    position_saved = Signal(int, int)  # position and duration, in milliseconds
    finished = Signal()
    back_requested = Signal()
    next_requested = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.settings = services.settings_service
        self._start_at = 0
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.mediaStatusChanged.connect(self._status_changed)
        self.player.playbackStateChanged.connect(self._state_changed)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(lambda length: self.seek.setRange(0, length))
        self.player.tracksChanged.connect(self._list_tracks)
        self.player.activeTracksChanged.connect(self._show_active_tracks)
        self.player.errorOccurred.connect(self._failed)
        self._saver = QTimer(self)
        self._saver.setInterval(SAVE_EVERY_MS)
        self._saver.timeout.connect(self._save)
        self._build()

    def _build(self) -> None:
        self.title = ElidedLabel("", "SectionTitle")
        back = button("", self.back_requested.emit, "left", tooltip="Voltar aos episódios")
        head = row(back, self.title)
        head.setStretch(1, 1)
        self.video = QVideoWidget()
        self.video.setMinimumHeight(220)
        self.video.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.video.setAccessibleName("Vídeo")
        self.video.installEventFilter(self)
        self.player.setVideoOutput(self.video)
        self.notice = label("", "Muted")
        self.notice.hide()
        self.play = button("", self.toggle, "play", tooltip="Reproduzir ou pausar (espaço)")
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setAccessibleName("Posição do vídeo")
        self.seek.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.time = label("0:00 / 0:00", "Muted", wrap=False)
        self.audio_tracks = QComboBox()
        self.audio_tracks.setAccessibleName("Áudio")
        self.audio_tracks.activated.connect(lambda index: self.player.setActiveAudioTrack(index))
        self.subtitles = QComboBox()
        self.subtitles.setAccessibleName("Legenda")
        # The first option turns the subtitles off, which is track -1.
        self.subtitles.activated.connect(lambda index: self.player.setActiveSubtitleTrack(index - 1))
        for box in (self.audio_tracks, self.subtitles):
            box.setMinimumWidth(190)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setFixedWidth(90)
        self.volume.setRange(0, 100)
        self.volume.setAccessibleName("Volume")
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.valueChanged.connect(lambda value: self.audio.setVolume(value / 100))
        self.volume.setValue(int(self.settings.get(VOLUME) or 80))
        self.volume.sliderReleased.connect(lambda: self.settings.set(VOLUME, str(self.volume.value())))
        self.next = button("Próximo", self.next_requested.emit, "next")
        controls = row(self.play, self.seek, self.time)
        controls.setStretch(1, 1)
        options = row(
            self.audio_tracks,
            self.subtitles,
            1,
            self.volume,
            self.next,
            button("Tela cheia", self.toggle_full_screen, "image", tooltip="Tela cheia (F)"),
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(head)
        layout.addWidget(self.video, 1)
        layout.addWidget(self.notice)
        layout.addLayout(controls)
        layout.addLayout(options)

    # Control

    def open(self, title: str, address: str, position_ms: int, *, has_next: bool) -> None:
        self.close_video()
        self.title.setText(title)
        self.next.setEnabled(has_next)
        self._start_at = position_ms
        url = QUrl(address) if address.startswith(("http://", "https://")) else QUrl.fromLocalFile(address)
        self.player.setSource(url)
        self.player.play()
        self.video.setFocus()

    def close_video(self) -> None:
        self._save()
        self._saver.stop()
        self.video.setFullScreen(False)
        self.player.stop()
        self.player.setSource(QUrl())
        self.notice.hide()

    def pause(self) -> None:
        self.player.pause()

    def toggle(self) -> None:
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def toggle_full_screen(self) -> None:
        self.video.setFullScreen(not self.video.isFullScreen())
        self.video.setFocus()

    def _skip(self, step: int) -> None:
        self.player.setPosition(max(0, min(self.player.position() + step, self.player.duration())))

    def _save(self) -> None:
        # Before the start position is reached, the position is not the one of the user.
        if not self._start_at and self.player.duration() > 0 and self.player.position() > 0:
            self.position_saved.emit(self.player.position(), self.player.duration())

    # Answers of the player

    def _status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        loaded = (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia)
        if status in loaded and self._start_at:
            start, self._start_at = self._start_at, 0
            self.player.setPosition(start)
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.finished.emit()

    def _state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play.setIcon(icon("pause" if playing else "play"))
        if playing:
            self._saver.start()
        else:
            self._saver.stop()
            if state == QMediaPlayer.PlaybackState.PausedState:
                self._save()

    def _position_changed(self, position: int) -> None:
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self.time.setText(f"{clock(position)} / {clock(self.player.duration())}")

    def _list_tracks(self) -> None:
        self._fill(self.audio_tracks, "Áudio", self.player.audioTracks())
        self._fill(self.subtitles, "Legenda", self.player.subtitleTracks())
        self.subtitles.insertItem(0, "Sem legenda")
        self._show_active_tracks()
        self.audio_tracks.setVisible(self.audio_tracks.count() > 1)
        self.subtitles.setVisible(self.subtitles.count() > 1)

    def _show_active_tracks(self) -> None:
        self.audio_tracks.setCurrentIndex(self.player.activeAudioTrack())
        self.subtitles.setCurrentIndex(self.player.activeSubtitleTrack() + 1)

    @staticmethod
    def _fill(box: QComboBox, name: str, tracks: list[QMediaMetaData]) -> None:
        box.clear()
        for number, track in enumerate(tracks, 1):
            parts = [
                track.stringValue(key) for key in (QMediaMetaData.Key.Language, QMediaMetaData.Key.Title)
            ]
            box.addItem(f"{name}: {' · '.join(part for part in parts if part) or number}")

    def _failed(self, _error, message: str) -> None:
        self.video.setFullScreen(False)
        self.notice.setText(f"Não foi possível tocar este vídeo. {message}".strip())
        self.notice.show()

    # Mouse and keyboard over the video

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonDblClick:
            self.toggle_full_screen()
            return True
        if event.type() == QEvent.Type.KeyPress and self._key(event.key()):
            return True
        return super().eventFilter(watched, event)

    def _key(self, key: int) -> bool:
        if key == Qt.Key.Key_Space:
            self.toggle()
        elif key == Qt.Key.Key_Left:
            self._skip(-STEP_MS)
        elif key == Qt.Key.Key_Right:
            self._skip(STEP_MS)
        elif key == Qt.Key.Key_F or key == Qt.Key.Key_Escape and self.video.isFullScreen():
            self.toggle_full_screen()
        else:
            return False
        return True


def clock(milliseconds: int) -> str:
    seconds = max(0, milliseconds) // 1000
    hours, minutes = seconds // 3600, seconds // 60 % 60
    return f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes}:{seconds % 60:02}"
