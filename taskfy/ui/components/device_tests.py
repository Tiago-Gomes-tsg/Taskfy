"""Tests a person has to watch, hear or touch. Nothing is recorded."""

from __future__ import annotations

import math
import struct

from PySide6.QtCore import QBuffer, QByteArray, QEvent, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from taskfy.ui.components.widgets import button, label, row

# Key name, scan code and width. This is the Brazilian layout (ABNT2).
KEYBOARD = (
    (("Esc", 0x01, 1), *((f"F{n}", 0x3A + n, 1) for n in range(1, 11)), ("F11", 0x57, 1), ("F12", 0x58, 1), ("Del", 0x153, 1), ("Ins", 0x152, 1)),
    (("'", 0x29, 1), *((d, 0x02 + i, 1) for i, d in enumerate("1234567890")), ("-", 0x0C, 1), ("=", 0x0D, 1), ("Backspace", 0x0E, 2)),
    (("Tab", 0x0F, 1.5), *((k, 0x10 + i, 1) for i, k in enumerate("QWERTYUIOP´[")), ("Enter", 0x1C, 1.5)),
    (("Caps", 0x3A, 1.7), *((k, 0x1E + i, 1) for i, k in enumerate("ASDFGHJKLÇ~")), ("]", 0x2B, 1), ("Home", 0x147, 1.3)),
    (("Shift", 0x2A, 1.3), ("\\", 0x56, 1), *((k, 0x2C + i, 1) for i, k in enumerate("ZXCVBNM,.;")), ("/", 0x73, 1), ("Shift ", 0x36, 1.7)),
    (("Ctrl", 0x1D, 1.3), ("Alt", 0x38, 1.3), ("Espaço", 0x39, 4.4), ("AltGr", 0x138, 1.3), ("Ctrl ", 0x11D, 1.3),
     ("←", 0x14B, 1), ("↑", 0x148, 1), ("↓", 0x150, 1), ("→", 0x14D, 1), ("End", 0x14F, 1.3)),
)  # fmt: skip


class DevicePanel(QWidget):
    closed = Signal()

    def __init__(self, title: str, description: str, width: int = 520):
        super().__init__()
        self.setObjectName("InlineModal")
        self.setFixedWidth(width)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(22, 18, 22, 20)
        self.body.setSpacing(12)
        self.body.addWidget(label(title, "DialogTitle"))
        self.message = label(description)
        self.body.addWidget(self.message)

    def add_close(self, *others: QWidget) -> None:
        self.close_button = button("Fechar", self.closed.emit)
        self.body.addLayout(row(*others, 1, self.close_button))


class KeyboardTest(DevicePanel):
    def __init__(self):
        super().__init__("Teclado", "Aperte todas as teclas. As que funcionam mudam de cor.", 860)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.keys: dict[int, QLabel] = {}
        self.pressed: set[int] = set()
        for line in KEYBOARD:
            keys = QHBoxLayout()
            keys.setSpacing(4)
            for name, code, width in line:
                key = QLabel(name.strip())
                key.setObjectName("KeyCap")
                key.setAlignment(Qt.AlignmentFlag.AlignCenter)
                key.setMinimumHeight(36)
                keys.addWidget(key, int(width * 10))
                self.keys[code] = key
            self.body.addLayout(keys)
        self.last = label("Última tecla: nenhuma", wrap=False)
        self.add_close(self.last)
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.initial_focus = self

    def event(self, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.ShortcutOverride:
            event.accept()  # Otherwise Ctrl+N and others would run in the window.
            return True
        # Print Screen only sends the release.
        if kind in {QEvent.Type.KeyPress, QEvent.Type.KeyRelease}:
            self._mark(event.nativeScanCode(), event.text())
            event.accept()
            return True
        return super().event(event)

    def _mark(self, code: int, text: str) -> None:
        code = 0x36 if code == 0x136 else code
        key = self.keys.get(code)
        self.last.setText(f"Última tecla: {key.text() if key else text.strip() or 'fora do desenho'}")
        if key and code not in self.pressed:
            self.pressed.add(code)
            key.setProperty("pressed", "true")
            key.style().polish(key)
            if len(self.pressed) == len(self.keys):
                self.message.setText("Todas as teclas do desenho funcionam.")


class ScreenTest(QWidget):
    """Fills the screen with one colour at a time, which makes dead pixels and stains visible."""

    COLORS = ("#FFFFFF", "#000000", "#FF0000", "#00FF00", "#0000FF", "#808080")

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Teste de tela")
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setScreen(parent.screen())
        self.index = 0

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(self.COLORS[self.index]))
        if self.index == 0:
            painter.setPen(QColor("#555555"))
            hint = "Procure pontos ou manchas.\nClique ou aperte espaço para a próxima cor. Esc sai."
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, hint)

    def advance(self) -> None:
        self.index += 1
        if self.index == len(self.COLORS):
            self.index = 0
            self.close()
        self.update()

    def mousePressEvent(self, _event) -> None:  # noqa: N802
        self.advance()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in {Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Right}:
            self.advance()


