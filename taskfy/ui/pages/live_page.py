from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QWidget

from taskfy.integrations.discord import REDIRECT
from taskfy.integrations.obs import PORT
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
from taskfy.ui.recording_sign import clock
from taskfy.ui.utils.worker import run_in_background

DISCORD_SITE = "https://discord.com/developers/applications"
POLL_MS = 3000
DISCORD_STEPS = (
    ("1. Entre no site do Discord para desenvolvedores", "Use a mesma conta do programa. É grátis."),
    ("2. Escolha New Application", "Dê o nome Taskfy e aceite os termos, que são entre você e o Discord."),
    ("3. Em OAuth2, ligue Public Client e cole o endereço abaixo em Redirects", f"{REDIRECT}  Depois, salve."),
    ("4. Em General Information, copie o Application ID", "O Client Secret não é necessário. Não mostre a ninguém."),
    ("5. Com o Discord aberto, escolha Conectar", "O pedido aparece dentro do Discord, e quem aceita é você."),
)
OBS_STEPS = (
    ("1. Abra o OBS Studio, versão 28 ou mais nova", "É grátis, em obsproject.com."),
    ("2. Em Ferramentas, abra Configurações do servidor WebSocket", "Marque Ativar servidor WebSocket."),
    ("3. Escolha Mostrar informações de conexão e copie a senha", "O servidor só é usado dentro deste computador."),
)


def add_steps(layout, steps) -> None:
    for title, detail in steps:
        layout.addSpacing(4)
        layout.addWidget(label(title, "TaskTitle"))
        layout.addWidget(label(detail))
    layout.addSpacing(8)


