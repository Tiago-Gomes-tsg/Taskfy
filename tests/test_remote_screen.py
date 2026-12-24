from __future__ import annotations

import json
import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QKeyEvent, QWheelEvent
from PySide6.QtTest import QTest

from taskfy.core.errors import ValidationError
from taskfy.integrations.system import hands, loopback, screen
from taskfy.link.errors import LinkError
from taskfy.link.line import Line
from taskfy.ui import screen_remote
from taskfy.ui.control_remote import ALLOWED
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.screen_remote import CONTROL, WATCH
from taskfy.ui.screen_watch import join_events, put_together
from taskfy.ui.utils.worker import run_in_background
from tests.test_link_ui import pair_of, wait  # noqa: F401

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
    wait(lambda: page.parts.currentIndex() == 0)
    assert window.sidebar.isVisible() and page.watch is None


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


def test_no_agent_tool_reaches_the_screen():
    from pathlib import Path

    import taskfy.integrations.agents as agents

    for file in [*Path(agents.__file__).parent.glob("*.py"), Path(screen_remote.__file__).parent / "agent_hands.py"]:
        text = file.read_text(encoding="utf-8")
        assert "ao-vivo" not in text and "screen_door" not in text and "control.live" not in text
