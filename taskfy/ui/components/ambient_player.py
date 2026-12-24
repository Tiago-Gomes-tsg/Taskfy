from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QSlider, QVBoxLayout

from taskfy.ui.audio_controller import AudioController
from taskfy.ui.components.seek_slider import SeekSlider
from taskfy.ui.components.widgets import ElidedLabel, button, label, row, run_busy, toast
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_audio_files


class AmbientPlayer(QFrame):
    """Player controls. `extended` adds the progress bar and the repeat options."""

    def __init__(
        self, services, *, controller: AudioController | None = None, extended: bool = False, parent=None
    ):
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
        root.setContentsMargins(12, 9, 12, 12)
        root.setSpacing(6)
        self.track_label = ElidedLabel("", "PlayerTitle")
        root.addWidget(self.track_label)

        self.prev_button = button("", self.controller.previous_track, "previous", tooltip="Música anterior")
        self.play_button = button("", self.toggle, "play", tooltip="Tocar ou pausar")
        self.next_button = button("", self.controller.next_track, "next", tooltip="Próxima música")
        self.add_button = button("", self.add_tracks, "plus", tooltip="Adicionar músicas")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setMinimumWidth(40)
        self.volume.setToolTip("Volume")
        self.volume.setAccessibleName("Volume")
        self.volume.valueChanged.connect(self.controller.set_volume)
        controls = row(self.prev_button, self.play_button, self.next_button, self.add_button, spacing=2)
        controls.addWidget(self.volume, 1)
        if self.extended:
            controls.addStretch(5)
        root.addLayout(controls)
        if self.extended:
            self._build_extended(root)

    def _build_extended(self, root: QVBoxLayout) -> None:
        self.volume.setMaximumWidth(180)
        self.progress = SeekSlider()
        self.progress.setAccessibleName("Posição da música")
        self.progress.seek_requested.connect(self.controller.seek)
        self.time_label = label("00:00 / 00:00", wrap=False)
        timeline = row(self.progress, self.time_label)
        timeline.setStretch(0, 1)
        root.addLayout(timeline)
        options = []
        for key, text, default in (
            ("audio.shuffle", "Ordem aleatória", False),
            ("audio.loop_current", "Repetir música", False),
            ("audio.loop_playlist", "Repetir fila", True),
        ):
            option = QCheckBox(text)
            option.setChecked(self.services.settings_service.get_bool(key, default))
            option.toggled.connect(
                lambda checked, k=key: self.services.settings_service.set_bool(k, checked)
            )
            options.append(option)
        root.addLayout(row(*options, 1, spacing=18))

    def _connect_controller(self) -> None:
        self.controller.track_changed.connect(self.track_label.setText)
        self.controller.playback_changed.connect(self._playback_changed)
        self.controller.position_changed.connect(self._position_changed)
        self.controller.playlist_changed.connect(self._sync_state)
        self.controller.volume_changed.connect(self._volume_changed)

    def toggle(self) -> None:
        if self.controller.playlist:
            self.controller.toggle_playback()
        else:
            self.add_tracks()

    def add_tracks(self) -> None:
        self.import_tracks(pick_audio_files(self))

    def import_tracks(self, paths: list[Path]) -> None:
        if not paths:
            return

        def done(result: object) -> None:
            tracks, repeated, refused = result
            self.controller.enqueue(tracks)
            parts = [f"{len(tracks)} música(s) adicionada(s)."]
            if repeated:
                parts.append(f"{repeated} já estava(m) na fila.")
            if refused:
                parts.append(f"{refused} arquivo(s) não aceito(s).")
            toast(self, " ".join(parts))

        run_busy(self, "Copiando músicas...", lambda: self.controller.import_files(paths), done)

    def _playback_changed(self, playing: bool) -> None:
        self.play_button.setIcon(icon("pause" if playing else "play"))

    def _position_changed(self, position: int, duration: int) -> None:
        if not self.extended:
            return
        self.progress.setRange(0, max(0, duration))
        if not self.progress.isSliderDown():
            self.progress.setValue(position)
        self.time_label.setText(f"{_clock(position)} / {_clock(duration)}")

    def _sync_state(self) -> None:
        has_tracks = bool(self.controller.playlist) and self.controller.available()
        self.prev_button.setEnabled(has_tracks)
        self.next_button.setEnabled(has_tracks)
        self.play_button.setEnabled(self.controller.available())
        self.track_label.setText(self.controller.current_label())
        self._playback_changed(self.controller.is_playing())
        self._volume_changed(self.controller.volume())

    def _volume_changed(self, value: int) -> None:
        self.volume.blockSignals(True)
        self.volume.setValue(value)
        self.volume.blockSignals(False)


def _clock(milliseconds: int) -> str:
    minutes, seconds = divmod(max(0, milliseconds // 1000), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"
