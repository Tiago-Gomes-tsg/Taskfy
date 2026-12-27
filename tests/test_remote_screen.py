from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFocusEvent, QGuiApplication, QImage, QKeyEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from taskfy.core.errors import ValidationError
from taskfy.integrations.system import full_access, hands, loopback, screen
from taskfy.integrations.system.key_catcher import Chooser
from taskfy.link.errors import LinkError
from taskfy.link.line import Line
from taskfy.link.signing import SigningKey, number_of
from taskfy.ui import screen_remote
from taskfy.ui.components.remote_keys import Typist
from taskfy.ui.control_remote import ALLOWED
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.screen_remote import CONTROL, WATCH
from taskfy.ui.screen_watch import Pace, join_events, put_together
from taskfy.ui.utils.worker import run_in_background
from tests.test_link_ui import pair_of, wait  # noqa: F401

sys.path.append(str(Path(__file__).resolve().parents[1] / "packaging"))
import contextlib

import acesso  # noqa: E402

LIVE = "/controle/ao-vivo"


def codes(done: list) -> list:
    """What Windows would receive, in few words."""
    read = []
    for item in done:
        if isinstance(item, str):
            read.append(item)
        elif item.kind == 0:
            mouse = item.what.mouse
            read.append(("mouse", mouse.flags, mouse.data if mouse.data < 2**31 else mouse.data - 2**32))
        else:
            key = item.what.key
            read.append(("letter", chr(key.scan)) if key.flags & 4 else ("key", key.code, bool(key.flags & 2)))
    return read


# The pieces


def test_only_the_changed_part_is_marked():
    before = np.zeros((100, 200, 4), np.uint8)
    now = before.copy()
    assert not screen.changed_tiles(before, now).any()
    now[40:60, 70:90] = 5
    now[99, 199] = 1
    tiles = screen.changed_tiles(before, now)
    assert tiles.shape == (4, 7) and tiles.sum() == 2
    assert screen.areas(tiles, 200, 100) == [(64, 32, 32, 32), (192, 96, 8, 4)]
    assert screen.areas(np.ones((4, 7), bool), 200, 100) == [(0, 0, 200, 100)]


def test_areas_cover_every_marked_square():
    chance = np.random.default_rng(3)
    for _ in range(40):
        tiles = chance.random((9, 14)) < chance.random() * 0.6
        covered = np.zeros((9 * 32, 14 * 32), int)
        for x, y, width, high in screen.areas(tiles, 14 * 32 - 5, 9 * 32 - 7):
            covered[y : y + high, x : x + width] += 1
        assert covered.max() <= 1
        assert (covered.reshape(9, 32, 14, 32).any(axis=(1, 3)) >= tiles).all()


