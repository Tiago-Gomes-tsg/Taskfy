"""Gives the colours of the Taskfy theme to the ArtCraft programs.

There are four ways, and each program tells by itself which one it understands:
- it watches a folder of themes (CRAFT_SUITE_DIR), and changes its colours while it is open;
- it carries its themes as JSON text inside the .exe, and they are rewritten there, in the same space;
- it carries a plain table of colours inside the .exe, which is rewritten too;
- it takes a theme file when it starts (AniCraft).
"""

from __future__ import annotations

import json
import mmap
import os
import re
from pathlib import Path

from taskfy.integrations.craft.programs import PROGRAMS
from taskfy.integrations.craft.tables import LOOSE, PAIRS, TABLES, TEXTS

Colors = dict[str, str]  # the roles of a Taskfy theme, as in `taskfy.ui.themes.palettes`

SUITE_VARIABLE = "CRAFT_SUITE_DIR"
THEME_ID = "taskfy.app"
MARKS_FILE = "taskfy-cores.json"
_THEME_START = re.compile(rb'\{\s*"schema"\s*:\s*"craft-design-theme"')
_THEME_LIMIT = 65536


def dress(folder: Path, key: str, colors: Colors) -> tuple[list[str], dict[str, str]]:
    """Prepare a program that is about to start. Returns what to add to its command and to its environment."""
    shades = _shades(colors)
    themes = folder / "temas"
    if key == "anicraft":
        themes.mkdir(parents=True, exist_ok=True)
        file = themes / "anicraft.json"
        file.write_text(json.dumps(_anicraft_theme(shades)), encoding="utf-8")
        return ["--theme", str(file)], {}
    if key == "craft-anything":
        _keep_first_table()
    exe = folder / key / f"{key}.exe"
    marks = _marks(exe, key)
    if marks["watches"]:
        dress_open(folder, colors)
        return [], {SUITE_VARIABLE: str(themes)}
    _paint(exe, key, marks, shades)
    return [], {}


def _keep_first_table() -> None:
    """craft-anything has two sets of colours and picks one by the theme of Windows. Only the first is a table."""
    folder = os.environ.get("CRAFT_ANYTHING_CONFIG_DIR") or Path(os.environ.get("APPDATA", Path.home())) / "craft-anything"
    file = Path(folder) / "settings.toml"
    try:
        old = file.read_text(encoding="utf-8") if file.exists() else 'theme = "system"\n'
        new = re.sub(r'(?m)^theme = "(system)?"$', 'theme = "studio"', old)
        if new != old:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(new, encoding="utf-8")
    except (OSError, ValueError):
        pass  # It opens with its own colours.


def follows_live(folder: Path, key: str) -> bool:
    """Whether the program changes its colours while it is open."""
    try:
        return bool(json.loads((folder / key / MARKS_FILE).read_text(encoding="utf-8"))["watches"])
    except (OSError, ValueError, LookupError, TypeError):
        return False


def dress_open(folder: Path, colors: Colors) -> None:
    """Write the theme where the programs watch. The ones that are open change within a second."""
    themes = folder / "temas"
    (themes / "library").mkdir(parents=True, exist_ok=True)
    chosen = themes / "selection.json"
    try:
        found = json.loads(chosen.read_text(encoding="utf-8"))
        now = found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        now = {}
    theme = _suite_theme(_shades(colors), THEME_ID, "Taskfy", "both")
    file = themes / "library" / f"{THEME_ID}.json"
    mode = "light" if _is_light(colors["bg"]) else "dark"
    suite = {**_part(now, "suite"), "theme": {"light": THEME_ID, "dark": THEME_ID}, "mode": mode}
    # What a program chose for itself stays, except the colours.
    own = {
        app: {name: value for name, value in choice.items() if name not in ("theme", "mode")}
        for app, choice in _part(now, "apps").items()
        if isinstance(choice, dict)
    }
    wanted = {**now, "schema_version": 2, "suite": suite, "apps": own, "shown": [THEME_ID], "adopted": sorted(PROGRAMS)}
    if wanted == now and file.is_file() and file.read_bytes() == theme:
        return
    for name in ("revision", "library_revision"):
        wanted[name] = (now[name] if isinstance(now.get(name), int) else 0) + 1
    _write_whole(file, theme)
    _write_whole(chosen, json.dumps(wanted).encode())


