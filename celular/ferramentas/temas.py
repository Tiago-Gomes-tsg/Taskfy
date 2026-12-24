"""Copia as cores e as sugestões do Taskfy de PC para o celular: python ferramentas/temas.py"""

import json
import sys
from dataclasses import asdict
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from taskfy.core.cyber import lessons  # noqa: E402
from taskfy.core.services.anime_service import OFFICIAL_SITES, READY  # noqa: E402
from taskfy.core.services.reading_service import SUGGESTIONS  # noqa: E402
from taskfy.integrations.world import sources  # noqa: E402
from taskfy.ui.themes.palettes import PALETTES  # noqa: E402
from taskfy.ui.threat.sounds import RECIPES  # noqa: E402
from taskfy.ui.world import paint, renderer, view  # noqa: E402

themes = {key: {"name": p.name, "light": p.light, **p.tokens()} for key, p in PALETTES.items()}
ready = {"catalogs": SUGGESTIONS, "playlists": READY, "services": OFFICIAL_SITES}
study = {
    "rules": lessons.RULES,
    "lessons": [asdict(lesson) for lesson in lessons.LESSONS],
    "training": lessons.TRAINING,
    "deck": lessons.DECK,
    "cards": lessons.CARDS,
}
# The globe of the phone uses the same drawings and colours.
world = {
    "shaders": {
        name: getattr(renderer, name)
        for name in (
            "CAMERA", "BODY_VERTEX", "BODY", "LINE_VERTEX", "INK", "WIND_VERTEX", "WIND", "POINT_VERTEX", "POINT",
        )
    },
    "scales": {key: asdict(scale) for key, scale in paint.SCALES.items()},
    "looks": {key: asdict(look) for key, look in view.LOOKS.items() if key != "starlink"},
    "events": sources.EVENT_KINDS,
    "ships": sources.SHIP_KINDS,
}  # fmt: skip
for name, data in (("temas", themes), ("sugestoes", ready), ("trilha", study), ("mundo", world), ("ameaca/sons", RECIPES)):
    target = root / "celular" / "src" / f"{name}.json"
    text = json.dumps(data, ensure_ascii=False, indent=1)
    if name != "mundo":
        text = text.replace("&&", "&")  # The buttons of the PC write "&" as "&&".
    target.write_text(text + "\n", encoding="utf-8")
