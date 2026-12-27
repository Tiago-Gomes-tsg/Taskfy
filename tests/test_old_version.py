"""Opening a new Taskfy while an older one is still open."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import subprocess
import sys
import time

import psutil
import pytest
from PySide6.QtWidgets import QApplication

from taskfy import __version__
from taskfy.app.single_instance import SingleInstance
from taskfy.integrations.system import predecessor
from taskfy.integrations.system.predecessor import STAY, Farewell, Running
from taskfy.ui.old_version import OldVersion

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows asks the window to close")

# Like the versions already given out: it stays by the clock while the preference is on, and never ends by itself.
OLD = """
import os, sqlite3, sys, time
from PySide6.QtWidgets import QApplication, QWidget
app = QApplication([]); app.setQuitOnLastWindowClosed(False)
class Window(QWidget):
    def closeEvent(self, event):
        base = sqlite3.connect(sys.argv[1])
        row = base.execute("SELECT value FROM app_settings WHERE key = ?", (sys.argv[2],)).fetchone()
        if not row or row[0] != "false":
            event.ignore(); return
        base.execute("INSERT INTO app_settings VALUES ('saved', 'yes', '')"); base.commit()
window = Window(); window.setWindowTitle("Taskfy"); window.move(-4000, -4000)
window.show(); app.processEvents(); window.hide()  # Its window was already seen, and now it is by the clock.
print(os.getpid(), flush=True)
if sys.argv[3] == "stuck":
    time.sleep(60)
sys.exit(app.exec())
"""


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "taskfy.sqlite3"
    with sqlite3.connect(path) as base:
        base.execute("CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT, updated_at TEXT)")
    base.close()
    return path


def settings(database) -> dict:
    base = sqlite3.connect(database)
    try:
        return dict(base.execute("SELECT key, value FROM app_settings").fetchall())
    finally:
        base.close()


def set_stay(database, value: str) -> None:
    base = sqlite3.connect(database)
    base.execute("INSERT INTO app_settings VALUES (?, ?, '')", (STAY, value))
    base.commit()
    base.close()


@pytest.fixture
def old(database):
    opened = []

    def start(kind: str) -> subprocess.Popen:
        command = [sys.executable, "-c", OLD, str(database), STAY, kind]
        process = subprocess.Popen(
            command, env=os.environ | {"QT_QPA_PLATFORM": "windows"}, stdout=subprocess.PIPE, text=True
        )
        opened.append(process)
        process.window_pid = int(process.stdout.readline())  # In a virtual environment it is a child.
        return process

    yield start
    for process in opened:
        with contextlib.suppress(psutil.Error):
            psutil.Process(process.window_pid).kill()
        process.kill()
        process.wait()
        process.stdout.close()


def until(app, check, seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        app.processEvents()
        time.sleep(0.01)


@windows_only
@pytest.mark.parametrize("stay", ["true", None])
def test_the_older_one_saves_and_leaves_and_the_preference_stays(app, database, old, stay):
    if stay:
        set_stay(database, stay)
    process = old("polite")
    window = OldVersion(Running(process.window_pid, "2.26.1"), "2.29.0", database)
    assert "2.26.1" in window.title.text() and "2.29.0" in window.change.text()
    window.change.click()
    window.reject()  # Esc does not leave the preference changed halfway.
    until(app, lambda: window.result() == 1)
    assert process.wait(5) == 0
    assert settings(database) == {"saved": "yes"} | ({STAY: stay} if stay else {})


@windows_only
def test_nothing_is_forced(app, database, old, monkeypatch):
    monkeypatch.setattr(predecessor, "PATIENCE", 1.0)
    set_stay(database, "true")
    process = old("stuck")
    window = OldVersion(Running(process.window_pid, "2.26.1"), "2.29.0", database)
    window.change.click()
    until(app, lambda: "não saiu" in window.title.text())
    assert process.poll() is None and settings(database) == {STAY: "true"}
    assert window.stay.isEnabled() and window.change.isHidden() and window.result() == 0


@windows_only
def test_refusing_touches_nothing(app, database, old):
    set_stay(database, "true")
    process = old("polite")
    window = OldVersion(Running(process.window_pid, "2.26.1"), "2.29.0", database)
    assert window.stay.isDefault()
    window.stay.click()
    assert process.poll() is None and settings(database) == {STAY: "true"} and window.result() == 0


def test_only_an_older_version_gives_way(monkeypatch):
    monkeypatch.setattr(predecessor, "WINDOWS", True)
    assert Running(5, "2.26.1").should_give_way("2.28.0")
    assert Running(5, "2.9.0").should_give_way("2.10.0")
    assert not Running(5, "2.28.0").should_give_way("2.28.0")
    assert not Running(5, "2.29.0").should_give_way("2.28.0")
    assert not Running(0, "2.26.1").should_give_way("2.28.0")
    assert not Running(os.getpid(), "").should_give_way("2.28.0")  # The same program, only slow to answer.
    monkeypatch.setattr(predecessor, "WINDOWS", False)
    assert not Running(5, "2.26.1").should_give_way("2.28.0")


def test_a_program_that_is_gone_is_over_at_once(database):
    process = subprocess.Popen([sys.executable, "-c", ""])
    process.wait()
    farewell = Farewell(Running(process.pid, "2.26.1"), database)
    farewell.begin()
    assert farewell.step() == "gone" and settings(database) == {}


def test_the_open_one_says_its_version(app, tmp_path):
    first = SingleInstance(tmp_path)
    assert first.acquire() and first.running is None
    code = (
        "import sys; from pathlib import Path; from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]);"
        "from taskfy.app.single_instance import SingleInstance; second = SingleInstance(Path(sys.argv[1]));"
        "print(second.acquire(), second.running.pid, second.running.version)"
    )
    asking = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdout=subprocess.PIPE, text=True)
    until(app, lambda: asking.poll() is not None)
    pid = os.getpid() if sys.platform == "win32" else 0
    assert asking.communicate()[0].split() == ["False", str(pid), __version__]
