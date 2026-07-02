from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import ALLOWED_AUDIO_EXTENSIONS, validate_existing_file
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_audio_files


class AmbientPlayer(QFrame):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.setObjectName("AmbientPlayer")
        self.playlist: list[Path] = self._load_playlist()
        self.index = int(self.services.settings_service.get("audio.index", "0") or 0)
        self.player = None
        self.audio_output = None
        self._build()
        self._init_player()
        self._sync_state()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(7)

        title = QLabel("Ambiente")
        title.setObjectName("PlayerTitle")
        root.addWidget(title)

        self.track_label = QLabel("Adicione músicas locais")
        self.track_label.setObjectName("Muted")
        self.track_label.setWordWrap(True)
        root.addWidget(self.track_label)

        controls = QHBoxLayout()
        self.prev_button = QPushButton("")
        self.prev_button.setObjectName("IconButton")
        self.prev_button.setToolTip("Música anterior")
        self.prev_button.setIcon(icon("previous"))
        self.prev_button.clicked.connect(self.previous_track)

        self.play_button = QPushButton("")
        self.play_button.setObjectName("IconButton")
        self.play_button.setToolTip("Reproduzir/Pausar")
        self.play_button.setIcon(icon("play"))
        self.play_button.clicked.connect(self.toggle)

        self.next_button = QPushButton("")
        self.next_button.setObjectName("IconButton")
        self.next_button.setToolTip("Próxima música")
        self.next_button.setIcon(icon("next"))
        self.next_button.clicked.connect(self.next_track)

        self.add_button = QPushButton("")
        self.add_button.setObjectName("IconButton")
        self.add_button.setToolTip("Adicionar músicas")
        self.add_button.setIcon(icon("upload"))
        self.add_button.clicked.connect(self.add_tracks)

        for button in (self.prev_button, self.play_button, self.next_button, self.add_button):
            controls.addWidget(button)
        root.addLayout(controls)

        self.volume = QSlider()
        self.volume.setOrientation(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(self.services.settings_service.get("audio.volume", "45") or 45))
        self.volume.valueChanged.connect(self.set_volume)
        root.addWidget(self.volume)

    def _init_player(self) -> None:
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        except ImportError:
            self.track_label.setText("Player indisponível nesta instalação do PySide6.")
            return
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(self.volume.value() / 100)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self._load_current_source()

    def toggle(self) -> None:
        if not self.player or not self.playlist:
            self.add_tracks()
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.play_button.setIcon(icon("play"))
            return
        self.player.play()
        self.play_button.setIcon(icon("pause"))

    def add_tracks(self) -> None:
        paths = pick_audio_files(self)
        if not paths:
            return
        accepted = []
        rejected = 0
        for path in paths:
            try:
                accepted.append(validate_existing_file(path, ALLOWED_AUDIO_EXTENSIONS, "Música"))
            except ValidationError:
                rejected += 1
        if not accepted:
            self.track_label.setText("Nenhum arquivo de áudio válido foi selecionado.")
            return
        known = {str(path) for path in self.playlist}
        self.playlist.extend(path for path in accepted if str(path) not in known)
        if self.index >= len(self.playlist):
            self.index = 0
        self._save_playlist()
        self._load_current_source()
        suffix = f" {rejected} arquivo(s) ignorado(s)." if rejected else ""
        self.track_label.setText(f"{len(accepted)} música(s) adicionada(s).{suffix}")
        self._sync_state()

    def next_track(self) -> None:
        if not self.playlist:
            return
        self.index = (self.index + 1) % len(self.playlist)
        self._save_index()
        self._load_current_source()
        if self.player:
            self.player.play()
            self.play_button.setIcon(icon("pause"))

    def previous_track(self) -> None:
        if not self.playlist:
            return
        self.index = (self.index - 1) % len(self.playlist)
        self._save_index()
        self._load_current_source()
        if self.player:
            self.player.play()
            self.play_button.setIcon(icon("pause"))

    def set_volume(self, value: int) -> None:
        self.services.settings_service.set("audio.volume", str(value))
        if self.audio_output:
            self.audio_output.setVolume(value / 100)

    def _media_status_changed(self, status) -> None:
        if not self.player:
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.next_track()

    def _load_current_source(self) -> None:
        if not self.player or not self.playlist:
            return
        self.index %= len(self.playlist)
        current = self.playlist[self.index]
        self.player.setSource(QUrl.fromLocalFile(str(current)))
        self.track_label.setText(current.stem[:44])
        self._save_index()

    def _sync_state(self) -> None:
        has_tracks = bool(self.playlist) and self.player is not None
        self.prev_button.setEnabled(has_tracks)
        self.play_button.setEnabled(self.player is not None)
        self.next_button.setEnabled(has_tracks)
        if has_tracks:
            self._load_current_source()

    def _load_playlist(self) -> list[Path]:
        raw = self.services.settings_service.get("audio.playlist", "[]") or "[]"
        try:
            values = json.loads(raw)
        except json.JSONDecodeError:
            values = []
        playlist = []
        for value in values:
            path = Path(str(value))
            if path.exists() and path.suffix.lower() in ALLOWED_AUDIO_EXTENSIONS:
                playlist.append(path)
        return playlist

    def _save_playlist(self) -> None:
        self.services.settings_service.set(
            "audio.playlist",
            json.dumps([str(path) for path in self.playlist], ensure_ascii=False),
        )
        self._save_index()

    def _save_index(self) -> None:
        self.services.settings_service.set("audio.index", str(self.index))