def test_place_of_the_mouse_in_more_than_one_monitor():
    left = screen.Monitor(-1920, 0, 1920, 1080)
    desktop = (-1920, 0, 3840, 1080)
    # Windows turns the units back into pixels this way.
    back = [hands.place(left, x, 1, desktop) for x in (0, 0.5, 1)]
    assert [unit[0] * 3840 // 65536 for unit in back] == [0, 960, 1919]
    assert back[0][1] * 1080 // 65536 == 1079


def test_keys_letters_and_wheel(pretend_screen):
    monitor = pretend_screen.monitors[0]
    mine = hands.Hands()
    assert mine.act([{"do": "text", "text": "é😀\n"}], monitor)
    assert codes(pretend_screen.done)[:2] == [("letter", "é")] * 2
    assert codes(pretend_screen.done)[-2:] == [("key", 0x0D, False), ("key", 0x0D, True)]
    pretend_screen.done.clear()
    mine.act([{"do": "key", "key": "c", "with": ["ctrl"]}, {"do": "wheel", "y": 1.5, "x": 0}], monitor)
    assert codes(pretend_screen.done) == [
        ("key", 0x11, False), ("key", 0x43, False), ("key", 0x43, True), ("key", 0x11, True), ("mouse", 0x0800, -180),
    ]  # fmt: skip


@pytest.mark.parametrize("event", [
    {"do": "run"}, {"do": "move"}, {"do": "move", "x": float("nan"), "y": 0}, {"do": "key", "key": "Nada"},
    {"do": "click", "x": 0, "y": 0, "button": "x"}, "click", {"do": "wheel", "y": "9"}, {"do": "key", "key": "a", "with": "ctrl"},
])  # fmt: skip
def test_strange_touches_do_nothing(event, pretend_screen):
    with pytest.raises(ValidationError):
        hands.Hands().act([{"do": "move", "x": 0, "y": 0}, event], pretend_screen.monitors[0])
    assert pretend_screen.done == []


def test_a_held_button_is_released(pretend_screen):
    mine = hands.Hands()
    mine.act([{"do": "down", "x": 0.1, "y": 0.1}], pretend_screen.monitors[0])
    pretend_screen.done.clear()
    mine.let_go()
    mine.let_go()
    assert codes(pretend_screen.done) == [("mouse", 0x0004, 0)]


def test_sound_becomes_24_khz_in_two_channels():
    nothing = np.zeros((0, 2), np.float32)
    tone = np.stack([np.sin(np.arange(4801) / 30), np.zeros(4801)], axis=1).astype(np.float32)
    data, left = loopback.shrink(tone, 48_000, nothing)
    assert len(data) == 2400 * 4 and len(left) == 1
    data, _left = loopback.shrink(np.ones((4410, 1), np.float32), 44_100, nothing)
    assert len(data) == 2400 * 4 and set(np.frombuffer(data, "<i2")) == {32767}


def test_movements_join_but_clicks_do_not():
    move = [{"do": "move", "x": x, "y": 0} for x in (1, 2, 3)]
    click = {"do": "click", "x": 3, "y": 0}
    wheel = {"do": "wheel", "x": 0, "y": 1}
    assert join_events([*move, click, move[0], wheel, wheel]) == [move[2], click, move[0], {"do": "wheel", "x": 0, "y": 2}]


def test_keys_stay_down_until_they_go_up(pretend_screen):
    monitor = pretend_screen.monitors[0]
    mine = hands.Hands()
    mine.act([{"do": "press", "key": "Alt"}, {"do": "press", "key": "Tab"}, {"do": "release", "key": "Tab"}], monitor)
    assert codes(pretend_screen.done) == [("key", 0x12, False), ("key", 0x09, False), ("key", 0x09, True)]
    pretend_screen.done.clear()
    # One that is not down belongs to the hands of who is there.
    mine.act([{"do": "release", "key": "Shift"}], monitor)
    assert pretend_screen.done == []
    mine.act([{"do": "down", "x": 0, "y": 0, "button": "back"}], monitor)
    assert codes(pretend_screen.done)[-1] == ("mouse", 0x0080, 1)
    pretend_screen.done.clear()
    mine.act([{"do": "free"}], monitor)
    assert codes(pretend_screen.done) == [("mouse", 0x0100, 1), ("key", 0x12, True)]
    pretend_screen.done.clear()
    mine.let_go()
    assert pretend_screen.done == []
    with pytest.raises(ValidationError):
        mine.act([{"do": "press", "key": letter} for letter in "abcdefghijklmnop"], monitor)
    assert pretend_screen.done == [] and mine.keys == {}


def said(events: list[dict]) -> str:
    marks = {"press": "+", "release": "-", "key": "*", "text": "", "free": "free"}
    return " ".join(marks[event["do"]] + event.get("key", event.get("text", "")) for event in events)


def test_the_keyboard_here_becomes_the_one_there():
    typist = Typist()
    # Letters are text, whatever the layout there is, and Shift alone says nothing.
    assert said(typist.hold("Shift") + typist.press(1, "A", "A") + typist.release(1) + typist.drop("Shift")) == "A"
    # A shortcut holds Ctrl there until it goes up here.
    assert said(typist.hold("Control") + typist.press(2, "C", "\x03") + typist.release(2)) == "+Control +C -C"
    assert said(typist.press(3, "V", "\x16") + typist.release(3) + typist.drop("Control")) == "+V -V -Control"
    # Alt+Tab twice with Alt down, as to choose a window.
    assert said(typist.hold("Alt") + typist.press(4, "Tab", "\t") + typist.release(4) + typist.press(4, "Tab", "\t")) == "+Alt +Tab -Tab +Tab"
    assert said(typist.release(4) + typist.drop("Alt")) == "-Tab -Alt"
    # AltGr writes a letter. Win alone opens the menu, and with D it does not.
    assert said(typist.hold("Control") + typist.hold("Alt") + typist.press(5, "2", "²") + typist.drop("Alt") + typist.drop("Control")) == "²"
    assert said(typist.hold("Win") + typist.drop("Win")) == "*Win"
    assert said(typist.hold("Win") + typist.press(6, "D", "d") + typist.release(6) + typist.drop("Win")) == "+Win +D -D -Win"
    # Holding an arrow repeats it. A click needs Ctrl down.
    assert said(typist.press(7, "Left", "") + typist.press(7, "Left", "") + typist.release(7)) == "+Left +Left -Left"
    assert said(typist.hold("Control") + typist.lean() + typist.lean()) == "+Control"
    assert said(typist.free() + typist.free() + typist.release(7) + typist.drop("Control")) == "free"
    # Text after a held Shift does not become something else.
    assert said(typist.hold("Shift") + typist.press(8, "End", "") + typist.release(8) + typist.press(9, "B", "B")) == "+Shift +End -End -Shift B"
    typist.free()
    typist.direct = True
    assert said(typist.hold("Shift") + typist.press(1, "W", "W") + typist.release(1) + typist.drop("Shift")) == "+Shift +W -W -Shift"


def test_only_the_keys_that_windows_keeps_are_taken():
    chooser = Chooser()
    look = chooser.look
    assert look(ord("A"), True, False, False) is None and look(0x09, True, False, False) is None
    assert look(0x5B, True, False, False) == ("Win", True, ())
    assert look(ord("D"), True, False, False) is None
    assert look(0x5B, False, False, False) == ("Win", False, ())
    assert look(0x5B, False, False, False) is None  # One that went down before belongs to Windows.
    assert look(0x09, True, True, False) == ("Tab", True, ("Alt",))
    assert look(0x09, False, False, False) == ("Tab", False, ())
    assert look(0x1B, True, False, True) == ("Escape", True, ("Control",))
    assert look(0x1B, True, False, False) is None and look(0x2E, True, True, True) is None


def test_the_quality_follows_the_network():
    pace = Pace()
    pace.saw(0.02, 5000, 0)
    assert pace.kind == "even"
    pace.saw(0.03, 90_000, 1)
    assert pace.kind == "sharp"
    for _ in range(3):
        pace.saw(0.4, 90_000, 2)
    assert pace.kind == "even"
    pace.saw(0.03, 90_000, 10)
    assert pace.kind == "even"  # It does not go up and down all the time.
    pace.saw(0.03, 90_000, 40)
    assert pace.kind == "sharp"


# Between two computers


@pytest.fixture()
def remote(pair_of):  # noqa: F811
    window, pc, notebook = pair_of
    pc.link.start()
    notebook.link.join("127.0.0.1", pc.link.port, pc.link.open_code())
    line = Line(notebook.link, pc.link.device_id)

    def ask(method: str, path: str, data: dict | None = None) -> bytes:
        answers: list = []
        run_in_background(window, lambda: line.ask(method, LIVE + path, data), answers.append, lambda error: answers.append(LinkError(error)))
        wait(lambda: answers)
        if isinstance(answers[0], LinkError):
            raise answers[0]
        return answers[0]

    yield window, pc, notebook, ask
    line.close()


def let(pc, notebook, window, level: str) -> None:
    pc.settings_service.set_bool(ALLOWED, True)
    window.screen_door.allow(notebook.link.device_id, level)


def test_nothing_answers_without_the_permission_of_this_device(remote, pretend_screen):
    window, pc, notebook, ask = remote
    with pytest.raises(LinkError, match="não está liberado"):
        ask("POST", "/abrir", {})
    pc.settings_service.set_bool(ALLOWED, True)
    with pytest.raises(LinkError, match="não tem permissão"):
        ask("POST", "/abrir", {})
    for method, path in (("GET", "/quadro?session=x"), ("GET", "/som?session=x"), ("POST", "/mao"), ("POST", "/copiar")):
        with pytest.raises(LinkError, match="terminou"):
            ask(method, path, {} if method == "POST" else None)
    assert pretend_screen.done == [] and pretend_screen.open == 0


def test_image_touches_sound_and_end(remote, pretend_screen):
    window, pc, notebook, ask = remote
    door = window.screen_door
    let(pc, notebook, window, CONTROL)
    opened = json.loads(ask("POST", "/abrir", {}))
    key = opened["session"]
    assert opened["control"] and len(opened["screens"]) == 2
    wait(lambda: door.sign.isVisible())
    assert "notebook está usando" in door.sign.text.text()

    header, body = screen.unpack(ask("GET", f"/quadro?session={key}&seen=0"))
    assert (header["width"], header["height"], header["cursor"]) == (640, 384, [0.5, 0.25])
    image = put_together(None, header, body)
    assert abs(image.pixelColor(10, 10).red() - 90) < 3

    changed = pretend_screen.picture.copy()
    changed[64:96, 128:160] = 250
    pretend_screen.picture = changed
    header, body = screen.unpack(ask("GET", f"/quadro?session={key}&seen={header['number']}"))
    assert [part[:4] for part in header["parts"]] == [[128, 64, 32, 32]]
    image = put_together(image, header, body)
    assert image.pixelColor(140, 80).red() > 240 and image.pixelColor(10, 10).red() < 100
    # Standing still, it comes once more with a better quality, and then nothing.
    number = header["number"]
    header, _body = screen.unpack(ask("GET", f"/quadro?session={key}&seen={number}"))
    assert header["parts"]
    header, body = screen.unpack(ask("GET", f"/quadro?session={key}&seen={header['number']}"))
    assert header["parts"] == [] and body == b""
    # An answer that was lost brings everything again. So does the other monitor.
    header, _body = screen.unpack(ask("GET", f"/quadro?session={key}&seen=1"))
    assert header["parts"][0][:4] == [0, 0, 640, 384]
    header, _body = screen.unpack(ask("GET", f"/quadro?session={key}&seen={header['number']}&screen=1"))
    assert (header["screen"], header["width"], header["cursor"]) == (1, 320, None)

    ask("POST", "/mao", {"session": key, "screen": 1, "events": [{"do": "down", "x": 0, "y": 0}]})
    assert codes(pretend_screen.done)[-1] == ("mouse", 0x0002, 0)
    assert pretend_screen.done[0].what.mouse.x * 960 // 65536 == 640
    header, data = screen.unpack(ask("GET", f"/som?session={key}&seen=0"))
    assert header == {"last": 1, "failed": False} and len(data) == 400

    door.sign.stop.click()
    wait(lambda: not door.sign.isVisible())
    assert codes(pretend_screen.done)[-2:] == [("mouse", 0x0004, 0), "deaf"]
    wait(lambda: pretend_screen.open == 0)
    with pytest.raises(LinkError, match="terminou"):
        ask("POST", "/mao", {"session": key, "events": [{"do": "click", "x": 0, "y": 0}]})
    with pytest.raises(LinkError, match="encerrou o acesso"):
        ask("POST", "/abrir", {})


def test_who_only_sees_cannot_touch(remote, pretend_screen):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, WATCH)
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    for path, more in (("/mao", {"events": [{"do": "click", "x": 0, "y": 0}]}), ("/copiar", {}), ("/copiar", {"text": "a"})):
        with pytest.raises(LinkError, match="só pode ver"):
            ask("POST", path, {"session": key} | more)
    assert pretend_screen.done == []
    # The owner changes their mind while it is open.
    window.screen_door.allow(notebook.link.device_id, "")
    with pytest.raises(LinkError):
        ask("GET", f"/quadro?session={key}&seen=0")