class LivePage(QWidget):
    """The microphone of Discord, and the scenes and the recording of OBS."""

    def __init__(self, services, watch, parent=None):
        super().__init__(parent)
        self.obs, self.discord, self.watch = services.obs_service, services.discord_service, watch
        self.state: dict | None = None
        self._asking = False
        root = page_layout(self, "Discord e OBS")
        root.addWidget(label("Também funcionam pelo celular, em Mais, e como passos das rotinas."))
        self.area, self.list = scroll_column()
        root.addWidget(self.area, 1)
        self.time = label("", "TaskTitle", wrap=False)
        self.controls: dict[str, QWidget] = {}
        self.poll = QTimer(self)
        self.poll.setInterval(POLL_MS)
        self.poll.timeout.connect(lambda: self.isVisible() and self.read())
        self.poll.start()
        watch.changed.connect(lambda: self.isVisible() and self.read())

    def refresh(self) -> None:
        self._draw()
        self.read()

    def read(self) -> None:
        if self._asking:
            return
        self._asking = True

        def done(state: object) -> None:
            self._asking = False
            self.show_state(state)

        def failed(_error: str) -> None:
            self._asking = False

        run_in_background(self, self._ask, done, failed)

    def _ask(self) -> dict:
        return {"obs": self.obs.state(), "discord": self.discord.state()}

    def show_state(self, state: dict) -> None:
        def still(one: dict | None) -> object:
            return one and (one["discord"], {key: value for key, value in one["obs"].items() if key != "seconds"})

        same = still(state) == still(self.state)
        self.state = state
        if same:
            self._tell_time()
        else:
            self._draw()

    def _tell_time(self) -> None:
        obs = self.state["obs"]
        if obs["recording"]:
            self.time.setText(f"{'Pausado' if obs['paused'] else 'Gravando'}, {clock(obs['seconds'])}")

    @refills(lambda self: self.list)
    def _draw(self) -> None:
        clear_layout(self.list)
        self.controls = {}
        if not self.state:
            self.list.addWidget(label("Falando com os programas..."))
        else:
            self.list.addWidget(self._discord_card(self.state["discord"]))
            self.list.addWidget(self._obs_card(self.state["obs"]))
        self.list.addStretch(1)

    # Discord

    def _discord_card(self, state: dict) -> QWidget:
        if not state["configured"]:
            frame, layout = card("Conectar o Discord")
            layout.addWidget(
                label(
                    "O Discord só deixa mudar o microfone por um app cadastrado. O app fica na sua conta, e o cadastro é"
                    " feito uma vez. Quem decide se ele pode controlar a voz é o Discord."
                )
            )
            if state["problem"]:
                layout.addWidget(label(state["problem"], "InlineNotice"))
            add_steps(layout, DISCORD_STEPS)
            layout.addLayout(
                row(
                    button("Abrir o site", lambda: QDesktopServices.openUrl(QUrl(DISCORD_SITE)), "right"),
                    button("Copiar endereço", self._copy, "copy"),
                    self._keep("discord_connect", button("Conectar", self.ask_discord, "check", primary=True)),
                    1,
                )
            )
            return frame
        frame, layout = card("Discord")
        if not state["open"]:
            layout.addWidget(label(state["problem"]))
        else:
            muted = state["muted"]
            text = "Você está sem áudio e sem microfone." if state["deaf"] else f"Microfone {'desligado' if muted else 'ligado'}."
            layout.addWidget(label(text, "TaskTitle"))
            mic = button(
                "Ligar microfone" if muted else "Desligar microfone",
                lambda: self._do(lambda: self.discord.mute(not muted)),
                "mic",
                primary=True,
            )
            layout.addLayout(row(self._keep("mic", mic), 1))
            layout.addWidget(label("Quando o Taskfy fecha, o Discord volta o microfone para como estava antes."))
        layout.addLayout(row(1, button("Desconectar o Discord", self.leave_discord)))
        return frame

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(REDIRECT)
        toast(self, "Endereço copiado.")

    def ask_discord(self) -> None:
        open_form(
            self,
            "Conectar ao Discord",
            [Field("client_id", "Application ID", self.discord.client_id(), limit=30, hint="Só números")],
            lambda values: self._connect(
                "Aceite o acesso na janela do Discord...", lambda: self.discord.connect(values["client_id"]), "Discord conectado."
            ),
            "Conectar",
        )

    def leave_discord(self) -> None:
        confirm(
            self,
            "Desconectar o Discord?",
            "O Taskfy apaga o acesso guardado neste computador. O app continua na sua conta do Discord, até você apagar.",
            "Desconectar",
            lambda: self._do(self.discord.disconnect),
        )

    # OBS

    def _obs_card(self, state: dict) -> QWidget:
        if not state["configured"]:
            frame, layout = card("Conectar o OBS")
            layout.addWidget(label("Troque de cena, silencie o microfone e grave sem sair do Taskfy."))
            add_steps(layout, OBS_STEPS)
            connect = button("Conectar", self.ask_obs, "check", primary=True)
            layout.addLayout(row(self._keep("obs_connect", connect), 1))
            return frame
        frame, layout = card("OBS")
        leave = row(1, button("Desconectar o OBS", self.leave_obs))
        if not state["open"]:
            layout.addWidget(label(state["problem"]))
            layout.addLayout(leave)
            return frame
        on = state["recording"]
        self.time = label("Sem gravar", "TaskTitle", wrap=False)
        record = button(
            "Parar gravação" if on else "Gravar",
            lambda: self._do(lambda: self.obs.record(not on)),
            "stop" if on else "record",
            primary=not on,
            danger=on,
        )
        layout.addLayout(row(self.time, 1, self._keep("record", record)))
        self._tell_time()
        layout.addWidget(label("Enquanto o OBS grava, um aviso vermelho fica no alto da tela. Ele não aparece no vídeo."))
        layout.addWidget(label("Cenas", "TaskTitle"))
        for start in range(0, len(state["scenes"]), 3):
            choices = []
            for name in state["scenes"][start : start + 3]:
                choice = button(name, lambda n=name: self._do(lambda: self.obs.use_scene(n)))
                choice.setCheckable(True)
                choice.setChecked(name == state["scene"])
                choices.append(self._keep(f"scene:{name}", choice))
            layout.addLayout(row(*choices, 1))
        for item in state["mics"]:
            text = f"{item['name']}: {'desligado' if item['muted'] else 'ligado'} no OBS"
            change = button(
                "Ligar" if item["muted"] else "Desligar",
                lambda i=item: self._do(lambda: self.obs.mute(i["name"], not i["muted"])),
                "mic",
            )
            layout.addLayout(row(label(text), 1, self._keep(f"obs_mic:{item['name']}", change)))
        layout.addLayout(leave)
        return frame

    def ask_obs(self) -> None:
        open_form(
            self,
            "Conectar ao OBS",
            [Field("password", "Senha", "", "secret", hint="A do servidor WebSocket"), Field("port", "Porta", str(PORT), limit=5)],
            lambda values: self._connect(
                "Falando com o OBS...", lambda: self.obs.connect(values["port"], values["password"]), "OBS conectado."
            ),
            "Conectar",
        )

    def leave_obs(self) -> None:
        confirm(
            self,
            "Desconectar o OBS?",
            "O Taskfy apaga a senha guardada e deixa de avisar quando o OBS grava. Uma gravação em andamento continua.",
            "Desconectar",
            lambda: self._do(self.obs.disconnect),
        )

    # Shared

    def _keep(self, key: str, widget: QWidget) -> QWidget:
        self.controls[key] = widget
        return widget

    def _connect(self, message: str, work, done: str) -> None:
        def connected(_result: object) -> None:
            toast(self, done)
            self.read()

        run_busy(self, message, work, connected, "A conexão não foi concluída.")

    def _do(self, work) -> None:
        for control in self.controls.values():
            control.setEnabled(False)

        def ended(error: str = "") -> None:
            if error:
                toast(self, last_line(error, "Não funcionou."))
            self._draw()
            self.read()
            self.watch.look()

        run_in_background(self, work, lambda _done: ended(), ended)
