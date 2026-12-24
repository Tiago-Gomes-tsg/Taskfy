from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from taskfy.ui.icons.icon_loader import svg_path


class SystemTray(QSystemTrayIcon):
    def __init__(
        self,
        parent: QWidget,
        *,
        open_window: Callable[[], None],
        create_task: Callable[[], None],
        toggle_focus: Callable[[], None],
        toggle_music: Callable[[], None],
        next_music: Callable[[], None],
        create_backup: Callable[[], None],
        quit_app: Callable[[], None],
    ):
        super().__init__(QIcon(str(svg_path("app_icon"))), parent)
        self.open_window = open_window
        self.create_task = create_task
        self.toggle_focus = toggle_focus
        self.toggle_music = toggle_music
        self.next_music = next_music
        self.create_backup = create_backup
        self.quit_app = quit_app
        self.setToolTip("Taskfy")
        self.menu = QMenu(parent)
        self._build_menu()
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)

    def _build_menu(self) -> None:
        self._add_action("Abrir Taskfy", self.open_window)
        self._add_action("Criar tarefa", self.create_task)
        self.menu.addSeparator()
        self._add_action("Iniciar ou pausar foco", self.toggle_focus)
        self._add_action("Tocar ou pausar música", self.toggle_music)
        self._add_action("Próxima música", self.next_music)
        self.menu.addSeparator()
        self._add_action("Fazer backup", self.create_backup)
        self.menu.addSeparator()
        self._add_action("Sair do Taskfy", self.quit_app)

    def _add_action(self, text: str, callback: Callable[[], None]) -> QAction:
        action = QAction(text, self.menu)
        action.triggered.connect(lambda _checked=False: callback())
        self.menu.addAction(action)
        return action

    def available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def explain(self) -> None:
        """Said once, when the window closes for the first time and the program stays."""
        if self.available() and self.isVisible():
            self.showMessage(
                "O Taskfy continua ligado",
                "Assim o celular não perde a conexão. Ele fica neste ícone, ao lado do relógio. "
                "Para encerrar, clique nele com o botão direito e escolha Sair do Taskfy.",
                QSystemTrayIcon.MessageIcon.Information,
                8000,
            )

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        }:
            self.open_window()
