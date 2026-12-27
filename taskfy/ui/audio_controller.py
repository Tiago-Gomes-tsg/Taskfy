from __future__ import annotations

import json
import logging
import random
import re
import shutil
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QFile, QObject, QTimer, QUrl, Signal

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import ALLOWED_AUDIO_EXTENSIONS, is_far, validate_existing_file

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
except ImportError:  # Some Linux installations come without the multimedia libraries.
    QMediaPlayer = None

logger = logging.getLogger(__name__)

# Copies are stored as "name-<32 hex digits>.mp3", so that equal names do not collide.
COPY_SUFFIX = re.compile(r"-[0-9a-f]{32}$")
RESTART_AFTER_MS = 3000


def track_title(path: Path) -> str:
    return COPY_SUFFIX.sub("", path.stem)


class AudioController(QObject):
    """The queue and the player. It is shared by the sidebar, the music page and the tray."""

    playlist_changed = Signal()
    track_changed = Signal(str)
    playback_changed = Signal(bool)
    position_changed = Signal(int, int)
    volume_changed = Signal(int)
    failed = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.settings = services.settings_service
        self.playlist: list[Path] = self._load_playlist()
        self.index = self.settings.get_int("audio.index", 0)
        self.duration_ms = 0
        self.player = None
        self.audio_output = None
        self._wants_to_play = False
        self._broken: set[Path] = set()
        self._played: list[Path] = []
        self._heard: set[Path] = set()
        self._init_player()
        self._load_current_source()

    # State

    def available(self) -> bool:
        return self.player is not None

    def is_playing(self) -> bool:
        return bool(self.player) and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def current_track(self) -> Path | None:
        return self.playlist[self.index % len(self.playlist)] if self.playlist else None

    def current_label(self) -> str:
        if not self.available():
            return "Player indisponível nesta instalação"
        track = self.current_track()
        return track_title(track) if track else "Sem música na fila"

    def playlist_paths(self) -> list[Path]:
        return list(self.playlist)

    # Playback

    def toggle_playback(self) -> bool:
        if not self.player or not self.playlist:
            return False
        if self.is_playing():
            self.pause()
            return False
        self._play()
        return True

    def pause(self) -> None:
        self._wants_to_play = False
        if self.player:
            self.player.pause()

    def play_index(self, index: int) -> None:
        if self.playlist:
            self._broken.clear()
            self._go_to(max(0, min(index, len(self.playlist) - 1)))

    def next_track(self) -> None:
        index = self._next_index()
        if index is None:
            self.pause()
        else:
            self._go_to(index)

    def previous_track(self) -> None:
        if not self.playlist:
            return
        if self.player and self.player.position() > RESTART_AFTER_MS:
            self.player.setPosition(0)
            self._play()
            return
        while self._played:
            track = self._played.pop()
            if track in self.playlist:
                self._go_to(self.playlist.index(track), remember=False)
                return
        self._go_to((self.index - 1) % len(self.playlist), remember=False)

    def seek(self, value: int) -> None:
        if self.player:
            self.player.setPosition(value)

    def volume(self) -> int:
        return self.settings.get_int("audio.volume", 45)

    def set_volume(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        self.settings.set("audio.volume", str(value))
        if self.audio_output:
            self.audio_output.setVolume(value / 100)
        self.volume_changed.emit(value)

    def release(self) -> None:
        """Close the file that is loaded, so it can be replaced. Playing again reopens it."""
        self.pause()
        if self.player:
            self.player.setSource(QUrl())

    # Queue

    def import_files(self, paths: list[Path]) -> tuple[list[Path], int, int]:
        """Copy music into Taskfy. Returns the copies, how many were repeated and how many refused.

        It does not touch the queue, so it can run outside the interface thread.
        """
        known = {self._identity(path) for path in self.playlist if path.exists()}
        copies: list[Path] = []
        repeated = refused = 0
        for path in paths:
            try:
                source = validate_existing_file(path, ALLOWED_AUDIO_EXTENSIONS, "Música")
                identity = self._identity(source)
                if identity in known:
                    repeated += 1
                    continue
                copies.append(self._copy_track(source))
                known.add(identity)
            except (ValidationError, OSError):
                refused += 1
        return copies, repeated, refused

    def enqueue(self, tracks: list[Path]) -> None:
        if not tracks:
            return
        was_empty = not self.playlist
        self.playlist.extend(tracks)
        self._save_playlist()
        # Loading a source stops the music, so what is already loaded stays as it is.
        if was_empty:
            self.index = 0
            self._load_current_source()
        self.playlist_changed.emit()

    def reorder_playlist(self, ordered_paths: list[Path]) -> None:
        if sorted(ordered_paths) != sorted(self.playlist):
            return
        current = self.current_track()
        self.playlist = list(ordered_paths)
        self.index = self.playlist.index(current) if current else 0
        self._save_playlist()
        self.playlist_changed.emit()

    def remove_track(self, index: int) -> None:
        """Take a track out of the queue and send Taskfy's copy of it to the system trash."""
        if not 0 <= index < len(self.playlist):
            return
        current = self.index == index
        track = self.playlist.pop(index)
        if index < self.index:
            self.index -= 1
        elif self.index >= len(self.playlist):
            self.index = 0
        self._save_playlist()
        if current:
            keep_playing = self._wants_to_play and bool(self.playlist)
            self.release()
            self._load_current_source()
            if keep_playing:
                self._play()
        self._discard_copy(track)
        self.playlist_changed.emit()

    def clear_playlist(self) -> None:
        self.release()
        tracks, self.playlist = self.playlist, []
        self.index = 0
        self._save_playlist()
        for track in tracks:
            self._discard_copy(track)
        self.track_changed.emit(self.current_label())
        self.playlist_changed.emit()

    def reload_playlist(self) -> None:
        """Read the queue again, after a backup replaced the settings."""
        self.playlist = self._load_playlist()
        self.index = self.settings.get_int("audio.index", 0)
        self._load_current_source()
        self.playlist_changed.emit()

    # Internals

    def _init_player(self) -> None:
        if QMediaPlayer is None:
            return
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(self.volume() / 100)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self.player.playbackStateChanged.connect(lambda _state: self.playback_changed.emit(self.is_playing()))
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.errorOccurred.connect(self._error_occurred)
        # Follow the system when headphones are plugged in or taken out.
        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(
            lambda: self.audio_output.setDevice(QMediaDevices.defaultAudioOutput())
        )

    def _play(self) -> None:
        if not self.player or not self.playlist:
            return
        unusable = {QMediaPlayer.MediaStatus.NoMedia, QMediaPlayer.MediaStatus.InvalidMedia}
        if self.player.mediaStatus() in unusable:
            # Loading again reports the error again, now that somebody wants to hear it.
            self.player.setSource(QUrl())
            self._load_current_source()
        self._wants_to_play = True
        self.player.play()

    def _go_to(self, index: int, *, remember: bool = True) -> None:
        current = self.current_track()
        if remember and current and index != self.index:
            self._played = [*self._played[-99:], current]
        if index == self.index:
            self.seek(0)
        self.index = index
        self._load_current_source()
        self._play()

    def _next_index(self) -> int | None:
        if not self.playlist:
            return None
        repeat = self.settings.get_bool("audio.loop_playlist", True)
        if not self.settings.get_bool("audio.shuffle", False):
            following = self.index + 1
            if following < len(self.playlist):
                return following
            return 0 if repeat else None
        # Every track plays once before any of them repeats.
        current = self.current_track()
        self._heard.add(current)
        left = [track for track in self.playlist if track not in self._heard]
        if not left:
            self._heard = {current}
            if not repeat:
                return None
            left = [track for track in self.playlist if track != current] or [current]
        return self.playlist.index(random.choice(left))

    def _media_status_changed(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.BufferedMedia:
            self._broken.clear()
        if status != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        if self.settings.get_bool("audio.loop_current", False):
            self.player.setPosition(0)
            self._play()
        else:
            self.next_track()

    def _error_occurred(self, _error, details: str) -> None:
        track = self.current_track()
        logger.warning("Falha ao tocar um arquivo de música: %s", details)
        if not self._wants_to_play or not track:
            return
        self._broken.add(track)
        self.failed.emit(f"Não foi possível tocar: {track_title(track)}")
        if self._broken >= set(self.playlist):
            self.pause()
            self._broken.clear()
            return
        # The player is still inside its own error report here.
        QTimer.singleShot(0, self, self.next_track)

    def _position_changed(self, position: int) -> None:
        self.position_changed.emit(position, self.duration_ms)

    def _duration_changed(self, duration: int) -> None:
        self.duration_ms = max(0, duration)
        self.position_changed.emit(self.player.position(), self.duration_ms)

    def _load_current_source(self) -> None:
        if self.playlist:
            self.index %= len(self.playlist)
        if self.player:
            track = self.current_track()
            self.player.setSource(QUrl.fromLocalFile(str(track)) if track else QUrl())
        if self.playlist:
            self._save_index()
        self.track_changed.emit(self.current_label())

    def _load_playlist(self) -> list[Path]:
        raw = self.settings.get("audio.playlist", "[]") or "[]"
        try:
            values = json.loads(raw)
        except json.JSONDecodeError:
            values = []
        if not isinstance(values, list):
            values = []
        paths = [Path(str(value)) for value in values]
        return [path for path in paths if not is_far(path) and path.exists() and path.suffix.lower() in ALLOWED_AUDIO_EXTENSIONS]

    def _save_playlist(self) -> None:
        self.settings.set(
            "audio.playlist",
            json.dumps([str(path) for path in self.playlist], ensure_ascii=False),
        )
        self._save_index()

    def _save_index(self) -> None:
        self.settings.set("audio.index", str(self.index))

    def _identity(self, path: Path) -> tuple[str, str, int]:
        return track_title(path).casefold(), path.suffix.lower(), path.stat().st_size

    def _is_copy(self, path: Path) -> bool:
        return path.resolve().is_relative_to(self.services.config.music_dir.resolve())

    def _copy_track(self, source: Path) -> Path:
        if self._is_copy(source):
            return source
        music_dir = self.services.config.music_dir
        music_dir.mkdir(parents=True, exist_ok=True)
        target = music_dir / f"{source.stem}-{uuid4().hex}{source.suffix.lower()}"
        try:
            shutil.copyfile(source, target)
        except OSError:
            target.unlink(missing_ok=True)
            raise
        return target

    def _discard_copy(self, track: Path, attempts: int = 5) -> None:
        # Only the copies Taskfy made. A file somebody put in the folder by hand is left there.
        if track in self.playlist or not self._is_copy(track) or not COPY_SUFFIX.search(track.stem):
            return
        with suppress(OSError):
            if not track.exists() or self._to_trash(track):
                return
        if attempts > 1:
            # The player takes a moment to close the file it was playing.
            QTimer.singleShot(400, self, lambda: self._discard_copy(track, attempts - 1))
        else:
            logger.warning("A cópia de uma música removida continua na pasta do Taskfy.")

    def _to_trash(self, track: Path) -> bool:
        return bool(QFile.moveToTrash(str(track)))