def _part(data: dict, name: str) -> dict:
    found = data.get(name)
    return found if isinstance(found, dict) else {}


def _write_whole(path: Path, content: bytes) -> None:
    fresh = path.with_suffix(".novo")
    fresh.write_bytes(content)
    os.replace(fresh, path)


# Inside the .exe


def _marks(exe: Path, key: str) -> dict:
    """Where the colours are inside the program. Looked for once for each installed version."""
    notes = exe.with_name(MARKS_FILE)
    size = exe.stat().st_size
    try:
        found = json.loads(notes.read_text(encoding="utf-8"))
        if found["size"] == size:
            return found
    except (OSError, ValueError, LookupError, TypeError):
        pass
    found = {"size": size, "watches": False, "themes": [], "spots": [], "painted": ""}
    with exe.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        found["watches"] = data.find(SUITE_VARIABLE.encode()) >= 0
        if not found["watches"]:
            found["spots"] = list({**dict(_code_spots(key, data)), **dict(_table_spots(key, data))}.items())
            for start in [match.start() for match in _THEME_START.finditer(data)]:
                if theme := _read_theme(data[start : start + _THEME_LIMIT]):
                    found["themes"].append([start, *theme])
    notes.write_text(json.dumps(found), encoding="utf-8")
    return found


def _read_theme(data: bytes) -> tuple[int, str, str, str] | None:
    # Latin-1 has one character for each byte, so the end of the text is the number of bytes.
    try:
        theme, size = json.JSONDecoder().raw_decode(data.decode("latin-1"))
        return size, theme["id"], theme["name"], theme.get("variants", "both")
    except (ValueError, LookupError):
        return None


def _paint(exe: Path, key: str, marks: dict, shades: Colors) -> None:
    look = json.dumps(shades, sort_keys=True)
    if marks["painted"] == look or not (marks["themes"] or marks["spots"]):
        return
    pieces = [(start, _suite_theme(shades, name_id, name, variants, size)) for start, size, name_id, name, variants in marks["themes"]]
    pieces += [(start, _written(shades, role)) for start, role in marks["spots"]]
    try:
        with exe.open("r+b") as file:
            for start, piece in pieces:
                file.seek(start)
                file.write(piece)
    except PermissionError:
        return  # It is open somewhere else, with the colours it had.
    exe.with_name(MARKS_FILE).write_text(json.dumps({**marks, "painted": look}), encoding="utf-8")


def _table_spots(key: str, data) -> list[tuple[int, str]]:
    """The place of each colour that is in a table, and the role that replaces it."""
    spots = []
    for table in TABLES.get(key, ()):
        colors = [item.split(":") for item in table.split()]
        pattern = b"".join(b"...." if old == "?" else re.escape(_bytes(old)) for old, _role in colors)
        if found := re.search(pattern, data, re.DOTALL):
            spots += [(found.start() + 4 * index, role) for index, (_old, role) in enumerate(colors) if role != "="]
    return spots


