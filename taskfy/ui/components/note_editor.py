"""Where a note is written: colours for the Markdown, and the names of the other notes after '[['."""

from __future__ import annotations

import re

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QCompleter, QPlainTextEdit

from taskfy.core.vault_text import CODE, FENCE, HEADING, LINK, TAG, WIKI
from taskfy.ui.themes import theme

ITEM = re.compile(r"^(\s*)(?:([-*+])|(\d+)([.)]))\s+(\[.\]\s+)?")
OPEN_LINK = re.compile(r"\[\[([^\[\]|#\n]*)$")


class Colors(QSyntaxHighlighter):
    def highlightBlock(self, text: str) -> None:  # noqa: N802
        fence = FENCE.match(text)
        inside = self.previousBlockState() == 1
        if inside or fence:
            self.setFormat(0, len(text), self._form("muted"))
            closes = inside and fence and not text.strip(" >`~")
            self.setCurrentBlockState(0 if closes else 1)
            return
        self.setCurrentBlockState(0)
        if HEADING.match(text):
            self.setFormat(0, len(text), self._form("text", bold=True))
        for found in re.finditer(r"(\*\*|__)(?=\S).+?(?<=\S)\1", text):
            self.setFormat(found.start(), found.end() - found.start(), self._form("text", bold=True))
        for rule in (LINK, WIKI, TAG):
            for found in rule.finditer(text):
                self.setFormat(found.start(), found.end() - found.start(), self._form("accent"))
        for found in CODE.finditer(text):
            self.setFormat(found.start(), found.end() - found.start(), self._form("muted"))

    @staticmethod
    def _form(color: str, *, bold: bool = False) -> QTextCharFormat:
        form = QTextCharFormat()
        form.setForeground(QColor(theme.color(color)))
        if bold:
            form.setFontWeight(QFont.Weight.Bold)
        return form


class NoteEditor(QPlainTextEdit):
    link_followed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Texto da nota")
        self.setPlaceholderText("Escreva em Markdown. [[ liga a outra nota e # cria uma etiqueta.")
        self.colors = Colors(self.document())
        self._names = QStringListModel(self)
        self.completer = QCompleter(self._names, self)
        self.completer.setWidget(self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.completer.setMaxVisibleItems(8)
        self.completer.activated.connect(self._complete)
        self.textChanged.connect(self._suggest)

    def set_names(self, names: list[str]) -> None:
        if names != self._names.stringList():
            self._names.setStringList(names)

    def go_to_line(self, line: int) -> None:
        cursor = QTextCursor(self.document().findBlockByNumber(line))
        self.moveCursor(QTextCursor.MoveOperation.End)  # So that the line ends up at the top.
        self.setTextCursor(cursor)
        self.setFocus()

    def _before(self) -> str:
        cursor = self.textCursor()
        return cursor.block().text()[: cursor.positionInBlock()]

    def _suggest(self) -> None:
        found = OPEN_LINK.search(self._before()) if self.hasFocus() else None
        popup = self.completer.popup()
        if not found:
            popup.hide()
            return
        self.completer.setCompletionPrefix(found.group(1))
        if not self.completer.completionCount():
            popup.hide()
            return
        popup.setStyleSheet(theme.sheet())
        popup.setCurrentIndex(self.completer.completionModel().index(0, 0))
        place = self.cursorRect()
        place.setWidth(300)
        self.completer.complete(place)

    def _complete(self, name: str) -> None:
        found = OPEN_LINK.search(self._before())
        if not found:
            return
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(found.group(1)))
        after = cursor.block().text()[self.textCursor().positionInBlock() :]
        cursor.insertText(name if after.startswith("]]") else f"{name}]]")
        if after.startswith("]]"):
            cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, 2)
        self.setTextCursor(cursor)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if self.completer.popup().isVisible() and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab, Qt.Key.Key_Escape):
            event.ignore()  # The list answers it.
            return
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_B, Qt.Key.Key_I):
            self._around("**" if key == Qt.Key.Key_B else "*")
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() and self._next_item():
            return
        super().keyPressEvent(event)

    def _around(self, mark: str) -> None:
        cursor = self.textCursor()
        chosen = cursor.selectedText()
        cursor.insertText(f"{mark}{chosen}{mark}")
        if not chosen:
            cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.MoveAnchor, len(mark))
            self.setTextCursor(cursor)

    def _next_item(self) -> bool:
        """Enter goes on with a list, and leaves it when the item is empty."""
        cursor = self.textCursor()
        found = ITEM.match(cursor.block().text())
        if not found or cursor.hasSelection() or cursor.positionInBlock() < found.end():
            return False
        if not cursor.block().text()[found.end() :].strip():
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
            return True
        mark = found.group(2) or f"{int(found.group(3)) + 1}{found.group(4)}"
        cursor.insertText(f"\n{found.group(1)}{mark} {'[ ] ' if found.group(5) else ''}")
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        return True

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            cursor = self.cursorForPosition(event.position().toPoint())
            for found in WIKI.finditer(cursor.block().text()):
                if found.start() <= cursor.positionInBlock() <= found.end():
                    self.link_followed.emit(found.group(2).strip() + (found.group(3) or ""))
                    return
        super().mouseReleaseEvent(event)
