"""Decides when the eye turns against the user, and stays away from what must not be interrupted."""

from __future__ import annotations

import random
import time

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
    QToolButton,
    QWidget,
)

from taskfy.ui import motion
from taskfy.ui.agent_state import IDLE
from taskfy.ui.components.companion import CONTROL, DRAWING, STEP, covers, free_spot
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.evolution_watch import seconds_away
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme

ON = "threat.on"
PACE = "threat.pace"
GAME = "threat.game"
# Each game with its name and where its record is. Without a choice, one of them is drawn each time.
GAMES = {"ship": ("Nave", "threat.best"), "music": ("Música", "threat.best_music")}
# Minutes of use between two appearances, on average, and the fewest of them.
PACES = {"rare": ("Raramente", 240, 60), "normal": ("Às vezes", 90, 25), "often": ("Toda hora", 25, 8)}
USUAL_PACE = "normal"
LOOK_MS = 2000
AWAY_SECONDS = 90
# Pages where a surprise would get in the way.
BUSY_PAGES = {
    "focus": "o Foco está aberto",
    "agent": "a conversa com ela está aberta",
    "study": "Estudar está aberto",
    "notes": "as Notas estão abertas",
    "schedule": "o Cronograma está aberto",
    "notebooks": "os Cadernos estão abertos",
    "bookshelf": "a Estante está aberta",
    "gym": "a Academia está aberta",
    "money": "Finanças está aberta",
    "github": "o GitHub está aberto",
    "workshop": "a Oficina está aberta",
    "cyber": "Cibersegurança está aberta",
    "security": "a Segurança está aberta",
    "camera": "a Câmera está aberta",
    "devices": "Aparelhos está aberto",
    "remote": "a Tela remota está aberta",
    "phone": "Celular está aberto",
    "evolution": "a Autoevolução está aberta",
    "account": "a Conta está aberta",
    "backup": "o Backup está aberto",
}


def game_of(settings) -> str:
    """Empty when it is drawn each time."""
    game = settings.get(GAME, "")
    return game if game in GAMES else ""


def pace_of(settings) -> str:
    pace = settings.get(PACE, USUAL_PACE)
    return pace if pace in PACES else USUAL_PACE


