from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPushButton, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.cyber import protection
from taskfy.core.time_utils import format_moment, utc_now_iso
from taskfy.ui.components.check_list import CheckList, CheckRow
from taskfy.ui.components.defense_panel import DefensePanel
from taskfy.ui.components.pentest_panel import PentestPanel
from taskfy.ui.components.widgets import button, label, last_line, page_layout, row, toast
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import run_in_background

# Where Windows lets the person act on each check. The page itself never changes a setting.
WINDOWS_PAGES = {
    "realtime": "windowsdefender://threat",
    "tamper": "windowsdefender://threat",
    "pua": "windowsdefender://appbrowser",
    "encryption": "ms-settings:deviceencryption",
    "memory_integrity": "windowsdefender://devicesecurity",
    "rdp": "ms-settings:remotedesktop",
    "network": "ms-settings:network-status",
    "patches": "ms-settings:windowsupdate",
}
MODES = (("protection", "Proteção", "shield"), ("defense", "Defesa", "tools"), ("pentest", "Pentest", "search"))


class SecurityPage(QWidget):
    """Protection of this computer, and the tools that look at it and at the network of the person."""

    navigate_requested = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.security_service
        self.analyzing = self.analyzed = False
        self.mode_buttons: dict[str, QPushButton] = {}
        for key, text, icon_name in MODES:
            mode = QPushButton(text)
            mode.setCheckable(True)
            mode.setIcon(icon(icon_name))
            mode.clicked.connect(lambda _checked=False, k=key: self.set_mode(k))
            self.mode_buttons[key] = mode
        learn = button("Aprender", lambda: self.navigate_requested.emit("cyber"), "terminal")
        learn.setToolTip("Abre as salas de treino e a trilha, em Estudo, Cibersegurança.")
        root = page_layout(self, "Segurança", *self.mode_buttons.values(), learn)
        self.stack = QStackedWidget()
        self.defense = DefensePanel(self.service)
        self.pentest = PentestPanel(self.service)
        for page in (self._build_protection(), self.defense, self.pentest):
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        self.mode = ""
        self._select("protection")

    def _select(self, key: str) -> None:
        self.mode = key
        for name, mode in self.mode_buttons.items():
            mode.setChecked(name == key)
        self.stack.setCurrentIndex(list(self.mode_buttons).index(key))

    def set_mode(self, key: str) -> None:
        self._select(key)
        self.refresh()

    def open_tool(self, place: str) -> None:
        """A tab, or one of the tools of the Pentest tab."""
        if place in self.mode_buttons:
            self.set_mode(place)
            return
        self.set_mode("pentest")
        self.pentest.show_tool(place)

    def refresh(self) -> None:
        if self.mode == "protection" and not self.analyzed and not self.analyzing:
            self.analyze()
        elif self.mode == "defense":
            self.defense.refresh()
        elif self.mode == "pentest":
            self.pentest.refresh()

    # Protection

    def _build_protection(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        self.summary = label("", "SectionTitle")
        self.analyzed_at = label("", wrap=False)
        self.analyze_button = button("Analisar de novo", self.analyze, "restore")
        head = row(self.summary, self.analyzed_at, self.analyze_button, spacing=12)
        head.setStretch(0, 1)
        root.addLayout(head)
        root.addWidget(label("O Taskfy só olha e explica. Quem muda a configuração é você, no Windows. Antivírus e firewall ficam em Ferramentas, Saúde."))
        self.checks = CheckList()
        root.addWidget(self.checks.area, 1)
        return page

    def analyze(self) -> None:
        self.analyzing = True
        self.analyze_button.setEnabled(False)
        self.summary.setText("Analisando a proteção...")

        def done(checks: list[protection.Check]) -> None:
            self.analyzing, self.analyzed = False, True
            self.analyze_button.setEnabled(True)
            self.analyzed_at.setText(format_moment(utc_now_iso()))
            self.show_protection(checks)

        def failed(error: str) -> None:
            self.analyzing = False
            self.analyze_button.setEnabled(True)
            self.summary.setText("A análise não terminou")
            toast(self, last_line(error, "Tente de novo."))

        run_in_background(self, self.service.protection, done, failed)

    def show_protection(self, checks: list[protection.Check]) -> None:
        self.summary.setText(_summary(checks))
        rows = []
        for check in checks:
            address = WINDOWS_PAGES.get(check.key) if check.state in {"bad", "warn"} else None
            rows.append(CheckRow(check, ("Abrir no Windows", address) if address else None, "Sem dados"))
        self.checks.show(rows)


def _summary(checks: list[protection.Check]) -> str:
    bad = sum(check.state == "bad" for check in checks)
    warn = sum(check.state == "warn" for check in checks)
    parts = []
    if bad:
        parts.append("1 problema" if bad == 1 else f"{bad} problemas")
    if warn:
        parts.append("1 ponto de atenção" if warn == 1 else f"{warn} pontos de atenção")
    return " e ".join(parts) or "Nenhum problema encontrado"
