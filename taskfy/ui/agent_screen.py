"""The agent looks at the screen of this computer and uses the mouse and the keyboard, when the person allows it.

It never acts on the windows of Taskfy itself: there it could answer its own requests or change what it may do. A sign
stays over every window meanwhile, and moving the mouse is enough to take the computer back.
"""

from __future__ import annotations

import base64
import threading
import time
from functools import cached_property
from typing import TYPE_CHECKING

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QTimer
from PySide6.QtGui import QImage

from taskfy.core.errors import ValidationError
from taskfy.core.services.agent_service import SCREEN
from taskfy.integrations.agents.tools_screen import IMAGE, MOUSE
from taskfy.ui.door import number
from taskfy.ui.screen_remote import CONTROL, WatchSign

if TYPE_CHECKING:
    from taskfy.integrations.system.screen import Monitor

WIDEST = 1280  # A larger picture costs more tokens and Claude makes it smaller anyway.
QUALITY = 70
SIGN_MS = 15_000
MOVED = 6  # Pixels. Less than this is only the table shaking.
FRESH_SECONDS = 120  # An older picture no longer says where things are.
OFF = "O controle da tela está desligado. Só a pessoa liga, em Agente, Conexões, Controle do computador."


class ScreenHands:
    """Part of `AgentHands`. The methods with names in Portuguese are the names of the tools."""

    # These two bring numpy, which the start of the program does not wait for.

    @cached_property
    def _screen(self):
        from taskfy.integrations.system import screen

        return screen

    @cached_property
    def _hands(self):
        from taskfy.integrations.system import hands

        return hands

    def _start_screen(self) -> None:
        self._using = threading.Lock()  # Two conversations at once would click on each other's work.
        self._seen: tuple[Monitor, int, int, float] | None = None  # What it saw, the size of it and when.
        self._left_at: tuple[int, int] | None = None
        self.sign = WatchSign()
        self.sign.stop.setAccessibleName("Tirar da IA o controle deste computador")
        self.sign.stop.clicked.connect(self.take_back)
        self._sign_off = QTimer(self)
        self._sign_off.setSingleShot(True)
        self._sign_off.setInterval(SIGN_MS)
        self._sign_off.timeout.connect(self.sign.hide)

    def take_back(self) -> None:
        self._settings.set_bool(SCREEN, False)
        self.sign.hide()
        self.window.toast("Controle do computador desligado. Para ligar de novo, abra Agente, Conexões.")

    def _show_sign(self) -> dict:
        self._require_screen()  # It may have been turned off while this waited.
        self.sign.tell(self.window.agent_state.name, True)
        self._sign_off.start()
        return {}

    def _require_screen(self) -> None:
        if not self._settings.get_bool(SCREEN):
            raise ValidationError(OFF)

    def _require_devices(self, acting: bool) -> None:
        """Asking the agent must not give a device more than it has in Tela remota."""
        for live in self.window.pages["agent"].local_runner.open_conversations():
            level = self.window.screen_door.permitted(live.device) if live.busy and live.device else CONTROL
            if not level or (acting and level != CONTROL):
                raise ValidationError("O aparelho que pediu não tem permissão para usar a tela deste computador. Ela é dada em Tela remota.")

    def _prepare(self, acting: bool) -> None:
        self._require_screen()
        self._in_interface(lambda: self._require_devices(acting) or {})
        if self._screen.out_of_reach():
            raise ValidationError("O computador está bloqueado ou espera uma confirmação de administrador. Só a pessoa pode continuar.")
        self._in_interface(self._show_sign)

    def ver_tela(self, tela: int = 1) -> str:
        with self._using:
            self._prepare(False)
            monitors = self._screen.monitors()
            wanted = number(tela, "tela")
            if not 1 <= wanted <= len(monitors):
                raise ValidationError(f"Este computador tem {len(monitors)} tela(s).")
            monitor = monitors[wanted - 1]
            grabber = self._screen.open_grabber(monitor)
            try:
                pixels = grabber.grab()
                for _try in range(5):  # The first one may come before Windows has anything to give.
                    if pixels is not None:
                        break
                    time.sleep(0.05)
                    pixels = grabber.grab()
                if pixels is None:
                    raise ValidationError("A tela não pôde ser lida agora.")
                pixels = pixels.copy()
            finally:
                grabber.close()
            height, width = pixels.shape[:2]
            picture = QImage(pixels.data, width, height, width * 4, QImage.Format.Format_RGB32)
            if width > WIDEST:
                picture = picture.scaledToWidth(WIDEST, Qt.TransformationMode.SmoothTransformation)
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            picture.save(buffer, "JPEG", QUALITY)
            self._seen = monitor, picture.width(), picture.height(), time.monotonic()
            self._left_at = self._screen.cursor()
            others = f" Há {len(monitors)} telas." if len(monitors) > 1 else ""
            encoded = base64.b64encode(bytes(data)).decode()
            return f"{IMAGE}{encoded}\nTela {wanted}, imagem de {picture.width()} por {picture.height()}.{others}"

    def usar_mouse(self, acao: str, x: int, y: int, ate_x: int | None = None, ate_y: int | None = None, quantidade: int = 3) -> str:
        if acao not in MOUSE:
            raise ValidationError(f"Use {', '.join(MOUSE)}.")
        with self._using:
            monitor, place = self._ready(x, y)
            at = {"x": place[0], "y": place[1]}
            if acao == "mover":
                steps = [[{"do": "move", **at}]]
            elif acao == "rolar":
                turns = max(-20, min(20, number(quantidade, "quantidade")))
                steps = [[{"do": "move", **at}, {"do": "wheel", "y": turns}]]
            elif acao == "arrastar":
                if ate_x is None or ate_y is None:
                    raise ValidationError("Para arrastar, diga também ate_x e ate_y.")
                _monitor, end = self._ready(ate_x, ate_y)
                steps = [[{"do": "down", **at}]]
                for part in (0.25, 0.5, 0.75, 1):  # Programs only notice a drag that passes through the middle.
                    steps.append([{"do": "move"} | {k: at[k] + (end[i] - at[k]) * part for i, k in enumerate("xy")}])
                steps.append([{"do": "up", "x": end[0], "y": end[1]}])
            else:
                click = {"do": "click", "button": "right" if acao == "botao_direito" else "left", **at}
                steps = [[click, click] if acao == "clicar_duas_vezes" else [click]]
            self._do(steps, monitor)
        return "Feito. Use ver_tela para conferir."

    def usar_teclado(self, texto: str = "", teclas: str = "") -> str:
        if bool(texto) == bool(teclas):
            raise ValidationError("Diga um texto ou as teclas, um de cada vez.")
        if len(texto) > self._hands.MOST_TEXT:
            raise ValidationError(f"Digite até {self._hands.MOST_TEXT} letras por vez.")
        with self._using:
            monitor, _place = self._ready()
            if self._screen.front_owner() in self._screen.own_processes():
                raise ValidationError("A janela da frente é a do próprio Taskfy, e nela só a pessoa mexe. Abra outra antes.")
            self._do([[{"do": "text", "text": texto}] if texto else [_keys(teclas)]], monitor)
        return "Feito. Use ver_tela para conferir."

    def _ready(self, x: object = None, y: object = None) -> tuple[Monitor, tuple[float, float]]:
        """Where a point of the last picture is, once it is sure that acting there is all right."""
        self._prepare(True)
        if not self._seen or time.monotonic() - self._seen[3] > FRESH_SECONDS:
            raise ValidationError("Use ver_tela antes, para saber como a tela está agora.")
        now = self._screen.cursor()
        if now and self._left_at and max(abs(now[0] - self._left_at[0]), abs(now[1] - self._left_at[1])) > MOVED:
            self._seen = None
            raise ValidationError("A pessoa mexeu no mouse, então ela está usando o computador. Pare e pergunte se pode continuar.")
        if self._screen.front_is_administrator():
            raise ValidationError("A janela da frente é de administrador, e o Windows não deixa o Taskfy mexer nela.")
        monitor, width, height, _when = self._seen
        if x is None:
            return monitor, (0.0, 0.0)
        column, line = number(x, "x"), number(y, "y")
        if not (0 <= column < width and 0 <= line < height):
            raise ValidationError(f"O ponto precisa estar dentro da imagem, de {width} por {height}.")
        # The middle of the point, which in a smaller picture stands for several of the screen.
        place = (column + 0.5) / width, (line + 0.5) / height
        spot = monitor.x + int(place[0] * monitor.width), monitor.y + int(place[1] * monitor.height)
        if self._screen.owner_at(*spot) in self._screen.own_processes():
            raise ValidationError("Neste ponto está a janela do próprio Taskfy, e nela só a pessoa mexe. Para mudar algo no Taskfy, use as ferramentas dele.")
        return monitor, place

    def _do(self, steps: list[list[dict]], monitor: Monitor) -> None:
        hands = self._hands.Hands()
        try:
            for index, events in enumerate(steps):
                if index:
                    time.sleep(0.04)
                if not hands.act(events, monitor):
                    raise ValidationError("O Windows não aceitou esta ação.")
        finally:
            if hands.held or hands.keys:
                hands.let_go()
            time.sleep(0.15)  # The mouse arrives, and the window begins to answer.
            self._left_at = self._screen.cursor()