class PausedNotice(QFrame):
    """A small notice in the corner while something keeps the mode away."""

    def __init__(self, shell: QWidget, stack: QWidget, companion: QWidget):
        super().__init__(shell)
        self.stack, self.companion = stack, companion
        self.setObjectName("ThreatPaused")
        self.setStyleSheet(theme.sheet())
        self.reason = ""
        self._dismissed = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 5, 5)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        close = QToolButton()
        close.setIcon(icon("close"))
        close.setAutoRaise(True)
        close.setAccessibleName("Fechar aviso")
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self._dismiss)
        layout.addWidget(self.text)
        layout.addWidget(close)
        self.hide()

    def _dismiss(self) -> None:
        self._dismissed = self.reason
        self.hide()

    def tell(self, reason: str) -> None:
        if reason != self.reason:
            self.reason, self._dismissed = reason, ""
        if not reason or reason == self._dismissed:
            self.hide()
            return
        self.text.setText(f"Modo ameaça desativado enquanto {reason}.")
        self.setAccessibleName(self.text.text())
        self.adjustSize()
        self._place()

    def _place(self) -> None:
        """In the bottom left corner of the page, or near it when there is a button there."""
        page, area = self.stack.currentWidget(), self.stack.geometry().adjusted(10, 10, -10, -10)
        if page is None or area.width() < self.width() + 20:
            self.hide()
            return
        grid = covers(page, area.translated(-self.stack.pos()))
        grid[grid < DRAWING] = 0  # It may stay over an empty card, and a drawing is better than going far.
        grid[grid == DRAWING] = 2
        if self.companion.isVisible():
            there = self.companion.geometry().translated(-area.topLeft())
            grid[max(0, there.top() // STEP) : there.bottom() // STEP + 1, max(0, there.left() // STEP) : there.right() // STEP + 1] = CONTROL
        spot, cost = free_spot(grid, area, self.size(), QPoint(0, area.height() - self.height()))
        # Without a free place the mouse goes through it.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, cost >= CONTROL)
        self.move(spot)
        if self.isHidden():
            self.show()
            self.raise_()


class ThreatMode(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.settings = window.services.settings_service
        self.show = None
        self.chance = random.Random()
        self.due = False  # It wants to appear and waits for a good moment.
        self.minutes = 0.0  # Of use, since the last time.
        self._noise = None
        self._starting = False
        self._before = time.monotonic()
        self.notice = PausedNotice(window.centralWidget(), window.stack, window.companion)
        self._timer = QTimer(self, interval=LOOK_MS)
        self._timer.timeout.connect(self.look)
        self._timer.start()

    def active(self) -> bool:
        return self.show is not None

    def random_on(self) -> bool:
        """Whoever turned the animations off only gets it by asking."""
        return self.settings.get_bool(ON, True) and motion.on()

    # When

    def reason(self) -> str:
        """What the user is doing that a surprise would spoil. Empty when nothing."""
        window = self.window
        session = window.services.focus_service.active_session()
        if session and session.state == "running":
            return "a sessão de foco está contando"
        if reason := BUSY_PAGES.get(window.sidebar.active):
            return reason
        if window.day_teller.busy():
            return "ela conta o seu dia"
        if window.agent_state.state != IDLE:
            return "ela está trabalhando para você"
        page = window.stack.currentWidget()
        if page is not None and self._video_open(page):
            return "o vídeo está aberto"
        return ""

    @staticmethod
    def _video_open(page: QWidget) -> bool:
        from taskfy.ui.components.video_player import VideoPlayer

        return any(player.isVisible() for player in page.findChildren(VideoPlayer))

    def _dialog_open(self) -> bool:
        shell = self.window.centralWidget()
        return any(dialog.isVisible() for dialog in shell.findChildren(ModalOverlay))

    def _bad_moment(self) -> bool:
        """Something that ends soon: a dialog, a menu, a drag, or a text being written."""
        writing = self.window.focusWidget()
        text = ""
        if isinstance(writing, QLineEdit):
            text = writing.text()
        elif isinstance(writing, QTextEdit | QPlainTextEdit):
            text = "" if writing.isReadOnly() else writing.toPlainText()
        return bool(
            text
            or self._dialog_open()
            or QApplication.activePopupWidget()
            or QApplication.activeModalWidget()
            or QApplication.mouseButtons() != Qt.MouseButton.NoButton
        )

    def _in_front(self) -> bool:
        window = self.window
        return window.isVisible() and not window.isMinimized() and window.isActiveWindow()

    def look(self) -> None:
        now = time.monotonic()
        passed, self._before = min(10.0, now - self._before), now
        if self.show:
            if self._dialog_open():  # A dialog of Taskfy is always more important.
                self.stop()
            return
        if not self._in_front():
            return
        if not self.random_on():
            self.due = False
            self.notice.tell("")
            return
        reason = self.reason()
        self.notice.tell("" if self._dialog_open() else reason)
        if reason or seconds_away() > AWAY_SECONDS:
            return
        self.pass_time(passed / 60)
        if self.due and not self._bad_moment():
            self.call()

    def pass_time(self, minutes: float) -> None:
        """Each minute of use has the same small chance, so nobody can guess when it comes."""
        self.minutes += minutes
        _name, average, fewest = PACES[pace_of(self.settings)]
        if self.minutes >= fewest and self.chance.random() < minutes / (average - fewest):
            self.due = True

    # The show

    def call(self, *, asked: bool = False) -> None:
        if self.show or self._starting or self._dialog_open():
            return
        from taskfy.ui.threat.voice import Noise, volume_of

        self.window.day_teller.silence()  # Only when the user asked: by itself, it waits for the end.
        self._starting = True
        self.due, self.minutes = False, 0.0
        self._noise = self._noise or Noise(self.window.services.voice_service, self)
        self._noise.quiet = False
        self._noise.prepare(volume_of(self.settings), lambda: self._open(asked))

    def _open(self, asked: bool) -> None:
        self._starting = False
        # The sounds took a moment, and the user may have started something else.
        if self.show or self._dialog_open() or (not asked and (not self._in_front() or self.reason() or self._bad_moment())):
            self.due = not asked
            return
        window = self.window
        self.notice.hide()
        eye = window.companion
        start = QRect(eye.pos(), eye.size()) if eye.isVisible() else None
        game = game_of(self.settings) or self.chance.choice(list(GAMES))
        if game == "music":
            from taskfy.ui.threat.music_show import MusicShow as Show
        else:
            from taskfy.ui.threat.show import ThreatShow as Show
        self.show = Show(window.centralWidget(), window.agent_state.name, self._noise, best=self.best(game), start=start)
        self.show.closed.connect(lambda best: self._closed(game, best, asked))

    def best(self, game: str) -> int:
        try:
            return int(self.settings.get(GAMES[game][1], "0"))
        except (TypeError, ValueError):
            return 0

    def _closed(self, game: str, best: int, asked: bool) -> None:
        self.show = None
        self._before = time.monotonic()
        if best > self.best(game):
            self.settings.set(GAMES[game][1], str(best))
        if not asked and not self._dialog_open():
            self.window.toast(f"{self.window.agent_state.name} voltou ao normal.", "Não aparecer mais", self.turn_off)

    def turn_off(self) -> None:
        self.settings.set_bool(ON, False)
        self.due = False
        self.notice.tell("")
        self.window.refresh_all()

    def give_way(self) -> None:
        """A real notice is about to show. It must be read, so the game waits."""
        if self.show:
            self.show.pause("Aviso do Taskfy")

    def stop(self) -> None:
        if self.show:
            self.show.finish()