def test_one_device_at_a_time_and_a_silent_one_leaves(remote, monkeypatch):
    window, pc, notebook, ask = remote
    door = window.screen_door
    let(pc, notebook, window, CONTROL)
    first = json.loads(ask("POST", "/abrir", {}))["session"]
    second = json.loads(ask("POST", "/abrir", {}))["session"]
    with pytest.raises(LinkError, match="terminou"):
        ask("GET", f"/quadro?session={first}&seen=0")
    ask("GET", f"/quadro?session={second}&seen=0")
    door.session.device_id = "f" * 32
    with pytest.raises(LinkError, match="já está usando"):
        ask("POST", "/abrir", {})
    monkeypatch.setattr(screen_remote, "SILENT_SECONDS", 0)
    door._look()
    assert door.session is None


def test_leaving_the_group_takes_the_permission_away(remote):
    window, pc, notebook, _ask = remote
    let(pc, notebook, window, CONTROL)
    pc.link.remove_device(notebook.link.device_id)
    wait(lambda: window.screen_door.level(notebook.link.device_id) == "")
    assert json.loads(pc.settings_service.get(screen_remote.LEVELS)) == {}


def test_locked_and_administrator_are_told(remote, pretend_screen):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, WATCH)
    pretend_screen.locked = True
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    header, _body = screen.unpack(ask("GET", f"/quadro?session={key}&seen=0"))
    seen = header["number"]
    assert header["note"] == "locked" and header["width"] == 0
    pretend_screen.locked, pretend_screen.administrator = False, True
    until = time.monotonic() + 6
    while header["note"] != "administrator" and time.monotonic() < until:
        header, _body = screen.unpack(ask("GET", f"/quadro?session={key}&seen={seen}"))
        seen = header["number"]
    assert header["note"] == "administrator" and header["width"] == 640


