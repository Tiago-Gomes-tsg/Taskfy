from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskfy.integrations.system import neighbours

OTHER = "S-1-5-21-1-2-3-1005"


@pytest.fixture()
def shared(monkeypatch):
    monkeypatch.setattr(neighbours, "others", lambda: {OTHER})


@pytest.mark.parametrize(("who", "expected"), [
    ({"S-1-5-18", "S-1-5-32-544"}, False), ({"S-1-5-11"}, True), ({"S-1-1-0"}, True), ({OTHER}, True), (None, False),
])  # fmt: skip
def test_who_can_read(shared, monkeypatch, tmp_path, who, expected):
    monkeypatch.setattr(neighbours, "readers", lambda _folder: who)
    assert neighbours.open_to_others(tmp_path) is expected


def test_nobody_else_means_no_warning(monkeypatch, tmp_path):
    monkeypatch.setattr(neighbours, "others", set)
    monkeypatch.setattr(neighbours, "readers", lambda _folder: {"S-1-1-0"})
    assert not neighbours.open_to_others(tmp_path)


@pytest.mark.skipif(sys.platform != "win32", reason="the permissions of Windows")
def test_the_real_permissions_of_windows(shared, tmp_path):
    folder = tmp_path / "Notas"
    folder.mkdir()
    me = neighbours._own_sid()

    def rules(*words: str) -> None:
        subprocess.run(["icacls", str(folder), *words], check=True, capture_output=True)

    rules("/inheritance:r", "/grant:r", f"*{me}:(OI)(CI)F")
    assert neighbours.readers(folder) == {me}
    assert not neighbours.open_to_others(folder)
    assert not neighbours.open_to_others(folder / "nova" / "outra")
    # Only for the files inside, as in the root of a second disk.
    rules("/grant", "*S-1-5-11:(OI)(CI)(IO)M")
    assert neighbours.open_to_others(folder)
    assert neighbours.open_to_others(folder / "nova")


def test_the_question_comes_before_the_folder_is_used(monkeypatch):
    from PySide6.QtWidgets import QApplication, QWidget

    from taskfy.ui.components import open_folder
    from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog

    app = QApplication.instance() or QApplication([])
    window, used = QWidget(), []
    window.resize(700, 500)
    window.show()
    monkeypatch.setattr(open_folder, "open_to_others", lambda _folder: False)
    open_folder.warn_if_open(window, Path("a"), lambda: used.append("a"))
    assert used == ["a"]
    monkeypatch.setattr(open_folder, "open_to_others", lambda _folder: True)
    open_folder.warn_if_open(window, Path("b"), lambda: used.append("b"))
    app.processEvents()
    assert used == ["a"]
    window.findChild(ConfirmDialog).accept_button.click()
    assert used == ["a", "b"]
    window.close()
