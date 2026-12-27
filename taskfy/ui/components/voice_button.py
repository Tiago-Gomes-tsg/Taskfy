from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QPushButton

from taskfy.ui.components.widgets import confirm, last_line, toast
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.voice import Microphone, Speaker


class VoiceButton(QPushButton):
    """Press to talk, press again to send. While an answer is read aloud, it silences it."""

    heard = Signal(str)
    changed = Signal()  # The note or the level of the sound changed.

    failed = Signal()  # The speech was not understood.

    TEXTS = {"": "Falar", "listening": "Enviar fala", "thinking": "Entendendo…", "speaking": "Calar"}

    def __init__(self, service, parent=None):
        super().__init__("Falar", parent)
        self.service = service
        self.state = ""  # listening, thinking, installing or speaking
        self.level = 0
        self.microphone = Microphone(self)
        self.microphone.level.connect(self._set_level)
        self.microphone.ended.connect(self.finish)
        self.speaker = Speaker(service, self)
        self.speaker.changed.connect(self._speaking)
        self._asked = 0  # A cancelled recording does not answer later.
        self._timer = QTimer(self, interval=300)
        self._timer.timeout.connect(self._show)
        self.clicked.connect(lambda: self.press())
        self._show()

    @property
    def note(self) -> str:
        """What is happening, in one line."""
        return {
            "listening": "Ouvindo. Clique em Enviar fala quando terminar, ou Esc para cancelar.",
            "thinking": "Entendendo o que você disse…",
            "installing": "Baixando o reconhecimento de voz. Clique de novo em Falar para cancelar.",
        }.get(self.state, "")

    def _go(self, state: str) -> None:
        self.state, self.level = state, 0
        self._timer.start() if state == "installing" else self._timer.stop()
        self._show()
        self.changed.emit()

    def _show(self) -> None:
        text = f"Baixando {self.service.progress or 0}%" if self.state == "installing" else self.TEXTS[self.state]
        self.setText(text)
        self.setIcon(icon("stop" if self.state == "speaking" else "mic", "text"))
        self.setToolTip("Falar com o agente (Ctrl+Espaço)" if not self.state else text)
        self.setDisabled(self.state == "thinking")

    def _set_level(self, value: int) -> None:
        # It falls slowly, so the bar does not blink.
        self.level = max(value, self.level - 8)
        self.changed.emit()

    def press(self) -> None:
        if self.state == "installing":
            self.service.cancel_install()
        elif self.state == "speaking":
            self.speaker.hush()
        elif self.state == "listening":
            self.finish()
        elif not self.state:
            self.start() if self.service.ready() else self.offer()

    def offer(self) -> None:
        confirm(
            self,
            "Falar com o Taskfy?",
            f"É preciso baixar uma vez {self.service.megabytes} MB: o whisper.cpp, programa livre que entende português,"
            " do GitHub e do Hugging Face oficiais. Ele funciona sem internet, e a sua voz não sai deste computador."
            " Dá para remover em Conexões.",
            "Baixar",
            self.install,
        )

    def install(self) -> None:
        if self.state:
            return
        self._go("installing")

        def done(installed: bool) -> None:
            self._go("")
            if installed:
                toast(self, "Pronto. Clique em Falar, diga o que quer e clique de novo para enviar.")

        def fail(error: str) -> None:
            self._go("")
            toast(self, last_line(error, "O reconhecimento de voz não foi instalado."))

        run_in_background(self, self.service.install, done, fail)

    def start(self, before: bytes = b"") -> str:
        """Returns the reason when it cannot listen. `before` is the beginning of the speech, already recorded."""
        if problem := self.microphone.start(before) if before else self.microphone.start():
            toast(self, problem)
            return problem
        self._go("listening")
        return ""

    def finish(self) -> None:
        if self.state != "listening":
            return
        sound = self.microphone.stop()
        self._asked += 1
        asked = self._asked
        self._go("thinking")

        def done(text: str) -> None:
            if asked == self._asked:
                self._go("")
                self.heard.emit(text)

        def fail(error: str) -> None:
            if asked == self._asked:
                self._go("")
                self.failed.emit()
                toast(self, last_line(error, "Não entendi a fala."))

        run_in_background(self, lambda: self.service.understand(sound), done, fail)

    def cancel(self) -> None:
        """Forget what was being said, and be silent."""
        self.microphone.stop()
        self.speaker.hush()
        self._asked += 1
        if self.state in {"listening", "thinking"}:
            self._go("")

    def say(self, text: str) -> None:
        if self.state in {"", "speaking"} and self.service.answers():
            self.speaker.say(text)

    def _speaking(self, on: bool) -> None:
        if on and not self.state:
            self._go("speaking")
        elif not on and self.state == "speaking":
            self._go("")

    def hideEvent(self, event) -> None:  # noqa: N802
        # Nobody is left talking to a microphone they do not see. The answer may still be heard.
        if self.state == "listening":
            self.cancel()
        super().hideEvent(event)