def test_text_goes_and_comes(remote):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, CONTROL)
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    ask("POST", "/copiar", {"session": key, "text": "olá"})
    assert QGuiApplication.clipboard().text() == "olá"
    QGuiApplication.clipboard().setText("de lá")
    assert json.loads(ask("POST", "/copiar", {"session": key})) == {"text": "de lá"}


def test_line_keeps_one_connection_and_never_trusts_a_new_one(remote):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, WATCH)
    line = Line(notebook.link, pc.link.device_id)
    line.ask("GET", "/library")
    first = line._open[0]
    line.ask("GET", "/library")
    assert line._open[0] is first
    first.close()  # As the other side does with a silent one. The next goes through the certificate again.
    line.ask("GET", "/library")
    assert line._open[0] is not first
    line.close()


def test_a_device_asks_and_who_is_here_accepts_once(remote, pretend_screen):
    window, pc, notebook, ask = remote
    door = window.screen_door
    device = notebook.link.device_id
    assert not pc.settings_service.get_bool(ALLOWED)
    assert json.loads(ask("POST", "/pedir", {})) == {"state": "waiting"}
    assert door.asking.isVisible() and "notebook quer usar" in door.asking.title.text()
    with pytest.raises(LinkError, match="não está liberado"):
        ask("POST", "/abrir", {})
    wait(lambda: door.asking.use.isEnabled())
    door.asking.use.click()
    assert json.loads(ask("POST", "/pedir", {})) == {"state": "allowed"} and not door.asking.isVisible()
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    ask("POST", "/mao", {"session": key, "events": [{"do": "click", "x": 0, "y": 0}]})
    door._look()
    assert door.session and pretend_screen.done
    # Only for this time: nothing stays allowed, and the general switch is still off.
    assert door.level(device) == "" and not pc.settings_service.get_bool(ALLOWED)
    ask("POST", "/fechar", {"session": key})
    with pytest.raises(LinkError, match="não está liberado"):
        ask("POST", "/abrir", {})


def test_refusing_and_not_wanting_questions(remote):
    window, pc, notebook, ask = remote
    door = window.screen_door
    door.asking.ask("notebook")
    assert not door.asking.use.isEnabled() and door.asking.refuse.isEnabled()  # A click meant for something else.
    ask("POST", "/pedir", {})
    door.asking.refuse.click()
    for path in ("/pedir", "/abrir"):
        with pytest.raises(LinkError, match="não aceitou"):
            ask("POST", path, {})
    door._closed_until.clear()
    pc.settings_service.set_bool(screen_remote.ASK, False)
    with pytest.raises(LinkError, match="não tem permissão"):
        ask("POST", "/pedir", {})
    assert not door.asking.isVisible()


def test_always_stays_and_a_question_nobody_waits_for_goes_away(remote, monkeypatch):
    window, pc, notebook, ask = remote
    door = window.screen_door
    ask("POST", "/pedir", {})
    monkeypatch.setattr(screen_remote, "ASKED_SECONDS", 0)
    door._look()
    assert not door.asking.isVisible() and door._asked is None
    monkeypatch.setattr(screen_remote, "ASKED_SECONDS", 60)
    ask("POST", "/pedir", {})
    door.asking.always.setChecked(True)
    wait(lambda: door.asking.see.isEnabled())
    door.asking.see.click()
    assert door.level(notebook.link.device_id) == WATCH and pc.settings_service.get_bool(ALLOWED)
    assert not json.loads(ask("POST", "/abrir", {}))["control"]


def test_who_was_accepted_once_comes_back_after_a_fall_but_not_after_the_button(remote, monkeypatch):
    window, pc, notebook, ask = remote
    door = window.screen_door
    ask("POST", "/pedir", {})
    wait(lambda: door.asking.use.isEnabled())
    door.asking.use.click()
    ask("POST", "/abrir", {})
    monkeypatch.setattr(screen_remote, "SILENT_SECONDS", -1)
    door._look()
    assert door.session is None
    assert json.loads(ask("POST", "/abrir", {}))["control"]
    door.stop()
    door._closed_until.clear()
    with pytest.raises(LinkError, match="não está liberado"):
        ask("POST", "/abrir", {})


