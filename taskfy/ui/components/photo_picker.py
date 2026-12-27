from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from taskfy.core.file_validation import ALLOWED_TASK_IMAGE_EXTENSIONS
from taskfy.core.services.gym_service import MAX_PHOTO
from taskfy.ui.components.widgets import button, label, open_modal, row
from taskfy.ui.image_utils import read_image, read_picture
from taskfy.ui.utils.file_picker import pick_files

SIDE = 720  # Enough to recognize a machine, and small enough to go to the phone.


def small_jpeg(image: QImage) -> bytes | None:
    if image.isNull():
        return None
    if max(image.width(), image.height()) > SIDE:
        image = image.scaled(SIDE, SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    flat = QImage(image.size(), QImage.Format.Format_RGB32)
    flat.fill(Qt.GlobalColor.white)  # Where the picture was transparent.
    painter = QPainter(flat)
    painter.drawImage(0, 0, image)
    painter.end()
    for quality in (80, 60, 40):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if flat.save(buffer, "JPEG", quality) and buffer.size() <= MAX_PHOTO:
            return bytes(buffer.data())
    return None


def thumbnail(jpeg: bytes, side: int, ratio: float = 1) -> QPixmap:
    """The middle of the photo in a square with round corners. Empty when it cannot be read."""
    source = QPixmap.fromImage(read_image(jpeg, ("jpeg",)))
    if source.isNull():
        return source
    points = round(side * ratio)
    filled = source.scaled(
        points, points, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
    )
    result = QPixmap(points, points)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, points, points), 8 * ratio, 8 * ratio)
    painter.setClipPath(shape)
    painter.drawPixmap((points - filled.width()) // 2, (points - filled.height()) // 2, filled)
    painter.end()
    result.setDevicePixelRatio(ratio)
    return result


def photo_button(source: QWidget, jpeg: bytes, name: str, side: int = 64) -> QWidget:
    """The photo in small. A click shows it large."""
    widget = button("", lambda: show_photo(source, jpeg, name), tooltip=f"Ver a foto de {name}")
    widget.setObjectName("PhotoButton")
    widget.setIcon(thumbnail(jpeg, side, source.devicePixelRatioF()))
    widget.setIconSize(QSize(side, side))
    widget.setFixedSize(side + 6, side + 6)
    return widget


def show_photo(source: QWidget, jpeg: bytes, name: str) -> None:
    ratio = source.devicePixelRatioF()
    picture = QPixmap.fromImage(read_image(jpeg, ("jpeg",)))
    if picture.isNull():
        return
    room = source.window().size() * ratio
    limit = QSize(min(round(SIDE * ratio), room.width() - 140), min(round(SIDE * ratio), room.height() - 200))
    picture = picture.scaled(limit, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    picture.setDevicePixelRatio(ratio)
    dialog = QWidget()
    dialog.setObjectName("InlineModal")
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 14, 18, 18)
    shown = QLabel()
    shown.setPixmap(picture)
    shown.setAlignment(Qt.AlignmentFlag.AlignCenter)
    shown.setAccessibleName(f"Foto de {name}")
    close = button("", lambda: overlay.close(), "close", tooltip="Fechar")
    layout.addLayout(row(label(name, "DialogTitle", wrap=False), 1, close))
    layout.addWidget(shown)
    overlay = open_modal(source, dialog)


class PhotoPicker(QWidget):
    """A photo from a file or copied from anywhere, such as a screenshot."""

    SHOWN = 84

    def __init__(self, jpeg: bytes | None = None):
        super().__init__()
        self.jpeg = jpeg
        self.preview = QLabel()
        self.preview.setFixedSize(self.SHOWN, self.SHOWN)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note = label("", wrap=True)
        self.clear = button("", lambda: self._show(None), "delete", tooltip="Tirar a foto")
        texts = QVBoxLayout()
        texts.addLayout(row(button("Escolher", self.choose), button("Colar", self.paste), self.clear, 1))
        texts.addWidget(self.note)
        layout = row(self.preview, texts, spacing=12)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self._show(jpeg)

    def choose(self) -> None:
        for path in pick_files(self, "Escolher foto", ALLOWED_TASK_IMAGE_EXTENSIONS, several=False):
            self._take(read_picture(path), "Não foi possível abrir esta imagem.")

    def paste(self) -> None:
        self._take(QGuiApplication.clipboard().image(), "Nenhuma imagem copiada. Copie uma foto ou um print e tente de novo.")

    def _take(self, image: QImage, problem: str) -> None:
        jpeg = small_jpeg(image)
        if jpeg:
            self._show(jpeg)
        else:
            self.note.setText(problem)

    def _show(self, jpeg: bytes | None) -> None:
        self.jpeg = jpeg
        self.preview.setPixmap(thumbnail(jpeg, self.SHOWN, self.devicePixelRatioF()) if jpeg else QPixmap())
        self.preview.setVisible(bool(jpeg))
        self.clear.setVisible(bool(jpeg))
        self.note.setText("" if jpeg else "Para reconhecer o exercício quando esquecer o nome")
