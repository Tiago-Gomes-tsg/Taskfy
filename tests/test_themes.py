from __future__ import annotations

import re

import pytest

from taskfy.ui.themes import theme
from taskfy.ui.themes.palettes import PALETTES, palette_for


def _luminance(color: str) -> float:
    channels = (int(color[index : index + 2], 16) / 255 for index in (1, 3, 5))
    red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(one: str, other: str) -> float:
    high, low = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("key", PALETTES)
def test_theme_text_is_readable(key):
    t = PALETTES[key].tokens()
    assert all(re.fullmatch(r"#[0-9A-F]{6}", t[role]) for role in t if role not in {"backdrop", "glyphs"})
    pairs = [("text", back) for back in ("bg", "sidebar", "surface", "surface_2", "surface_3", "input")]
    pairs += [("muted", back) for back in ("bg", "sidebar", "surface", "surface_2")]
    pairs += [("on_primary", "primary"), ("danger", "surface"), ("danger", "surface_3")]
    low = {f"{a}/{b}": round(_contrast(t[a], t[b]), 2) for a, b in pairs if _contrast(t[a], t[b]) < 4.5}
    # Notices and check marks are always drawn with this dark colour.
    for role in ("secondary", "accent"):
        if _contrast("#181218", t[role]) < 4.5:
            low[role] = round(_contrast("#181218", t[role]), 2)
    assert not low


def test_system_and_unknown_preferences():
    assert palette_for("system", system_is_light=True) is PALETTES["light"]
    assert palette_for("system") is PALETTES["dark"]
    assert palette_for("tema-removido") is PALETTES["dark"]


def test_accent_overrides_the_theme():
    theme.use("ocean", accent="#FFC170")
    assert theme.color("primary") == "#FFC170"
    theme.use("ocean", accent="")
    assert theme.color("primary") == PALETTES["ocean"].tokens()["primary"]
    theme.use("dark")