def _code_spots(key: str, data) -> list[tuple[int, str]]:
    """The same for the colours that are in the instructions and in the small blocks they load."""
    if key not in PAIRS and key not in LOOSE:
        return []
    spots, code = [], bytes(data)
    end = _end_of_code(code)

    def places(color: bytes, first: int = 0, last: int = len(code)):
        place = code.find(color, first, last)
        while place >= 0:
            yield place
            place = code.find(color, place + 1, last)

    for item in PAIRS.get(key, "").split():
        pair, role = item.split(":")
        light, dark = (_bytes(color) for color in pair.split("/"))
        for place in places(light, 0, end):
            if _is_loaded(code, place):
                near = [other for other in places(dark, max(place - 20, 0), place + 24) if _is_loaded(code, other)]
                spots += [(other, role) for other in (place, *near) if near]
    for item in LOOSE.get(key, "").split():
        color, role = item.split(":")
        for place in places(_bytes(color)):
            if _is_loaded(code, place) if place < end else _is_in_block(code, place):
                spots.append((place, role))
    if key in TEXTS:
        text, role = TEXTS[key]
        for place in places(text, 0, end):
            spots += [(place + 3, f"{role}/end"), (place + 9, f"{role}/start")]
    return spots


def _end_of_code(code: bytes) -> int:
    header = int.from_bytes(code[0x3C:0x40], "little")
    first = header + 24 + int.from_bytes(code[header + 20 : header + 22], "little")  # The section with the code.
    size, start = (int.from_bytes(code[first + at : first + at + 4], "little") for at in (16, 20))
    return start + size


def _is_loaded(code: bytes, place: int) -> bool:
    """Whether the 4 bytes are the number of a "mov" instruction, and not a coincidence."""
    before = code[place - 7 : place]
    if 0xB8 <= before[6] <= 0xBF or (before[1] in (0x48, 0x49) and 0xB8 <= before[2] <= 0xBF):
        return True
    return (
        (before[4] == 0xC7 and 0x40 <= before[5] <= 0x47)
        or (before[1] == 0xC7 and 0x80 <= before[2] <= 0x87)
        or before[3:6] == b"\xc7\x44\x24"
        or before[:3] == b"\xc7\x84\x24"
    )


def _is_in_block(code: bytes, place: int) -> bool:
    """Whether the 4 bytes are in a block of numbers with other colours or with a line width."""
    around = (code[at : at + 4] for at in (place - 8, place - 4, place + 4, place + 8))
    return place % 4 == 0 and any(word[3:] == b"\xff" or word == b"\0\0\x80\x3f" for word in around)


def _written(shades: Colors, role: str) -> bytes:
    name, _, part = role.partition("/")
    if part:
        text = shades[name].lower().encode()
        return text[:4] if part == "start" else text[3:]
    return _bytes(shades[name])


def _bytes(color: str) -> bytes:
    return bytes.fromhex(color.lstrip("#")) + b"\xff"


# Themes


def _suite_theme(shades: Colors, theme_id: str, name: str, variants: str, size: int = 0) -> bytes:
    """A theme of the ArtCraft suite. With `size`, it takes exactly that many bytes."""
    # Only names that every version knows: one unknown name makes the program refuse the whole theme.
    pins = {
        "surface.panel": "surface", "text.normal": "text", "surface.background": "bg", "surface.chrome": "sidebar",
        "surface.canvas": "bg", "surface.raised": "surface_2", "surface.sunken": "input", "text.muted": "muted",
        "line.border": "line", "line.divider": "line", "text.disabled": "disabled",
    }  # fmt: skip
    names = list(pins)
    modes = ("light", "dark") if variants == "both" else (variants,)
    while True:
        theme = {
            "schema": "craft-design-theme",
            "schema_version": 1,
            "id": theme_id,
            "name": name,
            "version": 1,
            "variants": variants,
            "seeds": {
                "neutral": shades["surface"],
                "accent": shades["primary"],
                "status": {"good": shades["good"], "warn": shades["warn"], "bad": shades["bad"], "info": shades["primary"]},
            },
            "shape": {"radius": {"control": 8, "surface": 10, "window": 12, "panel": 8, "button": 8}},
            **{mode: {pin: shades[pins[pin]] for pin in names} for mode in modes},
        }
        text = json.dumps(theme, separators=(",", ":")).encode()
        if not size or len(text) <= size:
            return text.ljust(size)
        names.pop()  # The last ones matter less.