def test_images_and_files_are_copied_both_ways(remote, tmp_path):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, CONTROL)
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    picture = QImage(20, 10, QImage.Format.Format_RGB32)
    picture.fill(0x3366FF)
    QGuiApplication.clipboard().setImage(picture)
    data = json.loads(ask("POST", "/copiar", {"session": key}))["image"]
    QGuiApplication.clipboard().clear()
    ask("POST", "/copiar", {"session": key, "image": data})
    assert QGuiApplication.clipboard().image().pixelColor(3, 3).name() == "#3366ff"
    with pytest.raises(LinkError, match="esta imagem"):
        ask("POST", "/copiar", {"session": key, "image": "x"})

    here = tmp_path / "relatório final.txt"
    here.write_bytes(b"abc" * 3_000_000)  # More than one piece.
    steps: list = []
    done: list = []
    run_in_background(window, lambda: notebook.link.send_file(pc.link.device_id, here, lambda *step: steps.append(step)), done.append, done.append)
    wait(lambda: done)
    assert steps[-1] == (9_000_000, 9_000_000) and len(steps) == 4
    ask("POST", "/copiar", {"session": key, "files": done})
    arrived = QGuiApplication.clipboard().mimeData().urls()[0].toLocalFile()
    assert arrived.endswith("relatório final.txt") and str(pc.link.downloads_dir.name) in arrived
    with pytest.raises(LinkError, match="não chegou"):
        ask("POST", "/copiar", {"session": key, "files": ["0" * 64]})

    told = json.loads(ask("POST", "/copiar", {"session": key}))
    assert told["files"] == [{"name": "relatório final.txt", "size": 9_000_000}] and told["folders"] == 0
    with pytest.raises(LinkError, match="não está mais copiado"):
        ask("GET", f"/arquivo?session={key}&index=0&name=outro.txt")
    came: list = []
    place = f"{LIVE}/arquivo?session={key}&index=0&name=relat%C3%B3rio%20final.txt"
    run_in_background(window, lambda: notebook.link.fetch_file(pc.link.device_id, place, "relatório final.txt", 9_000_000), came.append, came.append)
    wait(lambda: came)
    assert came[0].read_bytes() == here.read_bytes() and came[0].parent == notebook.link.downloads_dir


def test_what_is_copied_here_is_told_unless_it_seems_a_password(remote):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, CONTROL)
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    stream = window.screen_door.session.stream
    ask("POST", "/copiar", {"session": key, "text": "veio de fora"})
    QTest.qWait(300)
    assert stream.copied == 0
    QGuiApplication.clipboard().setText("Senha: Xk9#mPq2vL")
    QTest.qWait(300)
    assert stream.copied == 0
    QGuiApplication.clipboard().setText("uma frase")
    wait(lambda: stream.copied == 1)


# The page


def test_permission_waits_for_the_confirmation(remote):
    window, pc, notebook, _ask = remote
    window.show_page("remote")
    page = window.pages["remote"]
    device = notebook.link.device_id
    choice = page.levels[device]
    choice.setCurrentIndex(2)
    choice.activated.emit(2)
    assert choice.currentData() == "" and not window.screen_door.level(device)
    window.findChild(ConfirmDialog).confirmed.emit()
    assert window.screen_door.level(device) == CONTROL and pc.settings_service.get_bool(ALLOWED)
    assert page.levels[device].currentData() == CONTROL


def test_use_the_other_computer_through_the_page(remote, pretend_screen):
    """The same window watches itself, through the connection of the notebook."""
    window, pc, notebook, _ask = remote
    let(pc, notebook, window, CONTROL)
    window.show_page("remote")
    page = window.pages["remote"]
    page.link = notebook.link
    page.start(pc.link.device_id, "pc")
    wait(lambda: page.view._image.width() == 640)
    assert not window.sidebar.isVisible() and page.screens.isVisible() and page.keys.isVisible()

    area = page.view.area()
    middle = QPoint(round(area.center().x()), round(area.center().y()))
    pretend_screen.done.clear()
    QTest.mouseClick(page.view, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, middle)
    wait(lambda: ("mouse", 0x0010, 0) in codes(pretend_screen.done))
    pretend_screen.done.clear()
    for event in (
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier, "\x0e"),
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_2, Qt.KeyboardModifier.ShiftModifier, "@"),
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier, "\t"),
    ):
        page.view.keyPressEvent(event)
    page.view.wheelEvent(
        QWheelEvent(QPointF(middle), QPointF(middle), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    )  # fmt: skip
    wait(lambda: ("mouse", 0x0800, 120) in codes(pretend_screen.done))
    done = codes(pretend_screen.done)
    assert ("key", ord("N"), False) in done and ("letter", "@") in done and ("key", 0x09, False) in done

    page.toggle_full()
    assert page._full.isVisible() and page.view.window() is page._full
    page._full.close()
    assert page._full is None and page.view.window() is window
    window.screen_door.stop()
    wait(lambda: page.parts.currentIndex() == 2)
    assert window.sidebar.isVisible() and page.watch is None
    assert "encerrou o acesso" in page.reason.text() and "Tela remota" in page.steps.text()


def test_connect_waits_for_the_answer_comes_back_and_shares_what_is_copied(remote, pretend_screen, tmp_path):
    window, pc, notebook, _ask = remote
    door = window.screen_door
    window.show_page("devices")
    window.pages["devices"].connect_requested.emit("f" * 32, "ninguém")
    page = window.pages["remote"]
    wait(lambda: page.parts.currentIndex() == 2)
    assert window.stack.currentWidget() is page

    page.link = notebook.link
    page.start(pc.link.device_id, "pc")
    wait(lambda: door.asking.isVisible() and "Aceite lá" in page.note.text())
    wait(lambda: door.asking.use.isEnabled())
    door.asking.use.click()
    wait(lambda: page.view._image.width() == 640 and page.view.controls)
    assert page.view.holds and not page.note.isVisible()

    # The connection falls and comes back without a click.
    first = door.session
    door._end(first, back=True)
    wait(lambda: door.session and door.session is not first and page.view.controls)
    assert page.parts.currentIndex() == 1

    # Copied here, pasted there. The two are this same computer, so only the way there is looked at.
    came: list = []
    page.watch.copied.disconnect()
    page.watch.copied.connect(came.append)
    QGuiApplication.clipboard().setText("daqui")
    page._offer()
    wait(lambda: QGuiApplication.clipboard().mimeData().hasFormat(screen_remote.OURS))
    assert QGuiApplication.clipboard().text() == "daqui"
    QGuiApplication.clipboard().setText("de lá")
    wait(lambda: any(item.get("text") == "de lá" and item["auto"] for item in came))

    # Ctrl+V of a file sends it before.
    file = tmp_path / "nota.txt"
    file.write_text("oi", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(file))])
    QGuiApplication.clipboard().setMimeData(mime)
    pretend_screen.done.clear()
    for event in (
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier, ""),
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier, "\x16"),
    ):
        page.view.keyPressEvent(event)
    wait(lambda: (pc.link.downloads_dir / "nota.txt").exists() and "Ctrl+V" in page.tip.text.text())
    assert ("key", ord("V"), False) not in codes(pretend_screen.done)
    page.view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier, "\x16"))
    wait(lambda: ("key", ord("V"), False) in codes(pretend_screen.done))
    # The keyboard went to another window: nothing stays down there.
    page.view.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
    wait(lambda: ("key", 0x11, True) in codes(pretend_screen.done))

    texts = [action.text() for action in page.build_menu().actions()]
    assert "Enviar arquivos..." in texts and "Teclado para jogos" in texts
    page._toggle_real()
    page.view.resize(300, 200)
    page.view._mouse = QPointF(0, 0)
    assert page.view.area().topLeft() == QPointF(0, 0)
    page.view._mouse = QPointF(300, 200)
    assert page.view.area().bottomRight() == QPointF(300, 200)
    page.leave()
    wait(lambda: door.session is None)