def tone(left: bool, right: bool, seconds: float = 1.0, rate: int = 44_100) -> bytes:
    """A soft stereo tone in 16 bits. The volume rises and falls, so it does not click."""
    data = bytearray()
    count = int(rate * seconds)
    for index in range(count):
        edge = min(1.0, index / 2000, (count - index) / 2000)
        sample = int(7000 * edge * math.sin(2 * math.pi * 440 * index / rate))
        data += struct.pack("<hh", sample * left, sample * right)
    return bytes(data)


class SoundTest(DevicePanel):
    def __init__(self):
        super().__init__("Som", "Confira se o som sai do lado certo.")
        from PySide6.QtMultimedia import QMediaDevices

        self.sink = None
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            self.message.setText("Nenhuma saída de som encontrada.")
            self.add_close()
            return
        self.message.setText(f"Confira se o som sai do lado certo de {device.description()}.")
        self.add_close(
            button("Esquerda", lambda: self.play(True, False), "left"),
            button("Os dois", lambda: self.play(True, True), "play", primary=True),
            button("Direita", lambda: self.play(False, True), "right"),
        )

    def play(self, left: bool, right: bool) -> None:
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

        if self.sink:
            self.sink.stop()
            self.sink.deleteLater()
        audio = QAudioFormat()
        audio.setSampleRate(44_100)
        audio.setChannelCount(2)
        audio.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.sink = QAudioSink(QMediaDevices.defaultAudioOutput(), audio, self)
        self.source = QBuffer(self.sink)
        self.source.setData(QByteArray(tone(left, right)))
        self.source.open(QBuffer.OpenModeFlag.ReadOnly)
        self.sink.start(self.source)


class MicrophoneTest(DevicePanel):
    HEARD = 12

    def __init__(self):
        super().__init__("Microfone", "Fale alguma coisa. A barra acompanha o volume, e nada é gravado.")
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setAccessibleName("Volume do microfone")
        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            self.message.setText("Nenhum microfone encontrado.")
            self.add_close()
            return
        self.name = label(device.description())
        self.body.addWidget(self.name)
        self.body.addWidget(self.level)
        self.add_close()
        audio = QAudioFormat()
        audio.setSampleRate(16_000)
        audio.setChannelCount(1)
        audio.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.source = QAudioSource(device, audio, self)
        self.stream = self.source.start()
        if self.stream is None:
            self.message.setText("O Windows não liberou o microfone. Confira em Privacidade e segurança, Microfone.")
            return
        self.stream.readyRead.connect(lambda: self.show_level(bytes(self.stream.readAll())))

    def show_level(self, data: bytes) -> None:
        samples = memoryview(data[: len(data) // 2 * 2]).cast("h")
        peak = max((abs(sample) for sample in samples), default=0)
        # The ear hears volume in decibels: -50 dB is the start of the bar.
        level = max(0, round(100 * (1 + 20 * math.log10(max(1, peak) / 32768) / 50)))
        self.level.setValue(max(level, self.level.value() - 6))
        if level > 60:
            self.message.setText("O microfone está captando. Nada é gravado.")


class CameraTest(DevicePanel):
    def __init__(self):
        super().__init__("Câmera", "Nada é gravado, e a câmera desliga quando você fecha.", 600)
        from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink

        device = QMediaDevices.defaultVideoInput()
        if device.isNull():
            self.message.setText("Nenhuma câmera encontrada.")
            self.add_close()
            return
        self.picture = QLabel("Ligando a câmera...")
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setFixedSize(556, 340)
        self.body.addWidget(self.picture)
        self.add_close(label(device.description(), wrap=False))
        self.camera = QCamera(device, self)
        self.sink = QVideoSink(self)
        self.capture = QMediaCaptureSession(self)
        self.capture.setCamera(self.camera)
        self.capture.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._show)
        self.camera.errorOccurred.connect(lambda _error, text: self.picture.setText(f"A câmera não abriu.\n{text}"))
        self.camera.start()

    def _show(self, frame) -> None:
        image = frame.toImage()
        if not image.isNull():
            self.picture.setPixmap(
                QPixmap.fromImage(image).scaled(self.picture.size(), Qt.AspectRatioMode.KeepAspectRatio)
            )
