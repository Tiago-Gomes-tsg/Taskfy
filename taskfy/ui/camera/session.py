"""The camera, the thread that treats its pictures, and the recorder."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import (
    QAudioInput,
    QCamera,
    QCameraDevice,
    QMediaCaptureSession,
    QMediaDevices,
    QMediaFormat,
    QMediaRecorder,
    QVideoFrame,
    QVideoFrameInput,
    QVideoSink,
)

from taskfy.ui.camera.studio import Look, Studio

logger = logging.getLogger(__name__)

LARGEST = 1280 * 720
NO_PICTURE_MS = 8000
BLOCKED = "A câmera não enviou imagem. Outro programa pode estar usando, ou o Windows não liberou em Privacidade e segurança, Câmera."


def new_file(folder: Path, kind: str, suffix: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{kind}-{datetime.now():%Y-%m-%d-%H%M%S}"
    path, number = folder / f"{stem}{suffix}", 1
    while path.exists():
        number += 1
        path = folder / f"{stem}-{number}{suffix}"
    return path


class _Painter(QObject):
    """Lives in its own thread, so the window stays responsive."""

    done = Signal(QImage, bool, int)
    failed = Signal(str, int)

    def __init__(self) -> None:
        super().__init__()
        self._studio: Studio | None = None
        self._round = 0

    @Slot(object, object, int)
    def paint(self, frame: QVideoFrame | QImage, look: Look, turn: int) -> None:
        try:
            self._studio = self._studio or Studio()
            if turn != self._round:
                self._round = turn
                self._studio.reset()
            image = frame if isinstance(frame, QImage) else frame.toImage()
            if image.isNull():
                self.failed.emit("", turn)
                return
            self.done.emit(*self._studio.render(image, look), turn)
        except Exception as error:
            logger.exception("Falha ao tratar a imagem da câmera.")
            self.failed.emit(str(error), turn)


class CameraSession(QObject):
    """Turns the camera on only when `start` is called. Nothing is kept unless it is being recorded."""

    picture = Signal(QImage)
    face_seen = Signal(bool)
    active_changed = Signal(bool)
    failed = Signal(str)
    _send = Signal(object, object, int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.look = Look()
        self.active = False
        self._camera: QCamera | None = None
        self._busy = False
        self._round = 0  # Pictures of a camera that was already turned off are ignored.
        self._capture = QMediaCaptureSession(self)
        self._sink = QVideoSink(self)
        self._capture.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self.feed)
        self._thread: QThread | None = None
        self._waiting = QTimer(self)
        self._waiting.setSingleShot(True)
        self._waiting.setInterval(NO_PICTURE_MS)
        self._waiting.timeout.connect(lambda: self._give_up(BLOCKED))

    @staticmethod
    def devices() -> list[QCameraDevice]:
        return QMediaDevices.videoInputs()

    def start(self, device: QCameraDevice) -> None:
        self.stop()
        self._open()
        self._camera = QCamera(device, self)
        self._camera.errorOccurred.connect(lambda _error, text: self._give_up(f"A câmera não abriu. {text}".strip()))
        sizes = [item for item in device.videoFormats() if _area(item) <= LARGEST and item.maxFrameRate() >= 15]
        if sizes:
            self._camera.setCameraFormat(max(sizes, key=lambda item: (_area(item), item.maxFrameRate())))
        self._capture.setCamera(self._camera)
        self._camera.start()
        self._waiting.start()

    def _open(self) -> None:
        """Get ready to receive pictures."""
        if self._thread is None:
            self._thread = QThread(self)
            self._painter = _Painter()
            self._painter.moveToThread(self._thread)
            self._send.connect(self._painter.paint)
            self._painter.done.connect(self._painted)
            self._painter.failed.connect(self._not_painted)
            self._thread.start()
        self._round += 1
        self._busy = False
        self.active = True
        self.active_changed.emit(True)

    def stop(self) -> None:
        self._waiting.stop()
        if self._camera:
            camera, self._camera = self._camera, None
            camera.stop()
            self._capture.setCamera(None)
            camera.deleteLater()
        if self.active:
            self.active = False
            self._round += 1
            self.active_changed.emit(False)

    def close(self) -> None:
        self.stop()
        if self._thread:
            self._thread.quit()
            self._thread.wait(3000)
            self._thread = None

    def feed(self, frame: QVideoFrame | QImage) -> None:
        """Treat a picture, unless the one before is not ready yet."""
        if not self.active or self._busy:
            return
        self._busy = True
        self._send.emit(frame, self.look, self._round)

    def _painted(self, image: QImage, face: bool, turn: int) -> None:
        if turn != self._round or not self.active:
            return
        self._busy = False
        self._waiting.stop()
        self.picture.emit(image)
        self.face_seen.emit(face)

    def _not_painted(self, error: str, turn: int) -> None:
        if turn != self._round:
            return
        self._busy = False
        if error:
            self._give_up(f"O efeito falhou. {error}")

    def _give_up(self, message: str) -> None:
        if self.active:
            self.stop()
            self.failed.emit(message)


def _area(item) -> int:
    return item.resolution().width() * item.resolution().height()


class Recorder(QObject):
    """Records the finished pictures in an MP4, with the microphone only when asked."""

    finished = Signal(object)  # Path
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.path: Path | None = None
        self.recording = False
        self._started = 0.0
        self._size = None
        self._error = ""

    def start(self, path: Path, first: QImage, *, sound: bool) -> None:
        self.path, self._error = path, ""
        self._size = first.size()
        self._capture = QMediaCaptureSession(self)
        # Without a format here: Qt refuses every picture when one is given in advance.
        self._frames = QVideoFrameInput(self)
        self._capture.setVideoFrameInput(self._frames)
        self._microphone = QAudioInput(self) if sound else None
        if self._microphone:
            self._capture.setAudioInput(self._microphone)
        self._recorder = QMediaRecorder(self)
        self._capture.setRecorder(self._recorder)
        kind = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        kind.setVideoCodec(QMediaFormat.VideoCodec.H264)
        if sound:
            kind.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        self._recorder.setMediaFormat(kind)
        self._recorder.setQuality(QMediaRecorder.Quality.HighQuality)
        self._recorder.setVideoFrameRate(30)
        self._recorder.setOutputLocation(QUrl.fromLocalFile(str(path)))
        self._recorder.errorOccurred.connect(self._failed)
        self._recorder.recorderStateChanged.connect(self._state_changed)
        self.recording = True
        self._started = monotonic()
        self._last = -1
        self._sent = 0
        self._recorder.record()
        self.add(first)

    @property
    def busy(self) -> bool:
        """Recording, or still finishing the last file."""
        return self.path is not None

    def seconds(self) -> int:
        return int(monotonic() - self._started) if self.recording else 0

    def add(self, image: QImage) -> None:
        if not self.recording:
            return
        if image.size() != self._size:
            image = image.scaled(self._size)
        now = int((monotonic() - self._started) * 1_000_000)
        if now <= self._last:
            return
        self._last = now
        frame = QVideoFrame(image)
        frame.setStartTime(now)
        frame.setEndTime(now + 33_000)
        self._sent += self._frames.sendVideoFrame(frame)

    def stop(self) -> None:
        """Finish the file. `finished` or `failed` tells when it is ready."""
        if self.recording:
            self.recording = False
            self._recorder.stop()

    def _failed(self, _error, text: str) -> None:
        self._error = text or "O vídeo não foi gravado."
        logger.warning("Falha na gravação: %s", self._error)
        self.stop()

    def _state_changed(self, state) -> None:
        if state != QMediaRecorder.RecorderState.StoppedState:
            return
        self.recording = False
        for part in (self._recorder, self._frames, self._microphone, self._capture):
            if part:
                part.deleteLater()
        path, self.path = self.path, None
        if path and path.exists() and self._sent and not self._error:
            self.finished.emit(path)
        elif path:
            path.unlink(missing_ok=True)
            self.failed.emit(self._error or "O vídeo não foi gravado.")