def test_the_phone_shows_its_screen(remote):
    window, pc, notebook, _ask = remote
    page_open = []
    picture = QImage(90, 160, QImage.Format.Format_RGB32)
    picture.fill(0xFF3366)
    from PySide6.QtCore import QBuffer

    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    picture.save(buffer, "JPG")
    data = bytes(buffer.data())
    request = type("Request", (), {"device_id": notebook.link.device_id, "body": data})()

    def show(body: bytes) -> dict:
        request.body = body
        run_in_background(window, lambda: window.screen_door._phone_picture(request), page_open.append)
        count = len(page_open)
        wait(lambda: len(page_open) > count)
        return page_open[-1]

    with pytest.raises(LinkError, match="celulares"):  # A computer does not send its image by itself.
        window.screen_door._phone_picture(request)
    pc.link.store.save_peer(notebook.link.device_id, kind="phone")
    assert show(data) == {"go": True}
    page = window.pages["remote"]
    window.show_page("remote")
    page.show_phone(notebook.link.device_id)
    show(data)
    assert page.view._image.width() == 90 and not page.view.controls and not page.keys.isVisible()
    page.leave()
    assert show(data) == {"go": False}
    with pytest.raises(ValidationError):
        request.body = b"GIF"
        window.screen_door._phone_picture(request)


def test_a_short_visit_leaves_the_sign_and_the_record(remote, pretend_screen):
    window, pc, notebook, ask = remote
    door = window.screen_door
    let(pc, notebook, window, WATCH)
    began = []
    door.began.connect(lambda *who: began.append(who))
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    assert began == [("notebook", False)] and door.last()[notebook.link.device_id]
    ask("POST", "/fechar", {"session": key})
    wait(lambda: not door.sign.isVisible())
    ask("POST", "/abrir", {})
    door.stop()
    with pytest.raises(LinkError, match="encerrou"):
        ask("POST", "/abrir", {})
    assert door.session is None


def test_who_listens_and_what_the_names_say(remote, pretend_screen):
    window, pc, notebook, ask = remote
    pc.link.store.save_peer(notebook.link.device_id, name="<img src=x>")
    let(pc, notebook, window, WATCH)
    key = json.loads(ask("POST", "/abrir", {}))["session"]
    sign = window.screen_door.sign.text
    assert "som" not in sign.text() and "<img src=x>" in sign.text()
    ask("GET", f"/som?session={key}&seen=0")
    wait(lambda: "ouvindo o som" in sign.text())
    from PySide6.QtCore import Qt

    assert sign.textFormat() == window.screen_door.asking.title.textFormat() == Qt.TextFormat.PlainText


@pytest.mark.parametrize("wrong", [{"screens": [{}] * 5000}, {"screens": 3}, {"screen": 7}, {"screen": "a"}, {"note": []}])
def test_the_other_computer_does_not_flood_the_page(wrong):
    from taskfy.ui.screen_watch import _check_header

    good = {"screens": [{}], "screen": 0, "note": ""}
    _check_header(good)
    with pytest.raises(LinkError):
        _check_header(good | wrong)


def test_no_agent_tool_reaches_the_screen():
    from pathlib import Path

    import taskfy.integrations.agents as agents

    for file in [*Path(agents.__file__).parent.glob("*.py"), Path(screen_remote.__file__).parent / "agent_hands.py"]:
        text = file.read_text(encoding="utf-8")
        assert "ao-vivo" not in text and "screen_door" not in text and "control.live" not in text


