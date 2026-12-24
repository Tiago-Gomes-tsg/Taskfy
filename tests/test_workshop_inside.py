"""Programs of the workshop inside Taskfy: their colours, their window and the page that holds them."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from test_reading_ui import wait, window  # noqa: F401
from test_workshop import github, package, workshop  # noqa: F401

from taskfy.core.errors import NotFoundError
from taskfy.integrations.craft import looks, tables
from taskfy.integrations.craft.programs import PROGRAMS
from taskfy.integrations.system import guest
from taskfy.ui.components import program_room
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.themes import palettes, theme

ROLES = set(looks._shades(theme.colors())) | {"="}


def every_palette() -> list[dict[str, str]]:
    return [palette.tokens() for palette in palettes.PALETTES.values()]


def rgba(color: str) -> bytes:
    return bytes.fromhex(color.lstrip("#")) + b"\xff"


def put_program(folder, key: str, content: bytes):
    place = folder / key
    place.mkdir(parents=True)
    exe = place / f"{key}.exe"
    exe.write_bytes(content)
    return exe


def header(code_size: int) -> bytes:
    """The start of an .exe with one section of code, from byte 512."""
    data = bytearray(512)
    data[0x3C:0x40] = (64).to_bytes(4, "little")
    data[64 + 20 : 64 + 22] = (16).to_bytes(2, "little")
    first = 64 + 24 + 16
    data[first + 16 : first + 20] = code_size.to_bytes(4, "little")
    data[first + 20 : first + 24] = (512).to_bytes(4, "little")
    return bytes(data)


# Colours


def test_every_colour_in_the_tables_has_a_known_role():
    for key, group in tables.TABLES.items():
        assert key in PROGRAMS
        for item in " ".join(group).split():
            old, role = item.split(":")
            assert role in ROLES and (old == "?" or len(bytes.fromhex(old)) == 3)
    for group in (tables.PAIRS, tables.LOOSE):
        for key, text in group.items():
            assert key in PROGRAMS
            olds = [item.split(":")[0] for item in text.split()]
            assert len(olds) == len(set(olds)), key
            assert {item.split(":")[1] for item in text.split()} <= ROLES
            assert all(len(bytes.fromhex(color)) == 3 for old in olds for color in old.split("/"))


def test_texts_can_be_read_with_every_theme():
    found = every_palette()
    assert len(found) > 1
    for colors in found:
        shades = looks._shades(colors)
        for ground in ("bg", "sidebar", "surface", "surface_2", "input"):
            for role in ("muted", "link", "good", "warn", "bad"):
                assert looks._contrast(shades[role], shades[ground]) >= 4.5 or shades[role] == shades["text"]
        assert looks._contrast(shades["on_accent"], shades["accent"]) >= 4.5
        assert looks._contrast("#FFFFFF", shades["strong"]) >= 4.5


def test_a_theme_inside_the_program_is_rewritten_in_the_same_space(tmp_path):
    old = json.dumps({"schema": "craft-design-theme", "id": "x.dark", "name": "Dark", "variants": "dark", "pad": "é" * 400}, ensure_ascii=False)
    old = old.encode()
    exe = put_program(tmp_path, "pdfcraft", b"before" + old + b"after")
    for colors in every_palette()[:2]:
        assert looks.dress(tmp_path, "pdfcraft", colors) == ([], {})
        data = exe.read_bytes()
        assert data.startswith(b"before") and data.endswith(b"after") and len(data) == len(old) + 11
        made = json.loads(data[6:-5])
        assert (made["id"], made["name"], made["variants"]) == ("x.dark", "Dark", "dark")
        assert made["dark"]["surface.panel"] == colors["surface"]


def test_colours_in_tables_and_in_instructions_follow_the_theme(tmp_path, monkeypatch):
    monkeypatch.setitem(looks.TABLES, "gridcraft", ("010203:bg ?:text 040506:=",))
    monkeypatch.setitem(looks.PAIRS, "gridcraft", "0a0b0c/0d0e0f:sidebar")
    monkeypatch.setitem(looks.LOOSE, "gridcraft", "212223:muted")
    light, dark, loose = rgba("0a0b0c"), rgba("0d0e0f"), rgba("212223")
    code = b"\x90" * 16 + b"\xb8" + light + b"\xb9" + dark + b"\x90" * 40 + b"\xb8" + light + b"\x90" * 40  # The second has no pair.
    code += b"\xba" + loose + b"\x90" * 8 + b"\x00" + loose  # The last one is a coincidence.
    code = code.ljust(256, b"\x90")
    table = rgba("010203") + rgba("777777") + rgba("040506")
    exe = put_program(tmp_path, "gridcraft", header(len(code)) + code + table)
    first, second = every_palette()[:2]
    looks.dress(tmp_path, "gridcraft", first)
    looks.dress(tmp_path, "gridcraft", second)

    data, shades = exe.read_bytes(), looks._shades(second)
    assert data[-12:] == rgba(shades["bg"]) + rgba(shades["text"]) + rgba("040506")
    painted = data[512 : 512 + len(code)]
    assert painted.count(rgba(shades["sidebar"])) >= 2
    assert painted.count(light) == 1 and dark not in painted
    assert painted.count(loose) == 1


def test_an_updated_program_is_searched_again(tmp_path, monkeypatch):
    monkeypatch.setitem(looks.TABLES, "gridcraft", ("010203:bg",))
    exe = put_program(tmp_path, "gridcraft", header(16) + b"\x90" * 16 + rgba("010203"))
    colors = theme.colors()
    looks.dress(tmp_path, "gridcraft", colors)
    exe.write_bytes(header(32) + b"\x90" * 32 + rgba("010203"))
    looks.dress(tmp_path, "gridcraft", colors)
    assert exe.read_bytes().endswith(rgba(colors["bg"]))


def test_programs_that_watch_a_folder_get_the_theme_there(tmp_path):
    exe = put_program(tmp_path, "photocraft", b"..CRAFT_SUITE_DIR..")
    first, second = every_palette()[:2]
    arguments, variables = looks.dress(tmp_path, "photocraft", first)
    assert arguments == [] and variables == {"CRAFT_SUITE_DIR": str(tmp_path / "temas")}
    assert exe.read_bytes() == b"..CRAFT_SUITE_DIR.."
    assert looks.follows_live(tmp_path, "photocraft") and not looks.follows_live(tmp_path, "gridcraft")

    chosen = tmp_path / "temas" / "selection.json"
    before = json.loads(chosen.read_text())
    before["apps"] = {"photocraft": {"theme": "outro", "zoom": 2}}
    chosen.write_text(json.dumps(before))
    looks.dress_open(tmp_path, second)
    after = json.loads(chosen.read_text())
    assert after["revision"] == before["revision"] + 1
    assert after["apps"] == {"photocraft": {"zoom": 2}}
    looks.dress_open(tmp_path, second)
    assert json.loads(chosen.read_text()) == after  # Nothing new, nothing written.


def test_anicraft_and_craft_anything(tmp_path, monkeypatch):
    arguments, _ = looks.dress(tmp_path, "anicraft", theme.colors())
    assert arguments[0] == "--theme" and json.loads(Path(arguments[1]).read_text(encoding="utf-8"))["name"] == "Taskfy"

    monkeypatch.setenv("CRAFT_ANYTHING_CONFIG_DIR", str(tmp_path / "config"))
    settings = tmp_path / "config" / "settings.toml"
    looks._keep_first_table()
    assert settings.read_text() == 'theme = "studio"\n'
    settings.write_text('a = 1\ntheme = "paper"\n')
    looks._keep_first_table()
    assert settings.read_text() == 'a = 1\ntheme = "paper"\n'  # A choice of the person stays.


# Service


def test_open_starts_with_the_colours_and_only_if_still_wanted(workshop, github, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **options: started.append((command, options)) or "process")
    with pytest.raises(NotFoundError, match="não está instalado"):
        workshop.open("pdfcraft", theme.colors())
    github["pdfcraft"] = ("1.0.0", package("pdfcraft", "CRAFT_SUITE_DIR"), None)
    workshop.install("pdfcraft")
    assert workshop.open("pdfcraft", theme.colors(), lambda: False) is None and started == []
    assert workshop.open("pdfcraft", theme.colors()) == "process"
    assert started[0][1]["env"]["CRAFT_SUITE_DIR"] == str(workshop.folder / "temas")

    def broken(*_):
        raise OSError

    monkeypatch.setattr(looks, "dress", broken)
    assert workshop.open("pdfcraft", theme.colors()) == "process"  # With its own colours.


# Page


@pytest.fixture()
def page(window, github, monkeypatch):  # noqa: F811
    """The page with two programs installed. Each one is a Python that waits, with a pretended window."""
    page = window.pages["workshop"]
    for key in ("pdfcraft", "gridcraft"):
        github[key] = ("1.0.0", package(key), None)
        page.service.install(key)
    page.refresh()
    processes, asked = [], []

    def start(key, _colors, wanted=lambda: True):
        if not wanted():
            return None
        processes.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]))
        return processes[-1]

    monkeypatch.setattr(page.service, "open", start)
    monkeypatch.setattr(guest, "find", lambda pid: pid)
    monkeypatch.setattr(guest, "alive", lambda _handle: True)
    monkeypatch.setattr(guest, "ask_to_close", asked.append)
    for name in ("bring_in", "keep_in", "fit", "focus", "send_out", "show", "keep_icons"):
        monkeypatch.setattr(guest, name, lambda *_: None)
    monkeypatch.setattr(guest, "icons", lambda _window: (0, 0))
    page.processes, page.asked = processes, asked
    yield page
    for process in processes:
        process.kill()
        process.wait()
    for room in page.rooms.values():
        room.timer.stop()


def test_program_opens_in_the_page_and_leaves_when_it_closes(page):
    page.open_program("pdfcraft")
    assert page.mode == "pdfcraft"
    wait(lambda: page.rooms["pdfcraft"].handle)
    page.open_program("pdfcraft")  # Already open: only goes there.
    page.open_program("gridcraft")
    wait(lambda: page.rooms["gridcraft"].handle)
    assert len(page.processes) == 2

    page.close_program()
    assert page.asked == [page.processes[1].pid]
    assert "gridcraft" in page.rooms  # It may be asking about what was not saved.
    page.processes[1].kill()
    wait(lambda: "gridcraft" not in page.rooms)
    assert page.mode == "programs" and list(page.rooms) == ["pdfcraft"]


def test_giving_up_before_the_program_opens(page, monkeypatch):
    monkeypatch.setattr(guest, "find", lambda _pid: 0)
    page.open_program("pdfcraft")
    page.close_program()
    wait(lambda: not page.rooms)
    assert all(process.wait(5) is not None for process in page.processes)


def test_a_program_that_fails_to_open_gives_the_place_back(page, monkeypatch):
    def fail(*_):
        raise NotFoundError("O PdfCraft não está instalado.")

    monkeypatch.setattr(page.service, "open", fail)
    page.open_program("pdfcraft")
    wait(lambda: not page.rooms)
    assert page.mode == "programs"


def test_program_steps_aside_while_a_dialog_is_open(page, window):  # noqa: F811
    window.show()
    window.show_page("workshop")
    page.open_program("pdfcraft")
    room = page.rooms["pdfcraft"]
    wait(lambda: room.handle)
    window.quick_command()
    wait(lambda: room.floor.isHidden())
    for item in window.centralWidget().findChildren(ModalOverlay):
        item.close()
    wait(lambda: not room.floor.isHidden())


def test_program_steps_aside_for_the_game_that_the_user_asked_for(page, window):  # noqa: F811
    window.services.settings_service.set("threat.volume", "0")
    window.show()
    window.show_page("workshop")
    page.open_program("pdfcraft")
    room = page.rooms["pdfcraft"]
    wait(lambda: room.handle)
    assert window.threat.reason()  # It never comes by itself here.
    window.threat.call(asked=True)
    wait(lambda: window.threat.active() and room.floor.isHidden())
    window.threat.stop()
    wait(lambda: not room.floor.isHidden())
    assert room.process.poll() is None


def test_closing_taskfy_gives_the_window_back_first(page, window, monkeypatch):  # noqa: F811
    """Windows ends the programs whose window is still inside when the window of Taskfy goes away."""
    monkeypatch.setattr(program_room, "GOODBYE", 0.1)
    events = []
    monkeypatch.setattr(guest, "send_out", lambda _handle: events.append("out"))
    monkeypatch.setattr(guest, "show", lambda _handle: events.append("shown"))
    window.show()
    window.show_page("workshop")
    page.open_program("pdfcraft")
    wait(lambda: page.rooms["pdfcraft"].handle)
    window.force_quit = True
    window.close()
    assert events == ["out", "shown"]  # It is asking about what was not saved, so it goes on by itself.
    assert page.processes[0].poll() is None
    page.leave_programs()
    assert events == ["out", "shown"]
