from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QUrl, Signal

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import ALLOWED_AUDIO_EXTENSIONS, validate_existing_file


class AudioController(QObject):
    playlist_changed = Signal()
    track_changed = Signal(str)
    playback_changed = Signal(bool)
    position_changed = Signal(int, int)
    volume_changed = Signal(int)
    unavailable = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.playlist: list[Path] = self._load_playlist()
        self.index = int(self.services.settings_service.get("audio.index", "0") or 0)
        self.duration_ms = 0
        self.player = None
        self.audio_output = None
        self._init_player()
        self._load_current_source()

    def available(self) -> bool:
        return self.player is not None

    def is_playing(self) -> bool:
        if not self.player:
            return False
        from PySide6.QtMultimedia import QMediaPlayer

        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def add_tracks(self, paths: list[Path]) -> tuple[int, int]:
        accepted: list[Path] = []
        rejected = 0
        for path in paths:
            try:
                source = validate_existing_file(path, ALLOWED_AUDIO_EXTENSIONS, "Musica")
                accepted.append(self._copy_track(source))
            except ValidationError:
                rejected += 1
        known = {str(path) for path in self.playlist}
        unique = [path for path in accepted if str(path) not in known]
        self.playlist.extend(unique)
        if self.index >= len(self.playlist):
            self.index = 0
        self._save_playlist()
        self._load_current_source()
        self.playlist_changed.emit()
        return len(unique), rejected

    def toggle_playback(self) -> bool:
        if not self.player or not self.playlist:
            return False
        if self.is_playing():
            self.player.pause()
            self.playback_changed.emit(False)
            return False
        self.player.play()
        self.playback_changed.emit(True)
        return True

    def next_track(self) -> None:
        if not self.playlist:
            return
        if self.services.settings_service.get_bool("audio.shuffle", False) and len(self.playlist) > 1:
            choices = [index for index in range(len(self.playlist)) if index != self.index]
            self.index = random.choice(choices)
        elif self.index + 1 >= len(self.playlist) and not self.services.settings_service.get_bool(
            "audio.loop_playlist", True
        ):
            self.pause()
            return
        else:
            self.index = (self.index + 1) % len(self.playlist)
        self._save_index()
        self._load_current_source()
        if self.player:
            self.player.play()
            self.playback_changed.emit(True)

    def previous_track(self) -> None:
        if not self.playlist:
            return
        self.index = (self.index - 1) % len(self.playlist)
        self._save_index()
        self._load_current_source()
        if self.player:
            self.player.play()
            self.playback_changed.emit(True)

    def pause(self) -> None:
        if self.player:
            self.player.pause()
        self.playback_changed.emit(False)

    def seek(self, value: int) -> None:
        if self.player:
            self.player.setPosition(value)

    def set_volume(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        self.services.settings_service.set("audio.volume", str(value))
        if self.audio_output:
            self.audio_output.setVolume(value / 100)
        self.volume_changed.emit(value)

    def playlist_labels(self) -> list[str]:
        return [path.name for path in self.playlist]

    def playlist_paths(self) -> list[Path]:
        return list(self.playlist)

    def play_index(self, index: int) -> None:
        if not self.playlist:
            return
        self.index = max(0, min(index, len(self.playlist) - 1))
        self._save_index()
        self._load_current_source()
        if self.player:
            self.player.play()
            self.playback_changed.emit(True)

    def reorder_playlist(self, ordered_paths: list[Path]) -> None:
        current = self.playlist[self.index] if self.playlist and self.index < len(self.playlist) else None
        existing = {str(path): path for path in self.playlist}
        reordered = [existing[str(path)] for path in ordered_paths if str(path) in existing]
        if len(reordered) != len(self.playlist):
            return
        self.playlist = reordered
        if current in self.playlist:
            self.index = self.playlist.index(current)
        else:
            self.index = 0
        self._save_playlist()
        self._load_current_source()
        self.playlist_changed.emit()

    def remove_track(self, index: int) -> None:
        if index < 0 or index >= len(self.playlist):
            return
        removing_current = index == self.index
        self.playlist.pop(index)
        if self.index >= len(self.playlist):
            self.index = max(0, len(self.playlist) - 1)
        elif index < self.index:
            self.index -= 1
        self._save_playlist()
        if removing_current:
            self._load_current_source()
        self.playlist_changed.emit()

    def clear_playlist(self) -> None:
        self.pause()
        self.playlist.clear()
        self.index = 0
        self._save_playlist()
        if self.player:
            self.player.setSource(QUrl())
        self.track_changed.emit(self.current_label())
        self.playlist_changed.emit()

    def current_label(self) -> str:
        if not self.playlist:
            return "Adicione musicas locais"
        return self.playlist[self.index % len(self.playlist)].stem[:44]

    def _init_player(self) -> None:
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        except ImportError:
            self.unavailable.emit("Player indisponivel nesta instalacao do PySide6.")
            return
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(int(self.services.settings_service.get("audio.volume", "45") or 45) / 100)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)

    def _media_status_changed(self, status) -> None:
        if not self.player:
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.services.settings_service.get_bool("audio.loop_current", False):
                self.player.setPosition(0)
                self.player.play()
                self.playback_changed.emit(True)
                return
            self.next_track()

    def _position_changed(self, position: int) -> None:
        self.position_changed.emit(position, self.duration_ms)

    def _duration_changed(self, duration: int) -> None:
        self.duration_ms = max(0, duration)
        position = self.player.position() if self.player else 0
        self.position_changed.emit(position, self.duration_ms)

    def _load_current_source(self) -> None:
        if not self.player or not self.playlist:
            self.track_changed.emit(self.current_label())
            return
        self.index %= len(self.playlist)
        self.player.setSource(QUrl.fromLocalFile(str(self.playlist[self.index])))
        self.track_changed.emit(self.current_label())
        self._save_index()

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

    def _copy_track(self, source: Path) -> Path:
        music_dir = self.services.config.music_dir
        music_dir.mkdir(parents=True, exist_ok=True)
        source = source.resolve()
        if self._is_relative_to(source, music_dir.resolve()):
            return source
        target = music_dir / f"{source.stem}-{uuid4().hex}{source.suffix.lower()}"
        with source.open("rb") as source_file, target.open("xb") as target_file:
            shutil.copyfileobj(source_file, target_file)
        return target

    def _is_relative_to(self, path: Path, parent: Path) -> bool:
        try:
            path.relative_to(parent)
        except ValueError:
            return False
        return True
