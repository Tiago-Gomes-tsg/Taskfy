"""The eye that goes with the user through every page.

It looks for a place where it covers nothing: first where the user left it, then the nearest free one. When the
content below it changes, it moves away. On a page without any free place it becomes faint and lets the mouse through.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QFrame,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QTabBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui import motion
from taskfy.ui.agent_state import IDLE, WAITING, AgentState
from taskfy.ui.components.agent_eye import AgentEye
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.widgets import Panel
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import plain_tip

EVERYWHERE = "ui.eye"
PLACE = "ui.eye_place"  # Where the user left it: two parts of a whole, from the top left.
SMALL, TIGHT, TALKING = QSize(132, 66), QSize(100, 50), QSize(244, 164)
STEP = 14
EDGE = 10
DETOUR = 3  # How many pixels it goes farther to cover one point less.
WALK_MS = 480
LOOK_MS = 700
CONTROLS = (
    QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTabBar, QTextEdit,
)  # fmt: skip
CONTROL, TEXT, DRAWING, CARD = 100_000, 40, 10, 1


def covers(page: QWidget, area: QRect):
    """How bad it is to cover each part of an area of a page, in squares of `STEP`."""
    import numpy as np

    grid = np.zeros((area.height() // STEP + 1, area.width() // STEP + 1), np.int64)

    def fill(place: QRect, cost: int) -> None:
        if place.isValid():
            top, left = (place.top() - area.top()) // STEP, (place.left() - area.left()) // STEP
            part = grid[top : (place.bottom() - area.top()) // STEP + 1, left : (place.right() - area.left()) // STEP + 1]
            np.maximum(part, cost, out=part)

    def look(widget: QWidget, corner: QPoint, seen: QRect) -> None:
        for child in widget.children():
            if not isinstance(child, QWidget) or child.isHidden() or child.isWindow():
                continue
            spot = corner + child.pos()
            place = seen.intersected(QRect(spot, child.size()))
            if place.isEmpty():
                continue
            if isinstance(child, CONTROLS) or _opens(child):
                fill(place, CONTROL)
                continue
            if isinstance(child, QAbstractItemView):
                fill(place.intersected(_items(child).translated(spot)), CONTROL)
                continue
            if isinstance(child, QLabel):
                fill(place.intersected(_written(child).translated(spot)), TEXT)
            elif "paintEvent" in vars(type(child)) and not isinstance(child, Panel):
                fill(place, DRAWING)
            elif isinstance(child, Panel):
                fill(place, CARD)
            look(child, spot, place)

    look(page, QPoint(), area)
    return grid


def free_spot(grid, area: QRect, size: QSize, home: QPoint) -> tuple[QPoint, int]:
    """The place nearest to `home` where something of this size covers the least, and how bad it is there."""
    import numpy as np

    # As sums, so that any rectangle is four numbers.
    covered = np.pad(grid.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    wide, tall = -(-size.width() // STEP), -(-size.height() // STEP)
    costs = covered[tall:, wide:] - covered[:-tall, wide:] - covered[tall:, :-wide] + covered[:-tall, :-wide]
    down, across = np.mgrid[: costs.shape[0], : costs.shape[1]] * STEP
    far = np.hypot(across - home.x(), down - home.y())
    row, column = np.unravel_index(np.argmin(costs * float(DETOUR) + far), costs.shape)
    spot = area.topLeft() + QPoint(
        min(int(column) * STEP, area.width() - size.width()),
        min(int(row) * STEP, area.height() - size.height()),
    )
    return spot, int(costs[row, column])


def _opens(widget: QWidget) -> bool:
    """A card that answers to a click."""
    return widget.testAttribute(Qt.WidgetAttribute.WA_SetCursor) and widget.cursor().shape() == Qt.CursorShape.PointingHandCursor


def _items(view: QAbstractItemView) -> QRect:
    """The part of a list that has items, with its header."""
    port = view.viewport()
    for y in range(port.height() - 1, 0, -STEP):
        if any(view.indexAt(QPoint(x, y)).isValid() for x in (8, port.width() // 2, port.width() - 8)):
            return QRect(0, 0, view.width(), port.y() + y + STEP)
    return QRect(0, 0, view.width(), port.y())


def _written(label: QLabel) -> QRect:
    """The part of a label that has something. Most of them are wider than their text."""
    area = label.contentsRect()
    if not label.text():
        return area if not label.pixmap().isNull() else QRect()
    flags = int(label.alignment()) | (int(Qt.TextFlag.TextWordWrap) if label.wordWrap() else 0)
    return label.fontMetrics().boundingRect(area, flags, label.text())


class Companion(QFrame):
    clicked = Signal()
    teased = Signal()  # The user asked for the threat mode.

    def __init__(self, shell: QWidget, stack: QWidget, state: AgentState, settings):
        super().__init__(shell)
        self.stack, self.state, self.settings = stack, state, settings
        self.setObjectName("Companion")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Without the keyboard focus: it would land here whenever a page closes. The sidebar opens the same page.
        self.eye = AgentEye(state, line=6, caption=False)
        self.eye.setMinimumSize(0, 0)
        self.eye.slowest = 260
        self.eye.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.addWidget(self.eye)
        self._talking = False
        self._accepted = 0  # What it knowingly covers.
        self._goal = QPoint()
        self._walk = None
        self._held: QPoint | None = None
        self._dragged = False
        self._watch = QTimer(self, interval=LOOK_MS)
        self._watch.timeout.connect(self._look_below)
        self._settle = QTimer(self, singleShot=True, interval=60)
        self._settle.timeout.connect(self.review)
        self._fit(SMALL)
        stack.installEventFilter(self)
        state.changed.connect(self.review)
        self.hide()

    # When it shows

    def arrive(self) -> None:
        """Another page opened. Its layout is only ready a moment later."""
        self._settle.start()

    def review(self) -> None:
        state = self.state
        self._talking = state.state == WAITING or (state.source == "voice" and state.state != IDLE)
        wanted = self._talking or self.settings.get_bool(EVERYWHERE, True)
        page = self.stack.currentWidget()
        # Over the screen of another computer it would take the clicks that go there.
        if not wanted or self._page_has_eye() or getattr(page, "shows_other_screen", False):
            self._watch.stop()
            self.hide()
            return
        text = f"{state.name}: {self.eye.text()}"
        self.setToolTip(plain_tip(f"{text}. Clique para conversar, arraste para mudar de lugar."))
        self.setAccessibleName(f"{text}. Abrir a conversa")
        if self.property("talking") != self._talking:
            self.setProperty("talking", self._talking)
            self.style().unpolish(self)
            self.style().polish(self)
        was_hidden = self.isHidden()
        self.show()
        self._find_place(walk=not was_hidden)
        if self._talking or not self._dialog_open():
            self.raise_()
        self._watch.start()

    def _page_has_eye(self) -> bool:
        page = self.stack.currentWidget()
        return page is not None and any(eye.isVisibleTo(page) for eye in page.findChildren(AgentEye))

    def _dialog_open(self) -> bool:
        return any(dialog.isVisible() for dialog in self.parentWidget().findChildren(ModalOverlay))

    # Where it is

    def _fit(self, size: QSize) -> None:
        if self.size() != size:
            self.setFixedSize(size)
            self.eye.wear(*{SMALL: (6, False), TIGHT: (5, False), TALKING: (9, True)}[size])

    def _area(self) -> QRect:
        return self.stack.geometry().adjusted(EDGE, EDGE, -EDGE, -EDGE)

    def _home(self, area: QRect, size: QSize) -> QPoint:
        try:
            across, down = (min(1.0, max(0.0, float(part))) for part in self.settings.get(PLACE, "").split(","))
        except ValueError:
            across = down = 1.0
        return area.topLeft() + QPoint(
            round(across * max(0, area.width() - size.width())), round(down * max(0, area.height() - size.height()))
        )

    def _find_place(self, *, walk: bool) -> None:
        area, page = self._area(), self.stack.currentWidget()
        if self._held is not None or page is None or area.width() < 200 or area.height() < 150:
            return
        if self._talking:  # It has something to say, so it goes home and may cover the page.
            self._fit(TALKING)
            self._see_through(False)
            self._accepted = 10**9
            self._go(self._home(area, TALKING), walk)
            return
        covered = covers(page, area.translated(-self.stack.pos()))
        for size in (SMALL, TIGHT):
            spot, cost = free_spot(covered, area, size, self._home(area, size) - area.topLeft())
            if cost < CONTROL:
                break
        self._fit(size)
        self._accepted = cost
        self._see_through(cost >= CONTROL)
        self._go(spot, walk)

    def _see_through(self, wanted: bool) -> None:
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, wanted)
        if self.eye.faint != wanted:
            self.eye.faint = wanted
            self.eye.update()

    def _go(self, spot: QPoint, walk: bool) -> None:
        if spot == self._goal and (self._walk or self.pos() == spot):
            return
        self._goal, start = spot, self.pos()
        self._stop()
        if not walk or not motion.on() or (spot - start).manhattanLength() < STEP:
            self.move(spot)
            return

        def step(part: float) -> None:
            self.move(start + (spot - start) * part)

        def done() -> None:
            self._walk = None

        self._walk = motion.tween(self, WALK_MS, step, done)

    def _stop(self) -> None:
        if self._walk:
            self._walk.stop()
            self._walk = None

    def _cost_here(self) -> int:
        return int(covers(self.stack.currentWidget(), self.geometry().translated(-self.stack.pos())).sum())

    def _look_below(self) -> None:
        """The page scrolled, or something new appeared under the eye."""
        if self._talking or self._walk or self._held is not None or not self.isVisible() or not self.window().isActiveWindow():
            return
        if self._page_has_eye():
            self.review()
        elif not self._dialog_open() and (self.eye.faint or self._cost_here() > max(0, self._accepted)):
            self._find_place(walk=True)

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self._settle.start()
        return False

    # The mouse

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        # It never stands between the mouse and a button, even before it had time to move.
        if not self._talking and self._cost_here() >= CONTROL:
            self._see_through(True)
            self._find_place(walk=True)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._stop()
            self._held, self._dragged = event.position().toPoint(), False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._held is None:
            return
        away = event.position().toPoint() - self._held
        if self._dragged or away.manhattanLength() > 8:
            self._dragged = True
            area, spot = self._area(), self.pos() + away
            self.move(
                max(area.left(), min(area.right() - self.width(), spot.x())),
                max(area.top(), min(area.bottom() - self.height(), spot.y())),
            )

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._held is None:
            return
        self._held = None
        if self._dragged:
            area = self._area()
            free = max(1, area.width() - self.width()), max(1, area.height() - self.height())
            spot = self.pos() - area.topLeft()
            self.settings.set(PLACE, f"{spot.x() / free[0]:.4f},{spot.y() / free[1]:.4f}")
            self._find_place(walk=True)
        elif self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.setStyleSheet(theme.sheet())
        menu.addAction("Conversar", self.clicked.emit)
        menu.addAction("Provocar", self.teased.emit)
        menu.addAction("Voltar para o canto", self._go_home)
        menu.addAction("Esconder o olho", self._leave)
        menu.exec(event.globalPos())

    def _go_home(self) -> None:
        self.settings.set(PLACE, "")
        self._find_place(walk=True)

    def _leave(self) -> None:
        self.settings.set_bool(EVERYWHERE, False)
        self.review()
        self.window().toast("O olho volta em Configurações, Sua IA.")
