"""How one message of a conversation with an agent is shown."""

from __future__ import annotations

from math import ceil

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QImage,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget

from taskfy.core.models.entities import AgentMessage
from taskfy.ui.components.widgets import ElidedLabel, button, label, row
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme

FEATURES = QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML


class MarkdownText(QTextBrowser):
    """Formatted text as tall as its content. It loads no images or files: the text comes from an AI."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("MessageText")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setOpenLinks(False)
        self.anchorClicked.connect(self._open_link)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        links, pictures = [], []
        self.document().setMarkdown(text, FEATURES)
        # Long lines of code wrap instead of being cut.
        cursor = QTextCursor(self.document())
        while True:
            block = cursor.blockFormat()
            if block.nonBreakableLines():
                block.setNonBreakableLines(False)
                cursor.setBlockFormat(block)
            pieces = cursor.block().begin()
            while not pieces.atEnd():
                piece = pieces.fragment()
                if piece.charFormat().isAnchor():
                    links.append((piece.position(), piece.length()))
                if piece.charFormat().isImageFormat():
                    pictures.append((piece.position(), piece.length()))
                pieces += 1
            if not cursor.movePosition(QTextCursor.MoveOperation.NextBlock):
                break
        color = QTextCharFormat()
        color.setForeground(QColor(theme.color("accent")))
        for start, length in links:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(color)
        # Qt opens the file of a picture by itself, even one in another computer. The words around it stay.
        for start, length in reversed(pictures):
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText("[imagem]" * length, QTextCharFormat())

    def loadResource(self, kind: int, _url: QUrl) -> object:  # noqa: N802
        # Without an answer, Qt looks for the file by itself.
        return QImage(1, 1, QImage.Format.Format_ARGB32) if kind == QTextDocument.ResourceType.ImageResource.value else b""

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()  # The conversation scrolls, not the message.

    def _fit(self, *_args) -> None:
        self.setFixedHeight(max(20, ceil(self.document().size().height()) + 2))

    @staticmethod
    def _open_link(url: QUrl) -> None:
        if url.scheme() in {"http", "https"}:
            QDesktopServices.openUrl(url)


def selectable(text: str, name: str) -> QLabel:
    widget = label(text, name)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


class UserMessage(QFrame):
    def __init__(self, message: AgentMessage, parent=None):
        super().__init__(parent)
        self.setObjectName("UserMessage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 10)
        layout.setSpacing(2)
        layout.addWidget(label("Você", "GroupTitle", wrap=False))
        layout.addWidget(selectable(message.text, "MessageText"))


class AgentText(QWidget):
    def __init__(self, author: str, text: str, by: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 2, 14, 4)
        layout.setSpacing(4)
        layout.addWidget(label(author, "GroupTitle", wrap=False))
        self.body = MarkdownText(text)
        layout.addWidget(self.body)
        if by:
            layout.addWidget(label(f"Respondido por {by}", "Muted"))


class ToolStep(QWidget):
    """One action of the agent in one line. The details open with a click."""

    def __init__(self, message: AgentMessage, parent=None):
        super().__init__(parent)
        self.title = ElidedLabel("", "Muted")
        self.toggle = button("", self._toggle, "right", tooltip="Ver detalhes")
        self.detail = selectable("", "CodeText")
        self.detail.hide()
        header = row(self.toggle, self.title, spacing=4)
        header.setStretch(1, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 0, 14, 0)
        layout.setSpacing(2)
        layout.addLayout(header)
        layout.addWidget(self.detail)
        self.set_message(message)

    def set_message(self, message: AgentMessage) -> None:
        self.title.setText(message.text)
        self.detail.setText(message.detail)
        self.toggle.setEnabled(bool(message.detail))

    def _toggle(self) -> None:
        showing = self.detail.isHidden()
        self.detail.setVisible(showing)
        self.toggle.setIcon(icon("down" if showing else "right"))
        self.toggle.setToolTip("Esconder detalhes" if showing else "Ver detalhes")
        self.toggle.setAccessibleName(self.toggle.toolTip())


class ErrorText(QWidget):
    def __init__(self, message: AgentMessage, parent=None):
        super().__init__(parent)
        text = selectable(message.text, "GroupTitle")
        text.setProperty("tone", "danger")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 2, 14, 2)
        layout.addWidget(text)
