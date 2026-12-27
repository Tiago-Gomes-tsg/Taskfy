from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QComboBox, QGridLayout, QPushButton, QVBoxLayout, QWidget

from taskfy.core.services.gym_service import NO_DRAWING, Drawing, drawing_by_name, drawings
from taskfy.ui.components.widgets import button, label, open_modal, row
from taskfy.ui.themes import theme

SMALL = 160
CREDIT = "Desenho de Everkinetic e Bryl Lim, licença CC BY-SA 4.0"


@lru_cache(maxsize=48)
def _tinted(drawing: Drawing, position: int, side: int, tint: str) -> QImage:
    """One position, in the colour of the text. The file has them side by side, in white over nothing."""
    sheet = QImage(str(drawing.path))
    square = sheet.height()
    picture = sheet.copy(position * square, 0, square, square).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    picture = picture.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    painter = QPainter(picture)
    if side < SMALL:  # The thin lines fade when they shrink.
        thin = picture.copy()
        for _time in range(2):
            painter.drawImage(0, 0, thin)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(picture.rect(), QColor(tint))
    painter.end()
    return picture


@lru_cache(maxsize=256)
def positions(drawing: Drawing) -> int:
    size = QImage(str(drawing.path)).size()
    return size.width() // size.height() if size.height() else 0


class DrawingView(QPushButton):
    """The positions of an exercise, side by side. As a button, a click shows them large."""

    EDGE = 3

    def __init__(self, drawing: Drawing, side: int, name: str = "", shown: range | None = None):
        super().__init__()
        self.setObjectName("PhotoButton")
        self.drawing, self.side = drawing, side
        self.shown = shown or range(positions(drawing))
        self.setFixedSize(self.sizeHint())
        self.setAccessibleName(f"Como fazer {name or drawing.name}: {drawing.about}")
        if name:
            self.setToolTip("Ver o movimento")
            self.clicked.connect(lambda: show_drawing(self, drawing, name))
        else:
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.side * len(self.shown) + 2 * self.EDGE, self.side + 2 * self.EDGE)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - the style of the theme takes away the fixed size.
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        for place, position in enumerate(self.shown):
            picture = _tinted(self.drawing, position, round(self.side * self.devicePixelRatioF()), theme.color("text"))
            painter.drawImage(QRect(self.EDGE + place * self.side, self.EDGE, self.side, self.side), picture)
        painter.end()


def titles(drawing: Drawing) -> tuple[str, ...]:
    if positions(drawing) == 1:
        return ("Fique nesta posição",)
    return ("Posição 1", "Posição 2") if drawing.turns else ("Início", "Fim")


def show_drawing(source: QWidget, drawing: Drawing, name: str) -> None:
    dialog = QWidget()
    dialog.setObjectName("InlineModal")
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 14, 18, 18)
    layout.addLayout(row(label(name, "DialogTitle", wrap=False), 1, button("", lambda: overlay.close(), "close", tooltip="Fechar")))
    room, grid = source.window().size(), QGridLayout()
    names = titles(drawing)
    side = max(120, min(360, (room.width() - 140) // len(names), room.height() - 260))
    for column, title in enumerate(names):
        grid.addWidget(DrawingView(drawing, side, shown=range(column, column + 1)), 0, column)
        grid.addWidget(label(title, "SectionTitle", wrap=False), 1, column, Qt.AlignmentFlag.AlignHCenter)
    layout.addLayout(grid)
    about = drawing.about[0].upper() + drawing.about[1:]
    layout.addWidget(label(about if name == drawing.name else f"{drawing.name}. {about}", ""))
    layout.addWidget(label(CREDIT))
    overlay = open_modal(source, dialog)


class DrawingPicker(QWidget):
    """Which drawing shows an exercise. By itself, it is the one with the same name."""

    SIDE = 84

    def __init__(self, chosen: str = "", name: str = ""):
        super().__init__()
        self.choice = QComboBox()
        self.choice.setAccessibleName("Desenho do movimento")
        same = drawing_by_name(name)
        self.choice.addItem(f"Pelo nome: {same.name if same else 'nenhum'}", "")
        self.choice.addItem("Sem desenho", NO_DRAWING)
        for item in sorted(drawings().values(), key=lambda item: item.name):
            self.choice.addItem(item.name, item.key)
        self.choice.setCurrentIndex(max(0, self.choice.findData(chosen)))
        self.same, self.view = same, None
        self.place = QVBoxLayout(self)
        self.place.setContentsMargins(0, 0, 0, 0)
        self.place.addWidget(self.choice)
        self.setFocusProxy(self.choice)
        self.choice.currentIndexChanged.connect(self._show)
        self._show()

    def key(self) -> str:
        return self.choice.currentData()

    def follow(self, name: str) -> None:
        """The name is being typed in the same form."""
        self.same = drawing_by_name(name)
        self.choice.setItemText(0, f"Pelo nome: {self.same.name if self.same else 'nenhum'}")
        self._show()

    def _show(self) -> None:
        if self.view:
            self.view.hide()
            self.view.deleteLater()
        drawing = drawings().get(self.key()) or (self.same if not self.key() else None)
        self.view = DrawingView(drawing, self.SIDE) if drawing else None
        if self.view:
            self.place.addWidget(self.view)
