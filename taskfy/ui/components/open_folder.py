"""Before using a folder that other people of this computer can open, the person is told."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from taskfy.integrations.system.neighbours import open_to_others
from taskfy.ui.components.widgets import confirm


def warn_if_open(source, folder: Path, use: Callable[[], object]) -> None:
    if not open_to_others(folder):
        use()
        return
    confirm(
        source,
        "Outras pessoas podem abrir esta pasta",
        "Quem entra neste computador com outro usuário do Windows consegue ver o que está nela. Para ficar só com você, "
        "escolha uma pasta dentro de Documentos.",
        "Usar mesmo assim",
        use,
    )
