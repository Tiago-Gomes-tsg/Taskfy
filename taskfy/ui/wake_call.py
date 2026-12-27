"""Calling her by voice from outside the window: "Irmã Olho" opens a small sign, she hears the question and answers.

The sound of the microphone goes to a detector on this computer and is thrown away. Nothing is recorded or sent
before the call, and the program only hears while the person left this on.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from taskfy.core.speakable import speakable
from taskfy.integrations.speech.pause import Pause
from taskfy.integrations.speech.whisper import RATE
from taskfy.ui.agent_state import ERROR, IDLE, LISTENING, SPEAKING, THINKING, WAITING
from taskfy.ui.components.agent_eye import AgentEye
from taskfy.ui.components.widgets import button
from taskfy.ui.themes import theme
from taskfy.ui.voice import OpenMicrophone

logger = logging.getLogger(__name__)

BEFORE = 2 * RATE * 2  # Bytes kept from before the detector noticed: the question may come in the same breath.
STAY_MS = 9000  # How long the answer stays after she is silent.
SHOWN = 320  # Letters of the answer in the sign. The whole one is in the conversation.


class CallSign(QFrame):
    """Over every window, without taking the keyboard from what the person is doing."""

    def __init__(self, state):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("Panel")
        self.setWindowTitle("Taskfy")
        self.eye = AgentEye(state, line=5, caption=False)
        self.eye.setFixedSize(132, 76)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setFixedWidth(330)
        self.open = button("Abrir a conversa", lambda: None, "right")
        self.leave = button("Fechar", lambda: None, "close")
        buttons = QHBoxLayout()
        buttons.addWidget(self.open)
        buttons.addWidget(self.leave)
        buttons.addStretch(1)
        side = QVBoxLayout()
        side.addWidget(self.text)
        side.addLayout(buttons)
        line = QHBoxLayout(self)
        line.setContentsMargins(14, 12, 14, 12)
        line.setSpacing(12)
        line.addWidget(self.eye, 0, Qt.AlignmentFlag.AlignTop)
        line.addLayout(side)

    def tell(self, text: str) -> None:
        if not self.isVisible():
            self.setStyleSheet(theme.sheet())
        self.text.setText(text)
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 24)
        self.show()


class WakeCall(QObject):
    """Owns the microphone that waits for the call."""

    changed = Signal()
    _called = Signal(int)
    _broke = Signal(int, str)

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.window = window
        self.service = window.services.voice_service
        self.settings = window.services.settings_service
        self.problem = ""
        self.sign: CallSign | None = None
        self.microphone = OpenMicrophone(self)
        self.microphone.sound.connect(self._sound)
        self.microphone.lost.connect(lambda: self._again.start())
        self._again = QTimer(self, singleShot=True, interval=5000)
        self._again.timeout.connect(self.look)
        self._turn = 0  # Each opening of the microphone. A late call of an older one is ignored.
        self._sounds: queue.Queue[bytes | None] | None = None
        self._recent: deque[bytes] = deque()
        self._pause: Pause | None = None
        self._page = None
        self._hide = QTimer(self, singleShot=True, interval=STAY_MS)
        self._hide.timeout.connect(self._end)
        self._called.connect(self._answer_call)
        self._broke.connect(self._failed)
        window.agent_state.changed.connect(self._state_changed)
        self.look()

    # Waiting for the call

    def on(self) -> bool:
        return self.settings.get_bool(self.service.WAKE)

    def choose(self, on: bool) -> None:
        self.settings.set_bool(self.service.WAKE, on)
        self.problem = ""
        if not on:
            self._end()
        self.look()

    def listening(self) -> bool:
        return self._sounds is not None

    def look(self) -> None:
        """Listen when it should, and never to her own voice or to a question already being recorded."""
        wanted = self.on() and self.window.agent_state.state not in (LISTENING, SPEAKING)
        if wanted == self.listening():
            return
        if not wanted:
            self._stop()
            return
        if self.problem and not self._again.isActive():
            self.problem = ""
        if problem := self.microphone.start():
            self._tell_problem(problem)
            self._again.start()  # A microphone may be plugged in later.
            return
        self.problem = ""
        self._turn += 1
        self._sounds = queue.Queue(maxsize=100)
        threading.Thread(target=self._wait, args=(self._turn, self._sounds), daemon=True, name="chamada").start()
        self.changed.emit()

    def _tell_problem(self, problem: str) -> None:
        if problem != self.problem:
            self.problem = problem
            self.changed.emit()

    def _stop(self) -> None:
        self.microphone.stop()
        sounds, self._sounds = self._sounds, None
        self._recent.clear()
        if sounds:
            while True:  # The thread may be behind, and the end has to fit.
                try:
                    sounds.put_nowait(None)
                    break
                except queue.Full:
                    sounds.get_nowait()
            self.changed.emit()

    def _sound(self, data: bytes) -> None:
        if not self._sounds:
            return
        self._recent.append(data)
        while sum(map(len, self._recent)) - len(self._recent[0]) >= BEFORE:
            self._recent.popleft()
        try:
            self._sounds.put_nowait(data)
        except queue.Full:
            logger.info("O detector da chamada ficou para trás.")

    def _wait(self, turn: int, sounds: queue.Queue) -> None:
        """In its own thread, so the window never waits for the detector."""
        try:
            ear = self.service.ear()
        except Exception as exc:
            logger.warning("O detector da chamada não abriu.", exc_info=True)
            self._broke.emit(turn, str(exc))
            return
        try:
            while (data := sounds.get()) is not None:
                if ear.feed(data):
                    self._called.emit(turn)
        except Exception as exc:
            logger.warning("O detector da chamada parou.", exc_info=True)
            self._broke.emit(turn, str(exc))
        finally:
            ear.close()

    def _failed(self, turn: int, error: str) -> None:
        if turn == self._turn:
            self._stop()
            self._tell_problem(error or "O detector parou.")

    # The question

    def _answer_call(self, turn: int) -> None:
        if turn != self._turn or not self.listening() or self._pause:
            return
        before = b"".join(self._recent)
        self._stop()
        page = self._ready_page()
        if not page.engine:
            self._show("Conecte uma IA no Taskfy para falar comigo.")
            self._hide.start()
            self.look()
            return
        self._pause = Pause()
        if problem := page.called(before):
            self._pause = None
            self._show(problem)
            self._hide.start()
            self.look()
            return
        self._hide.stop()
        self._show("Pode falar.")

    def _ready_page(self):
        """The page of the agent, without taking the person away from the one on screen."""
        page = self.window.pages["agent"]
        if page is not self._page:
            self._page = page
            page.voice.microphone.level.connect(self._level)
            page.voice.failed.connect(self._unclear)
            page.call_empty.connect(self._end)
        if self.window.stack.currentWidget() is not page:
            page.refresh()
        return page

    def _level(self, value: int) -> None:
        if not self._pause:
            return
        ended = self._pause.feed(value, time.monotonic())
        if ended:
            self._pause = None
            if ended == "end":
                self._page.voice.finish()
            else:
                self._page.voice.cancel()
                self._end()

    def _unclear(self) -> None:
        if self.sign and self.sign.isVisible():
            self._show("Não entendi. Me chame de novo.")
            self._hide.start()

    # The sign

    def _show(self, text: str) -> None:
        if not self.sign:
            self.sign = CallSign(self.window.agent_state)
            self.sign.open.clicked.connect(self._open)
            self.sign.leave.clicked.connect(self._close)
        self.sign.tell(text)

    def _state_changed(self) -> None:
        state = self.window.agent_state.state
        if self.sign and self.sign.isVisible() and self._page:
            if state == LISTENING:
                self._hide.stop()
            elif state == THINKING:
                self._pause = None
                self._hide.stop()
                self.sign.tell("Pensando…")
            elif state == WAITING:
                self.sign.tell("Preciso da sua confirmação. Abra a conversa para ver.")
            elif state == ERROR:
                self._hide.start()
            elif state in (SPEAKING, IDLE):
                if answer := self._page.last_answer():
                    text = speakable(answer)
                    self.sign.tell(text if len(text) <= SHOWN else f"{text[:SHOWN].rsplit(' ', 1)[0]}…")
                self._hide.start() if state == IDLE else self._hide.stop()
        # After the others were told, because the microphone of the question may still be closing.
        QTimer.singleShot(0, self, self.look)

    def _open(self) -> None:
        self._end()
        self.window.open_from_tray()
        self.window.show_page("agent")

    def _close(self) -> None:
        if self._page:
            self._page.voice.cancel()
        self._end()

    def _end(self) -> None:
        self._pause = None
        self._hide.stop()
        if self.sign:
            self.sign.hide()

    def close(self) -> None:
        self._again.stop()
        self._stop()
        self._end()
        if self.sign:
            self.sign.deleteLater()
            self.sign = None