def _keys(text: str) -> dict:
    names = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "shift": "shift", "win": "win", "windows": "win"}
    others = {
        "esc": "Escape", "espaco": "Space", "espaço": "Space", "del": "Delete", "apagar": "Backspace",
        "cima": "Up", "baixo": "Down", "esquerda": "Left", "direita": "Right",
    }  # fmt: skip
    known = {key.lower(): key for key in (
        "Enter", "Escape", "Backspace", "Tab", "Space", "Delete", "Insert", "Home", "End", "PageUp", "PageDown",
        "Left", "Up", "Right", "Down", "PrintScreen", "Menu", *(f"F{n}" for n in range(1, 13)),
    )}  # fmt: skip
    parts = [part.strip() for part in text.split("+")]
    if len(parts) > 5 or not all(parts):
        raise ValidationError("Escreva as teclas assim: Ctrl+S")
    *held, last = parts
    if any(part.lower() not in names for part in held):
        raise ValidationError("Só Ctrl, Alt, Shift e Win podem ficar apertadas com outra tecla.")
    if last.lower() in names and not held:
        key = {"ctrl": "Control", "alt": "Alt", "shift": "Shift", "win": "Win"}[names[last.lower()]]
    else:
        key = others.get(last.lower()) or known.get(last.lower()) or last
    wanted = [names[part.lower()] for part in held]
    return {"do": "key", "key": key, "with": wanted}
