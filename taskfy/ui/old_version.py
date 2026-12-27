"""The question of whoever opens a new Taskfy while an older one is still open."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QVBoxLayout

from taskfy.integrations.system.predecessor import Farewell, Running
from taskfy.ui.components.widgets import button, label, row
from taskfy.ui.themes import theme


def _use_theme(database: Path) -> None:
    """The one the person chose, read without starting anything."""
    chosen, accent = "dark", None
    with contextlib.suppress(sqlite3.Error):
        connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            chosen = connection.execute("SELECT theme_preference FROM local_profile").fetchone()[0]
            accent = connection.execute("SELECT value FROM app_settings WHERE key = 'ui.accent'").fetchone()
        except TypeError:
            pass
        finally:
            connection.close()
    light = QGuiApplication.styleHints().colorScheme().name != "Dark"
    theme.use(chosen, system_is_light=light, accent=accent[0] if accent else None)


class OldVersion(QDialog):
    """Accepted when the older one has closed."""

    def __init__(self, running: Running, version: str, database: Path):
        super().__init__(None, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        _use_theme(database)
        self.running = running
        self.setWindowTitle("Taskfy: outra versão aberta")
        self.setStyleSheet(f"{theme.sheet()}\nOldVersion {{ background: {theme.color('bg')}; }}")
        self.setFixedWidth(500)
        self._farewell = Farewell(running, database)
        self._closing = False
        old = f"Taskfy {running.version}" if running.version else "Outro Taskfy"
        self.title = label(f"O {old} ainda está aberto" if running.version else f"{old} já está aberto", "SectionTitle")
        self.text = label(
            f"Ele pode estar escondido ao lado do relógio. Para usar o {version}, a versão aberta precisa sair. "
            "Seus dados continuam os mesmos. Antes, termine o que estiver escrevendo nela."
        )
        self.stay = button("Continuar na aberta", self.reject)
        self.change = button(f"Fechar e abrir o {version}", self._start, primary=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(self.title)
        layout.addWidget(self.text)
        layout.addLayout(row(1, self.stay, self.change))
        # Enter alone never closes the other program.
        self.stay.setDefault(True)
        self.stay.setFocus()
        self._timer = QTimer(self, interval=150)
        self._timer.timeout.connect(self._look)

    def _start(self) -> None:
        self._closing = True
        self.stay.setEnabled(False)
        self.change.setEnabled(False)
        self.text.setText("Esperando a versão aberta salvar e sair...")
        self._farewell.begin()
        self._timer.start()

    def _look(self) -> None:
        answer = self._farewell.step()
        if not answer:
            return
        self._timer.stop()
        self._closing = False
        if answer == "gone":
            self.accept()
            return
        self.title.setText("A versão aberta não saiu")
        self.text.setText(
            "Não forcei nada, para você não perder dados. Veja se ela está esperando uma resposta sua. Depois, clique "
            "com o botão direito no ícone do Taskfy ao lado do relógio, escolha Sair do Taskfy e abra este de novo."
        )
        self.change.hide()
        self.stay.setText("Entendi")
        self.stay.setEnabled(True)

    def reject(self) -> None:
        if not self._closing:  # The preference of the other one must be put back first.
            super().reject()