def test_the_first_image_is_never_empty(monkeypatch):
    """The card begins with an empty image, and sends another only when something moves on the screen."""
    import numpy as np

    from taskfy.integrations.system import duplication, screen

    timeout, monitor = duplication._TIMEOUT, screen.Monitor(0, 0, 64, 64)
    real, borrowed, sent = np.full((64, 64, 4), 200, np.uint8), [], []

    class Common:
        def __init__(self, _monitor):
            borrowed.append(1)

        def grab(self):
            return real

        def close(self):
            pass

    class Card:
        def call(self, number, _types, *_values, **_more):
            return (timeout if sent[0] is None else 0) if number == 8 else 0

        def release(self):
            pass

    def read(self, _resource):
        self._image[:] = sent[0]

    monkeypatch.setattr(duplication, "Grabber", Common)
    monkeypatch.setattr(duplication.Duplicator, "_read", read)
    for first in (0, None):  # An empty image, or none at all.
        grabber = object.__new__(duplication.Duplicator)
        grabber.monitor, grabber._things, grabber._duplication = monitor, [], Card()
        grabber._image, grabber._fresh = np.zeros((64, 64, 4), np.uint8), True
        borrowed.clear()
        sent[:] = [first]
        assert (grabber.grab() == 200).all()
        sent[:] = [None]
        assert grabber.grab() is screen.SAME and len(borrowed) == 1


# The full access


class Helper:
    """What `TaskfyAcesso.cs` answers, without Windows."""

    def __init__(self):
        self.challenge, self.asked, self.stopped, self.refuses = "desafio", [], False, False

    def ask(self, question):
        self.asked.append(question)
        answer = {"full": self.challenge}
        if question["do"] == "mao":
            answer |= {"refused": True} if self.refuses else {"done": True}
        if question["do"] == "tela":
            answer |= {"secure": True, "cursor": [question["x"] + 10, question["y"] + 10]}
            return answer, bytes([40, 80, 120, 0]) * (question["w"] * question["h"])
        if self.stopped:
            answer["stopped"], self.stopped = True, False
        return answer, b""

    def close(self):
        self.asked.append("closed")


@pytest.fixture()
def helper(monkeypatch, tmp_path):
    made = Helper()
    made.keys = {}
    monkeypatch.setattr(full_access, "state", lambda: full_access.State(bool(made.keys), True, True, dict(made.keys)))
    monkeypatch.setattr(full_access._Pipe, "open", lambda: made)
    monkeypatch.setattr(full_access, "program", lambda: tmp_path / "TaskfyAcesso.exe")
    return made


def test_the_full_access_reaches_the_lock_screen_and_signs_every_touch(remote, pretend_screen, helper):
    window, pc, notebook, _ask = remote
    let(pc, notebook, window, CONTROL)
    key = SigningKey(notebook.link.settings, pc.link.device_id)
    helper.keys = {notebook.link.device_id: key.point}
    window.show_page("remote")
    page = window.pages["remote"]
    page.link = notebook.link
    pretend_screen.locked = True
    page.start(pc.link.device_id, "pc")
    wait(lambda: page.view._image.width() == 640)
    assert not page.note.isVisible() and window.screen_door.sign.isVisible()
    assert page.view._image.pixelColor(300, 200).blue() < 60 < page.view._image.pixelColor(300, 200).red()
    page.watch.touch({"do": "text", "text": "senha é"})
    wait(lambda: any(one != "closed" and "senha" in str(one.get("text")) for one in helper.asked))
    one = next(one for one in helper.asked if "senha" in str(one.get("text")))
    assert one["device"] == notebook.link.device_id and json.loads(one["text"])["events"] == [{"do": "text", "text": "senha é", "screen": 0}]
    assert any('"look"' in str(one.get("text")) for one in helper.asked)
    assert codes(pretend_screen.done) == []

    # Back to the common screen, without the image of before.
    pretend_screen.locked = False
    wait(lambda: page.view._image.pixelColor(300, 200).red() < 110)
    # Refused there, it still reaches the common windows.
    helper.refuses = True
    page.watch.touch({"do": "key", "key": "Enter"})
    wait(lambda: ("key", 0x0D, False) in codes(pretend_screen.done))
    helper.stopped = True
    wait(lambda: page.parts.currentIndex() == 2)
    assert "encerrou o acesso" in page.reason.text() and helper.asked[-2:] == [{"do": "soltar"}, "closed"]


def test_another_key_or_only_watching_has_no_full_access(remote, pretend_screen, helper):
    window, pc, notebook, ask = remote
    let(pc, notebook, window, CONTROL)
    mine = SigningKey(notebook.link.settings, pc.link.device_id).point
    helper.keys = {notebook.link.device_id: "outra"}
    pretend_screen.locked = True
    key = json.loads(ask("POST", "/abrir", {"key": mine}))["session"]
    header, _body = screen.unpack(ask("GET", f"/quadro?session={key}&seen=0"))
    assert header["note"] == "locked" and header["full"] == ""
    assert window.screen_door.full_key(notebook.link.device_id) == mine
    ask("POST", "/abrir", {"key": "x" * 5000})
    assert window.screen_door.full_key(notebook.link.device_id) == mine
    # Losing the control takes the full access away too.
    helper.keys = {notebook.link.device_id: mine}
    window.screen_door.allow(notebook.link.device_id, WATCH)
    wait(lambda: {"do": "esquecer", "device": notebook.link.device_id} in helper.asked)
    json.loads(ask("POST", "/abrir", {"key": mine}))
    assert window.screen_door.session.full is None


