from __future__ import annotations

from PySide6.QtWidgets import QStackedWidget, QWidget

from taskfy.ui.components.care_boost import BoostPanel
from taskfy.ui.components.care_clean import CleanPanel
from taskfy.ui.components.care_monitor import MonitorPanel
from taskfy.ui.components.care_space import SpacePanel
from taskfy.ui.components.care_tidy import TidyPanel
from taskfy.ui.components.widgets import check_tab, page_layout, tab_bar

MODES = (
    ("clean", "Limpar", "delete"),
    ("space", "Espaço", "drive"),
    ("tidy", "Organizar", "folder"),
    ("boost", "Otimizar", "evolution"),
    ("monitor", "Monitorar", "reports"),
)
PANELS = {"clean": CleanPanel, "space": SpacePanel, "tidy": TidyPanel, "boost": BoostPanel, "monitor": MonitorPanel}


class CarePage(QWidget):
    """Looks after this computer: cleaning, room on the disks, tidying, lighter Windows and what is being used."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.mode_buttons = tab_bar(MODES, self.set_mode)
        root = page_layout(self, "Manutenção", *self.mode_buttons.values())
        self.panels = {key: panel(services.care_service) for key, panel in PANELS.items()}
        self.stack = QStackedWidget()
        for panel in self.panels.values():
            self.stack.addWidget(panel)
        root.addWidget(self.stack, 1)
        self.mode = "clean"
        check_tab(self.mode_buttons, self.mode)

    def set_mode(self, key: str) -> None:
        self.mode = key
        check_tab(self.mode_buttons, key)
        self.stack.setCurrentWidget(self.panels[key])
        self.refresh()

    def refresh(self) -> None:
        self.panels[self.mode].refresh()
