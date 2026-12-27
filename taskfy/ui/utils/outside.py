"""What came from outside, such as the subject of a mail or an address of another device, on the screen."""

from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from taskfy.core.file_validation import ALLOWED_BOOK_EXTENSIONS, is_far


def plain_tip(text: str) -> str:
    """The same text for a tooltip. Qt would obey tags in it, and a picture could be asked of another computer."""
    if "<" not in text and "&" not in text:
        return text
    return f"<span>{escape(text)}</span>".replace("\n", "<br>")


def open_site(address: str) -> None:
    """Only pages. Any other address could open a program or a file of this computer."""
    if (url := QUrl(address)).scheme() in {"https", "http"}:
        QDesktopServices.openUrl(url)


def open_book_file(parent, path: str) -> None:
    """In the program of this computer for it. A stored path could be of a program, or of another computer."""
    from taskfy.ui.components.widgets import toast

    if is_far(path) or Path(path).suffix.lower() not in ALLOWED_BOOK_EXTENSIONS or not Path(path).is_file():
        toast(parent, "O arquivo deste livro não está neste computador.")
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