def test_the_page_turns_the_full_access_on_and_off(remote, pretend_screen, helper):
    window, pc, notebook, ask = remote
    device = notebook.link.device_id
    window.show_page("remote")
    page = window.pages["remote"]

    def find(text):
        return [one for one in page.home.findChildren(QPushButton) if one.text() == text and one.accessibleName().endswith("notebook")]

    let(pc, notebook, window, CONTROL)
    page.refresh()
    assert not find("Ligar")[-1].isEnabled()  # The device has not shown its key yet.
    mine = SigningKey(notebook.link.settings, pc.link.device_id).point
    ask("POST", "/abrir", {"key": mine})
    page.refresh()
    find("Ligar")[-1].click()
    assert pretend_screen.done == []
    window.findChild(ConfirmDialog).confirmed.emit()
    wait(lambda: pretend_screen.done)
    words = pretend_screen.done[0]
    assert words[:2] == ("--ligar", device) and words[3] == mine and words[4].startswith("S-1-")
    assert all(set(word) <= set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+/=-") for word in words)
    helper.keys = {device: mine}
    page.refresh()
    find("Desligar")[-1].click()
    wait(lambda: {"do": "esquecer", "device": device} in helper.asked)


class Secrets(dict):
    get_secret, set_secret = dict.get, dict.__setitem__


needs_compiler = pytest.mark.skipif(not acesso.compiler().is_file(), reason="Só no Windows")


@pytest.fixture(scope="module")
def trial(tmp_path_factory):
    """The real helper, built so that it only writes what it would do and keeps its choices in the registry of tests."""
    return acesso.helper(tmp_path_factory.mktemp("acesso"), trial=True)


@needs_compiler
def test_the_real_helper_only_obeys_the_device_and_never_twice(trial):
    import winreg

    place = r"SOFTWARE\TaskfyProva"
    device = "ab" * 16
    mine, other = (SigningKey(Secrets(), name) for name in ("um", "outro"))
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, place + r"\Acesso\Aparelhos" + "\\" + device, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, "Chave", 0, winreg.REG_SZ, mine.point)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, place + r"\Acesso", 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, "Usuario", 0, winreg.REG_SZ, full_access._own_sid())
    process = subprocess.Popen([trial, "--sessao", str(os.getpid())], stderr=subprocess.PIPE)
    try:
        name = rf"\\.\pipe\taskfy-acesso-prova-{process.pid}"
        assert full_access._open_pipe(name, full_access.OWNERS) is None  # It is not Windows that owns this one.
        file, until = None, time.monotonic() + 10
        while not file and time.monotonic() < until:
            time.sleep(0.1)
            file = full_access._open_pipe(name, (full_access._own_sid(), "S-1-5-32-544"))
        pipe = full_access._Pipe(file)

        def touch(signed):
            return pipe.ask({"do": "mao", "device": device, **signed})[0]

        first = pipe.ask({"do": "ola"})[0]
        assert first["version"] == full_access.VERSION
        monitor = [0, 0, 1, 1]
        events = [
            {"do": "look"}, {"do": "key", "key": "c", "with": ["ctrl"]}, {"do": "text", "text": "é😀\n"},
            {"do": "wheel", "y": 1.5, "x": 0}, {"do": "down", "x": 0.5, "y": 0.5}, {"do": "press", "key": "Left"},
        ]  # fmt: skip
        text = json.dumps({"screen": 0, "events": events}, ensure_ascii=False)
        good = mine.sign(first["full"], text)
        assert touch(good)["done"] is True
        assert touch(good)["refused"] and touch(other.sign(first["full"], text))["refused"]
        assert touch(mine.sign("velho", text))["refused"]
        assert touch(mine.sign(first["full"], text) | {"text": text.replace("ctrl", "alt")})["refused"]
        assert "error" in touch(mine.sign(first["full"], '{"screen": 0, "events": [{"do": "run"}]}'))
        # The common screen is not given by this way, and nothing at all to who did not sign.
        answer, body = pipe.ask(dict(zip(("do", "x", "y", "w", "h"), ("tela", *monitor), strict=True)))
        assert answer["secure"] is False and body == b""
        after = pipe.ask({"do": "soltar"})[0]
        assert after["full"] != first["full"] and touch(mine.sign(first["full"], text))["refused"]
        pipe.ask({"do": "esquecer", "device": device})
        assert touch(mine.sign(pipe.ask({"do": "ola"})[0]["full"], text))["refused"]
        pipe.close()
    finally:
        process.kill()
        said = process.communicate()[1].decode("utf-8", "replace").splitlines()
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, place, 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY)
        for sub in (rf"Acesso\Aparelhos\{device}", r"Acesso\Aparelhos", "Acesso", ""):
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteKeyEx(root, sub, winreg.KEY_WOW64_64KEY)
        root.Close()
    keys = [tuple(map(int, line.split()[1:])) for line in said if line.startswith("tecla")]
    assert keys[:4] == [(0x11, 0, 0), (0x43, 0, 0), (0x43, 0, 2), (0x11, 0, 2)]
    assert keys[4:6] == [(0, ord("é"), 4), (0, ord("é"), 6)] and keys[10:12] == [(0x0D, 0, 0), (0x0D, 0, 2)]
    mouse = [line.split()[1:] for line in said if line.startswith("mouse")]
    assert mouse[0] == ["2048", "0", "0", "-180"] and [one[0] for one in mouse[1:4]] == ["49153", "2", "4"]
    assert keys[-1] == (0x25, 0, 3)  # Released at the end.
    assert "nao entrou" not in said  # The thread can go to the desktop that is in front.


@needs_compiler
def test_the_number_and_the_sign_of_the_real_helper(trial, tmp_path):
    key = SigningKey(Secrets(), "um")
    said = subprocess.run([trial, "--numero", key.point], capture_output=True, text=True, check=True).stdout.strip()
    assert said == number_of(key.point) and len(said) == 15
    # Drawn where nobody sees it.
    assert subprocess.run([trial, "--aviso", tmp_path / "aviso.png"], timeout=20).returncode == 0
    assert QImage(str(tmp_path / "aviso.png")).width() > 200
