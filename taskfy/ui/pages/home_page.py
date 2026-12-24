from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit, QWidget

from taskfy.core.services.home_service import KINDS
from taskfy.core.text import fold
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    button,
    card,
    clear_layout,
    confirm,
    label,
    last_line,
    page_layout,
    refills,
    row,
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.pages.live_page import add_steps
from taskfy.ui.utils.worker import run_in_background

POLL_MS = 5000
STEPS = (
    (
        "1. Tenha o Home Assistant ligado em casa",
        "Ele é grátis e junta aparelhos de várias marcas. Roda em um computador ou aparelho que fica sempre ligado."
        " O começo está em home-assistant.io.",
    ),
    ("2. Adicione nele as suas luzes, tomadas e a TV", "O Taskfy mostra o que já funciona lá."),
    (
        "3. No Home Assistant, clique no seu nome e abra Segurança",
        "Em Tokens de acesso de longa duração, crie um com o nome Taskfy e copie. Ele só aparece uma vez.",
    ),
    ("4. Volte para cá e escolha Conectar", "O endereço costuma ser http://homeassistant.local:8123."),
)


class HomePage(QWidget):
    """Lights, plugs, TV and scenes of the house, by Home Assistant."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.home_service
        self.state: dict | None = None
        self._asking = False
        self.leave_button = button("Desconectar", self.leave)
        self.leave_button.hide()
        root = page_layout(self, "Casa", self.leave_button)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar aparelho")
        self.search.setAccessibleName("Procurar aparelho")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self._draw())
        self.search.hide()
        root.addWidget(self.search)
        self.area, self.list = scroll_column()
        root.addWidget(self.area, 1)
        self.controls: dict[str, QWidget] = {}
        self.poll = QTimer(self)
        self.poll.setInterval(POLL_MS)
        self.poll.timeout.connect(lambda: self.isVisible() and self.service.configured() and self.read())
        self.poll.start()

    def refresh(self) -> None:
        self._draw()
        self.read()

    def read(self) -> None:
        if self._asking:
            return
        self._asking = True

        def done(state: object) -> None:
            self._asking = False
            if state != self.state:
                self.state = state
                self._draw()

        def failed(_error: str) -> None:
            self._asking = False

        run_in_background(self, self.service.state, done, failed)

    @refills(lambda self: self.list)
    def _draw(self) -> None:
        clear_layout(self.list)
        self.controls = {}
        state = self.state
        self.leave_button.setVisible(bool(state and state["configured"]))
        self.search.setVisible(bool(state and len(state["devices"]) > 8))
        if not state:
            self.list.addWidget(label("Falando com a casa..."))
        elif not state["configured"]:
            self.list.addWidget(self._steps())
        elif state["problem"]:
            self.list.addWidget(card("A casa não respondeu", label(state["problem"]), row(button("Tentar de novo", self.read), 1))[0])
        elif not state["devices"]:
            text = "O Home Assistant respondeu, mas ainda não tem luzes, tomadas, TV, ventiladores nem cenas."
            self.list.addWidget(card("Nenhum aparelho", label(text))[0])
        else:
            self._draw_devices(state["devices"])
        self.list.addStretch(1)

    def _draw_devices(self, devices: list[dict]) -> None:
        wanted = fold(self.search.text().strip())
        for kind, title in KINDS.items():
            lines = [self._line(item) for item in devices if item["kind"] == kind and wanted in fold(item["name"])]
            if lines:
                self.list.addWidget(card(title, *lines)[0])

    def _line(self, item: dict):
        scene, on = item["kind"] == "scene", item["on"]
        text = "" if scene else "Sem resposta" if not item["available"] else "Ligado" if on else "Desligado"
        change = button("Usar" if scene else "Desligar" if on else "Ligar", lambda: self._turn(item), "play" if scene else "")
        change.setAccessibleName(f"{change.text()} {item['name']}")
        change.setEnabled(item["available"])
        self.controls[item["id"]] = change
        line = row(label(item["name"], "TaskTitle"), label(text, wrap=False), change)
        line.setStretch(0, 1)
        return line

    def _turn(self, item: dict) -> None:
        self.controls[item["id"]].setEnabled(False)

        def ended(error: str = "") -> None:
            if error:
                toast(self, last_line(error, "Não funcionou."))
            elif item["kind"] == "scene":
                toast(self, f"Cena {item['name']} em uso.")
            self._draw()
            self.read()

        run_in_background(self, lambda: self.service.turn_one(item["id"], not item["on"]), lambda _done: ended(), ended)

    # Connecting

    def _steps(self) -> QWidget:
        frame, layout = card("Conectar a sua casa")
        layout.addWidget(
            label("Se você tem luzes, tomadas ou TV inteligentes, elas aparecem aqui, no celular e nas rotinas, pelo Home Assistant.")
        )
        add_steps(layout, STEPS)
        self.controls["connect"] = connect = button("Conectar", self.ask_connect, "check", primary=True)
        layout.addLayout(row(connect, 1))
        layout.addWidget(label("Fechaduras, alarmes, portões e aquecedores ficam de fora, por segurança."))
        return frame

    def ask_connect(self) -> None:
        def connect(values: dict) -> None:
            def done(_result: object) -> None:
                toast(self, "Casa conectada.")
                self.read()

            work = lambda: self.service.connect(values["address"], values["token"])  # noqa: E731
            run_busy(self, "Falando com o Home Assistant...", work, done, "A conexão não foi concluída.")

        open_form(
            self,
            "Conectar ao Home Assistant",
            [
                Field("address", "Endereço", self.service.address() or "http://homeassistant.local:8123"),
                Field("token", "Token", "", "secret", limit=1000, hint="O de longa duração"),
            ],
            connect,
            "Conectar",
        )

    def leave(self) -> None:
        def run() -> None:
            self.service.disconnect()
            self.read()

        confirm(
            self,
            "Desconectar a casa?",
            "O Taskfy apaga o endereço e o token deste computador. Para cancelar o token, apague-o no Home Assistant.",
            "Desconectar",
            run,
        )
