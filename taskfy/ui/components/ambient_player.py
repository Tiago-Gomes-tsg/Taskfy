from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from taskfy.ui.audio_controller import AudioController
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_audio_files


class AmbientPlayer(QFrame):
    def __init__(self, services, *, controller: AudioController | None = None, extended: bool = False, parent=None):
        super().__init__(parent)
        self.services = services
        self.controller = controller or AudioController(services, self)
        self.extended = extended
        self.setObjectName("AmbientPlayer")
        self._build()
        self._connect_controller()
        self._sync_state()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(7)

        title = QLabel("Ambiente")
        title.setObjectName("PlayerTitle")
        root.addWidget(title)

        self.track_label = QLabel("Adicione musicas locais")
        self.track_label.setObjectName("Muted")
        self.track_label.setWordWrap(True)
        root.addWidget(self.track_label)

        controls = QHBoxLayout()
        self.prev_button = QPushButton("")
        self.prev_button.setObjectName("IconButton")
        self.prev_button.setToolTip("Musica anterior")
        self.prev_button.setIcon(icon("previous"))
        self.prev_button.clicked.connect(self.previous_track)

        self.play_button = QPushButton("")
        self.play_button.setObjectName("IconButton")
        self.play_button.setToolTip("Reproduzir/Pausar")
        self.play_button.setIcon(icon("play"))
        self.play_button.clicked.connect(self.toggle)

        self.next_button = QPushButton("")
        self.next_button.setObjectName("IconButton")
        self.next_button.setToolTip("Proxima musica")
        self.next_button.setIcon(icon("next"))
        self.next_button.clicked.connect(self.next_track)

        self.add_button = QPushButton("")
        self.add_button.setObjectName("IconButton")
        self.add_button.setToolTip("Adicionar musicas")
        self.add_button.setIcon(icon("upload"))
        self.add_button.clicked.connect(self.add_tracks)

        for button in (self.prev_button, self.play_button, self.next_button, self.add_button):
            controls.addWidget(button)
        root.addLayout(controls)

        if self.extended:
            self.progress = QSlider()
            self.progress.setOrientation(Qt.Orientation.Horizontal)
            self.progress.setRange(0, 0)
            self.progress.sliderMoved.connect(self.seek)
            self.time_label = QLabel("00:00 / 00:00")
            self.time_label.setObjectName("Muted")
            mode_row = QHBoxLayout()
            self.shuffle_enabled = QCheckBox("Shuffle")
            self.shuffle_enabled.setChecked(self.services.settings_service.get_bool("audio.shuffle", False))
            self.shuffle_enabled.stateChanged.connect(
                lambda _state: self.services.settings_service.set_bool(
                    "audio.shuffle", self.shuffle_enabled.isChecked()
                )
            )
            self.loop_current = QCheckBox("Loop musica")
            self.loop_current.setChecked(self.services.settings_service.get_bool("audio.loop_current", False))
            self.loop_current.stateChanged.connect(
                lambda _state: self.services.settings_service.set_bool(
                    "audio.loop_current", self.loop_current.isChecked()
                )
            )
            self.loop_playlist = QCheckBox("Loop playlist")
            self.loop_playlist.setChecked(self.services.settings_service.get_bool("audio.loop_playlist", True))
            self.loop_playlist.stateChanged.connect(
                lambda _state: self.services.settings_service.set_bool(
                    "audio.loop_playlist", self.loop_playlist.isChecked()
                )
            )
            for widget in (self.shuffle_enabled, self.loop_current, self.loop_playlist):
                mode_row.addWidget(widget)
            root.addWidget(self.progress)
            root.addWidget(self.time_label)
            root.addLayout(mode_row)

        self.volume = QSlider()
        self.volume.setOrientation(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(self.services.settings_service.get("audio.volume", "45") or 45))
        self.volume.valueChanged.connect(self.set_volume)
        root.addWidget(self.volume)

    def _connect_controller(self) -> None:
        self.controller.track_changed.connect(self._track_changed)
        self.controller.playback_changed.connect(self._playback_changed)
        self.controller.position_changed.connect(self._position_changed)
        self.controller.playlist_changed.connect(self._sync_state)
        self.controller.volume_changed.connect(self._volume_changed)
        self.controller.unavailable.connect(self.track_label.setText)

    def toggle(self) -> None:
        if not self.controller.playlist:
            self.add_tracks()
            return
        self.toggle_playback()

    def toggle_playback(self) -> bool:
        playing = self.controller.toggle_playback()
        self._playback_changed(playing)
        return playing

    def is_playing(self) -> bool:
        return self.controller.is_playing()

    def add_tracks(self) -> None:
        paths = pick_audio_files(self)
        if not paths:
            return
        accepted, rejected = self.controller.add_tracks(paths)
        if not accepted:
            self.track_label.setText("Nenhum arquivo de audio novo foi adicionado.")
            return
        suffix = f" {rejected} arquivo(s) ignorado(s)." if rejected else ""
        self.track_label.setText(f"{accepted} musica(s) adicionada(s).{suffix}")
        self._sync_state()

    def next_track(self) -> None:
        self.controller.next_track()

    def previous_track(self) -> None:
        self.controller.previous_track()

    def set_volume(self, value: int) -> None:
        self.controller.set_volume(value)

    def seek(self, value: int) -> None:
        self.controller.seek(value)

    def playlist_labels(self) -> list[str]:
        return self.controller.playlist_labels()

    def _track_changed(self, label: str) -> None:
        self.track_label.setText(label)

    def _playback_changed(self, playing: bool) -> None:
        self.play_button.setIcon(icon("pause" if playing else "play"))

    def _position_changed(self, position: int, duration: int) -> None:
        if not self.extended:
            return
        self.progress.blockSignals(True)
        self.progress.setRange(0, max(0, duration))
        self.progress.setValue(position)
        self.progress.blockSignals(False)
        self.time_label.setText(f"{self._format_ms(position)} / {self._format_ms(duration)}")

    def _sync_state(self) -> None:
        has_tracks = bool(self.controller.playlist) and self.controller.available()
        self.prev_button.setEnabled(has_tracks)
        self.next_button.setEnabled(has_tracks)
        self.play_button.setEnabled(self.controller.available())
        self.track_label.setText(self.controller.current_label())
        self._playback_changed(self.controller.is_playing())
        self._volume_changed(int(self.services.settings_service.get("audio.volume", "45") or 45))

    def _volume_changed(self, value: int) -> None:
        self.volume.blockSignals(True)
        self.volume.setValue(value)
        self.volume.blockSignals(False)

    def _format_ms(self, value: int) -> str:
        seconds = max(0, int(value / 1000))
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"