def _anicraft_theme(shades: Colors) -> dict:
    roles = {
        "chrome": "sidebar", "panel": "surface", "panel_alt": "surface_2", "header": "surface_2", "hover": "surface_3",
        "active": "accent", "on_active": "on_accent", "icon": "muted", "icon_hot": "text", "field": "input",
        "border": "line", "control_edge": "edge", "separator": "line", "text": "text", "text_dim": "muted",
        "text_faint": "muted", "accent": "accent", "accent_dim": "surface_3", "accent_text": "link",
        "on_fill": "on_accent", "pasteboard": "bg", "span_empty": "surface_2", "row_active": "surface_3",
        "selection": "accent", "danger": "danger_fill", "error": "bad", "ok": "good",
    }  # fmt: skip
    base = "light" if _is_light(shades["bg"]) else "dark"
    return {"anicraft_theme": 1, "name": "Taskfy", "base": base, "colors": {role: shades[name] for role, name in roles.items()}}


def _shades(colors: Colors) -> Colors:
    """The colours of the theme, adjusted until they can be read on each surface of the programs."""
    grounds = [colors[name] for name in ("bg", "sidebar", "surface", "surface_2", "input")]
    text = colors["text"]

    def readable(color: str, ratio: float = 4.5) -> str:
        return _until(color, text, lambda now: all(_contrast(now, ground) >= ratio for ground in grounds))

    dark_ink = _contrast("#181218", colors["primary"]) >= _contrast("#FFFFFF", colors["primary"])
    # One text colour serves the main buttons and the ones that erase, so both get white or both get dark.
    ink, away = ("#181218", "#FFFFFF") if dark_ink and not _is_light(colors["bg"]) else ("#FFFFFF", "#000000")

    def filled(color: str) -> str:
        return _until(color, away, lambda now: _contrast(ink, now) >= 4.5)

    return {
        **{name: colors[name] for name in ("bg", "sidebar", "surface", "surface_2", "surface_3", "input", "line", "text", "disabled")},
        "primary": colors["primary"],
        "muted": readable(colors["muted"]),
        "faint": readable(_mix(colors["muted"], colors["disabled"], 0.5)),
        "edge": readable(colors["input_border"], 3),
        "accent": filled(colors["primary"]),
        "strong": _until(colors["primary"], "#000000", lambda now: _contrast("#FFFFFF", now) >= 4.5),  # Under white text.
        "white": "#FFFFFF",
        # FigCraft has one grey for its dark bar and for its light text, and picks one by the theme of Windows.
        "bar_or_ink": colors["sidebar" if _windows_is_dark() else "text"],
        "on_accent": ink,
        "danger_fill": filled(colors["danger"]),
        "link": readable(colors["primary"]),
        "good": readable(colors["accent"]),
        "warn": readable(colors["secondary"]),
        "bad": readable(colors["danger"]),
    }


def _windows_is_dark() -> bool:
    try:
        import winreg

        place = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, place) as folder:
            return winreg.QueryValueEx(folder, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False


def _until(color: str, target: str, enough) -> str:
    for step in range(21):
        if enough(now := _mix(color, target, step / 20)):
            return now
    return target


def _channels(color: str) -> tuple[int, int, int]:
    red, green, blue = bytes.fromhex(color.lstrip("#"))
    return red, green, blue


def _mix(one: str, other: str, part: float) -> str:
    pairs = zip(_channels(one), _channels(other), strict=True)
    return "#" + "".join(f"{round(a + (b - a) * part):02X}" for a, b in pairs)


def _brightness(color: str) -> float:
    parts = [value / 255 for value in _channels(color)]
    red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(one: str, other: str) -> float:
    low, high = sorted((_brightness(one), _brightness(other)))
    return (high + 0.05) / (low + 0.05)


def _is_light(color: str) -> bool:
    return _brightness(color) > 0.4
