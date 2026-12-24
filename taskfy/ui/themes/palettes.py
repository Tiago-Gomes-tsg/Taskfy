"""Colours of every Taskfy theme. `theme.py` turns them into the stylesheet."""

from __future__ import annotations

from dataclasses import dataclass

ROLES = (
    "bg", "sidebar", "surface", "surface_2", "surface_3",
    "text", "muted", "disabled",
    "border", "line",
    "primary", "on_primary", "secondary", "accent", "danger",
    "input", "input_border",
)  # fmt: skip


@dataclass(frozen=True)
class Palette:
    name: str
    light: bool
    colors: str  # one colour per role, in the order of ROLES
    hologram: bool = False  # Thin lines of light, and drawings made of characters.

    def tokens(self) -> dict[str, str]:
        tokens = dict(zip(ROLES, self.colors.split(), strict=True))
        tokens["backdrop"] = "rgba(24, 18, 24, 120)" if self.light else "rgba(5, 4, 7, 170)"
        tokens["glyphs"] = "dark" if self.light else "light"
        return tokens


# The key is stored in the profile: do not rename one that was already released.
PALETTES = {
    "dark": Palette("Escuro", False, """
        #19151F #211B29 #282131 #332A3E #42364F
        #FFF7EC #BDADC0 #76687C
        #050407 #40354B
        #FF79A8 #181218 #FFC170 #55D48B #FF7C93
        #1F1926 #5A4A68"""),
    "hologram": Palette("Holograma", False, """
        #0B0711 #0E0916 #140D1E #1D1329 #2C1C3D
        #FFF3F8 #C6AEC8 #7D6786
        #6B3553 #34203F
        #FF79A8 #181218 #FFC170 #55D48B #FF8A8A
        #100A19 #84466A""", hologram=True),
    "midnight": Palette("Meia-noite", False, """
        #0E1524 #131C2F #19243A #22304B #2E3F60
        #EEF4FF #A6B6D2 #62718E
        #04070D #2B3A57
        #6FB1FF #0B1220 #FFD27A #5FD6A2 #FF8D9B
        #111A2C #445A82"""),
    "ocean": Palette("Oceano", False, """
        #071C22 #0B262E #0F303A #174049 #20525D
        #E9FBFA #9DC4C6 #5A7F84
        #020B0E #1C4650
        #3FD9CF #04191C #FFD08A #7CE08F #FFA89E
        #0A232A #357079"""),
    "forest": Palette("Floresta", False, """
        #121A14 #18231B #1E2C22 #29392D #364B3B
        #F3F8EC #AFC2AE #6A7D6B
        #050805 #2F4234
        #9BD770 #10190D #F2C879 #66D3A0 #FF9F90
        #162019 #4C6751"""),
    "coffee": Palette("Café", False, """
        #1E1713 #281F19 #322720 #3F3229 #514136
        #FBF1E4 #CDB6A0 #857161
        #0A0705 #4A3B30
        #E9A66B #1E1309 #F3D08B #8CCB8A #FF9480
        #251C17 #6D5746"""),
    "wine": Palette("Vinho", False, """
        #1C0F16 #27151F #331C28 #422535 #553145
        #FFF0F3 #D2AAB8 #8A6473
        #080306 #4C2B3C
        #FF6F91 #210911 #FFC78A #6FD3A0 #FFA08A
        #23121B #72435A"""),
    "neon": Palette("Neon", False, """
        #0C0A1D #120F2A #1A1638 #251F4D #332B68
        #F4F1FF #B5ACDD #6D6496
        #03020A #322A63
        #22E6FF #071319 #FFE45E #3DF5A6 #FF7AB8
        #100D25 #5A4CA8"""),
    "black": Palette("Preto total", False, """
        #000000 #0A0A0A #111111 #1C1C1C #2A2A2A
        #F5F5F5 #ADADAD #6B6B6B
        #333333 #2A2A2A
        #FF79A8 #181218 #FFC170 #55D48B #FF8A9D
        #0D0D0D #4A4A4A"""),
    "contrast": Palette("Alto contraste", False, """
        #000000 #000000 #0B0B0B #1A1A1A #2B2B2B
        #FFFFFF #E6E6E6 #A0A0A0
        #FFFFFF #BFBFBF
        #FFE600 #000000 #FFE600 #4DFF88 #FF9C9C
        #000000 #FFFFFF"""),
    "light": Palette("Claro", True, """
        #FFF8E7 #FFE9DC #FFFDF7 #FFF3E2 #FFDFD3
        #181218 #66545F #A8979F
        #181218 #EBD8C8
        #FF78A6 #181218 #FFC66E #4BCB80 #B91C3E
        #FFFFFF #A58F92"""),
    "sepia": Palette("Sépia", True, """
        #F4EAD5 #EADCC0 #FBF4E4 #F1E5CC #E3D2B1
        #33261A #6A5643 #A6937B
        #3B2C1E #DCCBAA
        #C9793A #1E1208 #EBC06A #8DB870 #9E2B1E
        #FFFAEE #A58D6D"""),
    "mint": Palette("Menta", True, """
        #EEFAF4 #D9F2E6 #FBFFFD #E5F6EE #C9EADB
        #10241C #476257 #8FA79C
        #143026 #CBE5D9
        #3DBE8B #08201A #FFD479 #6BCB77 #B3263F
        #FFFFFF #7FA594"""),
    "lavender": Palette("Lavanda", True, """
        #F6F2FF #E9E1FC #FEFCFF #F0EAFD #DDD1F7
        #1F1833 #5C5279 #9C93B5
        #261D40 #DDD3F2
        #A98BF0 #1A1230 #FFCF7D #6CCB95 #B3204A
        #FFFFFF #9587B8"""),
    "sky": Palette("Céu", True, """
        #EFF6FF #DCEAFB #FBFDFF #E6F0FC #CDE0F7
        #10203A #475B7A #8E9DB5
        #13284A #CDDDF0
        #5AA5F2 #0A1930 #FFD071 #62CB92 #B4233C
        #FFFFFF #7F97B8"""),
    "manga": Palette("Mangá", True, """
        #FFFFFF #F2F2F2 #FFFFFF #F1F1F1 #DEDEDE
        #111111 #505050 #969696
        #111111 #D2D2D2
        #1A1A1A #FFFFFF #E4E4E4 #BDBDBD #B00020
        #FFFFFF #777777"""),
}  # fmt: skip


def palette_for(preference: str, *, system_is_light: bool = False) -> Palette:
    """The palette for a stored preference. "system" and unknown values follow the default themes."""
    if preference == "system":
        preference = "light" if system_is_light else "dark"
    return PALETTES.get(preference, PALETTES["dark"])
