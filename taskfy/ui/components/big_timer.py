from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from taskfy.ui.components.widgets import button, label, row
from taskfy.ui.fonts import safe_widget_font
from taskfy.ui.themes import theme


class BigTime(QWidget):
    """The time as large as the place allows."""

    def __init__(self):
        super().__init__()
        self.text = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_time(self, text: str) -> None:
        self.text = text
        self.setAccessibleName(text)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        font = safe_widget_font(self, 100, bold=True)
        if theme.is_hologram():
            font.setFamily("Consolas")
        taken = QFontMetrics(font).size(0, self.text)
        font.setPointSize(max(20, int(100 * min(0.8 * self.width() / max(1, taken.width()), 0.8 * self.height() / taken.height(), 3))))
        painter.setFont(font)
        painter.setPen(QColor(theme.color("primary" if theme.is_hologram() else "text")))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)


class BigTimer(QWidget):
    """The timer alone on the whole screen. Closing it does not stop the time."""

    pause_requested, finish_requested = Signal(), Signal()

    def __init__(self, source: QWidget, title: str):
        super().__init__(source.window(), Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setObjectName("BigTimer")
        self.setStyleSheet(theme.sheet() + f"\n#BigTimer {{ background: {theme.color('bg')}; }}")
        self.setWindowTitle(title)
        self.time, self.note = BigTime(), label("", "SectionTitle", wrap=False)
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pause = button("Pausar", self.pause_requested.emit, "pause")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 32)
        layout.addLayout(row(label(title, "DialogTitle", wrap=False), 1, button("Sair da tela cheia", self.close, "close")))
        layout.addWidget(self.time, 1)
        layout.addWidget(self.note)
        layout.addSpacing(24)
        layout.addLayout(row(1, self.pause, button("Terminar", self.finish_requested.emit, "check", primary=True), 1))
        QShortcut(QKeySequence("Escape"), self).activated.connect(self.close)

    def show_time(self, text: str, note: str, paused: bool) -> None:
        self.time.show_time(text)
        self.note.setText(note)
        self.pause.setText("Continuar" if paused else "Pausar")
