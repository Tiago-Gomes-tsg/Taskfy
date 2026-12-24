from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QFile, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QImage,
    QImageReader,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.camera import drawings, studio
from taskfy.ui.camera.effects import FILTERS
from taskfy.ui.camera.session import CameraSession, Recorder, new_file
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    page_layout,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme
from taskfy.ui.utils.file_picker import pick_task_image
from taskfy.ui.utils.worker import run_in_background

logger = logging.getLogger(__name__)

SOUND, MIRROR = "camera.sound", "camera.mirror"
TILE = QSize(94, 63)
PANEL_WIDTH = 332
SHOWN_CAPTURES = 40
ON = "#D92D3A"
SECTIONS = (
    ("masks", "Máscaras", "heart"),
    ("avatars", "Avatares", "profile"),
    ("backgrounds", "Fundos", "image"),
    ("filters", "Filtros", "edit"),
    ("captures", "Suas capturas", "folder"),
)


class Preview(QWidget):
    """The picture, with a red frame and a sign while the camera is on."""

    def __init__(self) -> None:
        super().__init__()
        self.image: QImage | None = None
        self.on = False
        self.sign = ""
        self.count = ""
        self.message = ""
        self.flash = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(360, 240)
        self.setAccessibleName("Imagem da câmera")

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        shape = QPainterPath()
        shape.addRoundedRect(area, 14, 14)
        painter.fillPath(shape, QColor("#17121C"))
        if self.image and self.on:
            painter.setClipPath(shape)
            size = self.image.size().scaled(area.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF(0, 0, size.width(), size.height())
            target.moveCenter(area.center())
            painter.drawImage(target, self.image)
            if self.flash:
                painter.fillPath(shape, QColor(255, 255, 255, 190))
            painter.setClipping(False)
        painter.setPen(QPen(QColor(ON if self.on else theme.color("border")), 4 if self.on else 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(area, 14, 14)
        if self.count:
            self._write(painter, self.count, 96, area)
        elif self.message:
            low = area.adjusted(20, area.height() - 58, -20, -14)
            self._write(painter, self.message, 14, low if self.image and self.on else area.adjusted(30, 60, -30, 0))
        if self.on:
            self._draw_sign(painter, area)

    def _write(self, painter: QPainter, text: str, size: int, area: QRectF) -> None:
        font = painter.font()
        font.setPixelSize(size)
        font.setBold(True)
        painter.setFont(font)
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        painter.setPen(QColor(0, 0, 0, 190))
        painter.drawText(area.translated(0, max(1, size / 28)), flags, text)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(area, flags, text)

    def _draw_sign(self, painter: QPainter, area: QRectF) -> None:
        font = painter.font()
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(self.sign) + 40
        sign = QRectF(area.left() + 14, area.top() + 14, width, 28)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ON))
        painter.drawRoundedRect(sign, 14, 14)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(sign.left() + 12, sign.center().y() - 4, 8, 8))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(sign.adjusted(28, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.sign)


class CameraPage(QWidget):
    """Photos, videos and costumes with the camera. It is on only while this page is open."""

    capture_saved = Signal(object)  # Path

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.settings = services.settings_service
        self.folder: Path = services.config.camera_dir
        self.session = CameraSession(self)
        self.recorder = Recorder(self)
        self.latest: QImage | None = None
        self.tiles: dict[str, QToolButton] = {}
        self._drawn = False
        self._count = 0
        self._build()
        self.session.look = studio.Look(mirrored=self.mirror.isChecked())
        self.session.picture.connect(self._show)
        self.session.face_seen.connect(self._show_face)
        self.session.active_changed.connect(self._show_state)
        self.session.failed.connect(self._explain)
        self.recorder.finished.connect(self._video_ready)
        self.recorder.failed.connect(lambda text: toast(self, text))
        self.capture_saved.connect(self._captured)
        self.countdown = QTimer(self)
        self.countdown.setInterval(1000)
        self.countdown.timeout.connect(self._tick)
        self.clock = QTimer(self)
        self.clock.setInterval(500)
        self.clock.timeout.connect(self._show_sign)
        QApplication.instance().aboutToQuit.connect(self.shut_down)
        self.set_section("masks")
        self._show_state(False)

    # Building

    def _build(self) -> None:
        self.section_buttons = tab_bar(SECTIONS, self.set_section)
        root = page_layout(self, "Câmera", *self.section_buttons.values())
        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.preview = Preview()
        left.addWidget(self.preview, 1)
        self.power = button("Ligar", self.toggle_camera, "camera", primary=True)
        self.photo = button("Foto", self.ask_photo, "image")
        self.record = button("Gravar", self.toggle_recording, "record")
        self.delay = QComboBox()
        self.delay.setAccessibleName("Tempo antes da foto")
        for text, seconds in (("Na hora", 0), ("Em 3 s", 3), ("Em 10 s", 10)):
            self.delay.addItem(text, seconds)
        left.addLayout(row(self.power, 1, self.delay, self.photo, self.record))
        self.sound = QCheckBox("Gravar com som")
        self.sound.setToolTip("Liga o microfone só durante a gravação")
        self.sound.setChecked(self.settings.get_bool(SOUND, False))
        self.sound.toggled.connect(lambda on: self.settings.set_bool(SOUND, on))
        self.mirror = QCheckBox("Espelhar")
        self.mirror.setChecked(self.settings.get_bool(MIRROR, True))
        self.mirror.toggled.connect(self._mirror_changed)
        self.device = QComboBox()
        self.device.setAccessibleName("Câmera usada")
        self.device.activated.connect(self._device_changed)
        self.device.hide()
        left.addLayout(row(self.mirror, self.sound, 1, self.device, spacing=16))
        body.addLayout(left, 1)
        side = QWidget()
        side.setFixedWidth(PANEL_WIDTH)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        self.panels = QStackedWidget()
        self.only_avatar = QCheckBox("Mostrar só o avatar")
        self.only_avatar.setToolTip("Esconde você e o ambiente atrás de um cenário desenhado")
        self.only_avatar.toggled.connect(lambda on: self._change(only_avatar=on))
        self.own_button = button("Escolher outra imagem", self.choose_background, "image")
        self.own_button.hide()
        nothing = {"none": "Nada"}
        masks = nothing | {key: name for key, (name, _paint) in drawings.MASKS.items()}
        avatars = nothing | {key: name for key, (name, _paint) in drawings.AVATARS.items()}
        filters = {key: name for key, (name, _change) in FILTERS.items()}
        self.panels.addWidget(self._tiles("costume", masks, "masks"))
        self.panels.addWidget(self._tiles("costume", avatars, "avatars", self.only_avatar))
        self.panels.addWidget(self._tiles("background", studio.BACKGROUNDS, "", self.own_button))
        self.panels.addWidget(self._tiles("filter", filters, ""))
        self.panels.addWidget(self._build_captures())
        column.addWidget(self.panels)
        body.addWidget(side)
        root.addLayout(body, 1)

    def _tiles(self, field: str, choices: dict[str, str], group: str, *extras: QWidget) -> QWidget:
        area, content = scroll_column()
        for extra in extras:
            content.addWidget(extra)
        grid = QGridLayout()
        grid.setSpacing(6)
        for index, (key, name) in enumerate(choices.items()):
            tile = QToolButton()
            tile.setObjectName("EffectTile")
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setText(name)
            tile.setAccessibleName(name)
            tile.setCheckable(True)
            tile.setChecked(key == "none")
            tile.setIconSize(TILE)
            tile.setFixedSize(TILE.width() + 8, TILE.height() + 30)
            tile.clicked.connect(lambda _checked=False, f=field, k=key: self.choose(f, k))
            self.tiles[f"{group}{field}:{key}"] = tile
            grid.addWidget(tile, index // 3, index % 3)
        grid.setColumnStretch(3, 1)
        content.addLayout(grid)
        content.addStretch(1)
        return area

    def _build_captures(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("Ficam só neste computador, fora do backup e da conexão entre aparelhos."))
        layout.addLayout(row(button("Abrir pasta", self.open_folder, "folder"), 1))
        area, self.captures = scroll_column()
        layout.addWidget(area, 1)
        return page

    # Page

    def refresh(self) -> None:
        if not self._drawn:
            self._drawn = True
            run_in_background(self, studio.thumbnails, self._show_thumbnails, logger.warning)
        self._list_devices()

    def set_section(self, key: str) -> None:
        for item_key, section in self.section_buttons.items():
            section.setChecked(item_key == key)
        self.panels.setCurrentIndex(list(self.section_buttons).index(key))
        if key == "captures":
            self.list_captures()

    def hideEvent(self, event) -> None:  # noqa: N802
        """Out of sight, the camera is off. This includes minimizing the window."""
        super().hideEvent(event)
        self.turn_off()

    def turn_off(self) -> None:
        self.countdown.stop()
        self.preview.count = ""
        self.recorder.stop()
        self.session.stop()

    def shut_down(self) -> None:
        self.turn_off()
        self.session.close()

    def _show_thumbnails(self, images: dict[str, QImage]) -> None:
        for key, tile in self.tiles.items():
            image = images.get(key.removeprefix("masks").removeprefix("avatars"))
            if image:
                tile.setIcon(QIcon(QPixmap.fromImage(image)))
        self._show_own_background()

    def _list_devices(self) -> None:
        if self.session.active:
            return
        current = self.device.currentText()
        self.device.clear()
        for device in self.session.devices():
            self.device.addItem(device.description(), device)
        self.device.setCurrentIndex(max(0, self.device.findText(current)))
        self.device.setVisible(self.device.count() > 1)

    # Camera

    def toggle_camera(self) -> None:
        if self.session.active:
            self.turn_off()
            return
        self._list_devices()
        device = self.device.currentData()
        if device is None:
            self._explain("Nenhuma câmera encontrada. Conecte uma e tente de novo.")
            return
        self.session.start(device)

    def _device_changed(self) -> None:
        if self.session.active:
            self.turn_off()
            self.session.start(self.device.currentData())

    def _explain(self, message: str) -> None:
        self.recorder.stop()
        self.preview.message = message
        self.preview.update()

    def _show_state(self, active: bool) -> None:
        self.latest = None
        self.preview.image = None
        self.preview.on = active
        self.preview.message = "Ligando a câmera..." if active else "A câmera está desligada"
        self.power.setText("Desligar" if active else "Ligar")
        for control in (self.photo, self.record):
            control.setEnabled(False)
        self._show_sign()

    def _show(self, image: QImage) -> None:
        if self.latest is None:
            self.preview.message = ""
            self.photo.setEnabled(True)
            self.record.setEnabled(True)
        self.latest = self.preview.image = image
        self.recorder.add(image)
        self.preview.update()

    def _show_face(self, found: bool) -> None:
        message = "" if found else "Mostre o rosto para a câmera"
        if self.latest and message != self.preview.message:
            self.preview.message = message

    def _show_sign(self) -> None:
        if self.recorder.recording:
            minutes, seconds = divmod(self.recorder.seconds(), 60)
            sound = "com som" if self.sound.isChecked() else "sem som"
            self.preview.sign = f"Gravando {minutes}:{seconds:02d}, {sound}"
        else:
            self.clock.stop()
            self.preview.sign = "Câmera ligada"
        self.record.setText("Parar" if self.recorder.recording else "Gravar")
        self.record.setIcon(icon("stop" if self.recorder.recording else "record"))
        self.sound.setEnabled(not self.recorder.recording)
        self.preview.update()

    # Choices

    def choose(self, field: str, key: str) -> None:
        if field == "background" and key == "own" and self.session.look.own_background is None:
            self._mark()
            self.choose_background()
            return
        self._change(**{field: key})

    def _change(self, **choices) -> None:
        self.session.look = replace(self.session.look, **choices)
        self._mark()

    def _mark(self) -> None:
        look = self.session.look
        for name, tile in self.tiles.items():
            field, key = name.removeprefix("masks").removeprefix("avatars").split(":")
            chosen = getattr(look, field)
            if name.startswith("masks") and chosen in drawings.AVATARS:
                chosen = "none"
            if name.startswith("avatars") and chosen in drawings.MASKS:
                chosen = "none"
            tile.setChecked(key == chosen)
        self.own_button.setVisible(look.own_background is not None)

    def _mirror_changed(self, on: bool) -> None:
        self.settings.set_bool(MIRROR, on)
        self._change(mirrored=on)

    def choose_background(self) -> None:
        path = pick_task_image(self)
        if path is None:
            return
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            toast(self, "Não foi possível abrir essa imagem.")
            return
        # A photo of many megapixels would only slow the camera down.
        if max(image.width(), image.height()) > 2560:
            image = image.scaled(2560, 2560, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._change(background="own", own_background=image)
        self._show_own_background()

    def _show_own_background(self) -> None:
        own = self.session.look.own_background
        tile = self.tiles["background:own"]
        if own:
            tile.setIcon(QIcon(QPixmap.fromImage(studio.scenes.cover(own, *studio.THUMBNAIL))))
        else:
            tile.setIcon(icon("plus"))

    # Photo and video

    def ask_photo(self) -> None:
        if self.countdown.isActive():
            self.countdown.stop()
            self.preview.count = ""
            self.preview.update()
            return
        self._count = self.delay.currentData()
        if not self._count:
            self.take_photo()
            return
        self.preview.count = str(self._count)
        self.countdown.start()

    def _tick(self) -> None:
        self._count -= 1
        self.preview.count = str(self._count) if self._count else ""
        if not self._count:
            self.countdown.stop()
            self.take_photo()

    def take_photo(self) -> None:
        if self.latest is None:
            return
        image = self.latest
        path = new_file(self.folder, "foto", ".jpg")
        self.preview.flash = True
        self.preview.update()
        QTimer.singleShot(120, self, self._end_flash)
        if image.save(str(path), "JPG", 93):
            self.capture_saved.emit(path)
        else:
            path.unlink(missing_ok=True)
            toast(self, "Não foi possível salvar a foto. Confira o espaço em disco.")

    def _end_flash(self) -> None:
        self.preview.flash = False
        self.preview.update()

    def toggle_recording(self) -> None:
        if self.recorder.recording:
            self.recorder.stop()
        elif self.latest is not None and not self.recorder.busy:
            self.recorder.start(new_file(self.folder, "video", ".mp4"), self.latest, sound=self.sound.isChecked())
            self.clock.start()
        self._show_sign()

    def _video_ready(self, path: Path) -> None:
        self._show_sign()
        self.capture_saved.emit(path)

    def _captured(self, path: Path) -> None:
        if self.section_buttons["captures"].isChecked():
            self.list_captures()
        show = getattr(self.window(), "toast", None)
        if show:
            show("Vídeo salvo" if path.suffix == ".mp4" else "Foto salva", "Abrir", lambda: self.open_file(path))

    # Captures

    def list_captures(self) -> None:
        clear_layout(self.captures)
        pending = self.recorder.path
        found = [
            path
            for path in self.folder.glob("*")
            if path.suffix in {".jpg", ".mp4"} and path != pending
        ]
        found.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        if not found:
            self.captures.addWidget(label("As fotos e os vídeos que você fizer aparecem aqui."))
        for path in found[:SHOWN_CAPTURES]:
            self.captures.addWidget(self._capture_row(path))
        if len(found) > SHOWN_CAPTURES:
            self.captures.addWidget(label(f"Mais {len(found) - SHOWN_CAPTURES} na pasta."))
        self.captures.addStretch(1)

    def _capture_row(self, path: Path) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        video = path.suffix == ".mp4"
        picture = label("", wrap=False)
        picture.setFixedSize(80, 45)
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if video:
            picture.setPixmap(icon("play").pixmap(26, 26))
        else:
            reader = QImageReader(str(path))
            reader.setScaledSize(reader.size().scaled(80, 45, Qt.AspectRatioMode.KeepAspectRatio))
            picture.setPixmap(QPixmap.fromImage(reader.read()))
        day, clock = path.stem.split("-", 1)[-1][:10], path.stem.split("-")[-1]
        if len(day) == 10 and clock.isdigit() and len(clock) == 6:
            when = f"{day[8:]}/{day[5:7]} às {clock[:2]}:{clock[2:4]}"
        else:
            when = path.stem
        name = ElidedLabel(f"{'Vídeo' if video else 'Foto'} de {when}", "TaskTitle")
        layout = row(
            picture,
            name,
            button("", lambda: self.open_file(path), "right", tooltip="Abrir"),
            button("", lambda: self.delete_capture(path), "delete", danger=True, tooltip="Mover para a Lixeira"),
            spacing=6,
        )
        layout.setStretch(1, 1)
        layout.setContentsMargins(8, 6, 6, 7)
        frame.setLayout(layout)
        return frame

    def open_file(self, path: Path) -> None:
        if not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            toast(self, "Não foi possível abrir o arquivo.")

    def open_folder(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def delete_capture(self, path: Path) -> None:
        def run() -> None:
            if path.exists() and not QFile.moveToTrash(str(path)):
                toast(self, "Não foi possível mover para a Lixeira.")
            self.list_captures()

        confirm(self, "Mover para a Lixeira?", f"{path.name} vai para a Lixeira do Windows.", "Mover", run)
