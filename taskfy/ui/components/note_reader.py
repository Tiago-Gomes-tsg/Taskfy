"""A note formatted for reading, with the links between notes, the tags, the pictures and the tasks of Obsidian."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QImageReader,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import QFrame, QTextBrowser

from taskfy.core.text import fold
from taskfy.core.vault import Vault
from taskfy.core.vault_text import NOTE, PICTURE, TAGGED, Heading, to_markdown
from taskfy.ui.components.message_view import FEATURES
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import open_site

WIDEST = 640
NO_MARKER = QTextBlockFormat.MarkerType.NoMarker


class NoteReader(QTextBrowser):
    """It only opens pictures that are inside the vault. Anything else a note asks for is not loaded."""

    note_requested = Signal(str)  # As written in the link, with the heading after '#'.
    tag_requested = Signal(str)
    task_toggled = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("MessageText")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setOpenLinks(False)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setAccessibleName("Nota")
        self.document().setDocumentMargin(4)
        self.anchorClicked.connect(self._follow)
        self._pictures: list[tuple[Path, int]] = []

    def show_note(self, vault: Vault, path: str, text: str) -> None:
        self._pictures = []

        def picture(target: str, width: int) -> int | None:
            if not (found := vault.image(target, path)):
                return None
            self._pictures.append((found, width))
            return len(self._pictures) - 1

        # The document keeps a picture by its name, and the names begin again in each note.
        self.document().clear()
        self.document().setMarkdown(to_markdown(text, picture), FEATURES)
        self._dress()

    def _dress(self) -> None:
        links, codes, strange = [], [], []
        block = self.document().begin()
        while block.isValid():
            if block.blockFormat().nonBreakableLines():
                codes.append(block.position())
            pieces = block.begin()
            while not pieces.atEnd():
                piece = pieces.fragment()
                form = piece.charFormat()
                if form.isImageFormat():
                    if not form.toImageFormat().name().startswith(PICTURE):
                        strange.append((piece.position(), piece.length()))
                elif form.isAnchor():
                    links.append((piece.position(), piece.length()))
                pieces += 1
            block = block.next()
        cursor = QTextCursor(self.document())
        color = QTextCharFormat()
        color.setForeground(QColor(theme.color("accent")))
        for start, length in links:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(color)
        block = self.document().begin()
        while block.isValid():
            form = block.blockFormat()
            if block.textList() is None and not form.nonBreakableLines() and not QTextCursor(block).currentTable():
                level = form.headingLevel()
                form.setTopMargin(14 if level and block.position() else 0)
                form.setBottomMargin(4 if level else 8)
                QTextCursor(block).setBlockFormat(form)
            block = block.next()
        for start in codes:
            cursor.setPosition(start)
            form = cursor.blockFormat()
            form.setNonBreakableLines(False)
            form.setBackground(QColor(theme.color("surface_2")))
            cursor.setBlockFormat(form)
        # Qt opens the file of a picture by itself, even one in another computer.
        for start, length in reversed(strange):
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText("[imagem]" * length, QTextCharFormat())

    def loadResource(self, kind: int, url: QUrl) -> object:  # noqa: N802
        if kind != QTextDocument.ResourceType.ImageResource.value:
            return b""  # Without an answer, Qt looks for the file by itself.
        blank = QImage(1, 1, QImage.Format.Format_ARGB32)
        blank.fill(Qt.GlobalColor.transparent)
        number = url.toString().removeprefix(PICTURE)
        if not number.isdigit() or int(number) >= len(self._pictures):
            return blank
        path, width = self._pictures[int(number)]
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        widest = min(width or size.width(), WIDEST)
        if size.isValid() and size.width() > widest:
            reader.setScaledSize(QSize(widest, max(1, round(size.height() * widest / size.width()))))
        found = reader.read()
        return blank if found.isNull() else found

    def go_to(self, headings: tuple[Heading, ...], index: int) -> None:
        """Scroll to a heading. Its position is the guide, and its text corrects it."""
        blocks = []
        block = self.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel():
                blocks.append(block)
            block = block.next()
        same = [item for item in blocks if fold(item.text().strip()) == fold(headings[index].text)]
        before = sum(fold(item.text) == fold(headings[index].text) for item in headings[:index])
        if before < len(same):
            chosen = same[before]
        elif index < len(blocks):
            chosen = blocks[index]
        else:
            return
        top = self.document().documentLayout().blockBoundingRect(chosen).top()
        self.verticalScrollBar().setValue(int(top))

    def _follow(self, url: QUrl) -> None:
        address = url.toString(QUrl.ComponentFormattingOption.FullyEncoded)
        if address.startswith(NOTE):
            self.note_requested.emit(unquote(address.removeprefix(NOTE)))
        elif address.startswith(TAGGED):
            self.tag_requested.emit(unquote(address.removeprefix(TAGGED)))
        else:
            open_site(url.toString())

    def _task_at(self, point) -> int | None:
        block = self.cursorForPosition(point).block()
        if block.blockFormat().marker() == NO_MARKER:
            return None
        start = self.cursorRect(QTextCursor(block))
        if not (start.left() - 30 <= point.x() < start.left() and start.top() <= point.y() <= start.bottom()):
            return None
        count = 0
        while (block := block.previous()).isValid():
            count += block.blockFormat().marker() != NO_MARKER
        return count

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self.textCursor().hasSelection():
            task = self._task_at(event.position().toPoint())
            if task is not None:
                self.task_toggled.emit(task)
                return
        super().mouseReleaseEvent(event)
