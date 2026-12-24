from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.time_utils import format_moment, utc_now_iso
from taskfy.core.tools import health
from taskfy.integrations.system.probe import PROGRAMS_SHOWN, Monitor
from taskfy.link.store import Peer
from taskfy.ui.components.device_tests import (
    CameraTest,
    KeyboardTest,
    MicrophoneTest,
    ScreenTest,
    SoundTest,
)
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    label,
    last_line,
    open_modal,
    page_layout,
    refills,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.utils.worker import run_in_background

STATES = {"bad": "Problema", "warn": "Atenção", "ok": "Certo", "unknown": "Sem dados"}
# Where Windows lets the person act on each check.
WINDOWS_PAGES = {
    "storage": "ms-settings:storagesense",
    "battery": "ms-settings:batterysaver",
    "antivirus": "windowsdefender://threat",
    "firewall": "windowsdefender://network",
    "updates": "ms-settings:windowsupdate",
}
AUTOMATIC_TESTS = (
    ("cpu", "Processador", "Velocidade de cálculo com um núcleo e com todos. Leva 4 segundos."),
    ("memory", "Memória", "Grava e confere padrões em parte da memória livre."),
    ("disk", "Disco", "Grava e lê um arquivo de 256 MB, que é apagado no fim."),
    ("network", "Internet", "Mede a velocidade com o serviço público da Cloudflare. Pode gastar centenas de MB."),
)
MANUAL_TESTS = (
    ("Tela", "Cores cheias para achar pontos mortos e manchas.", "image", None),
    ("Teclado", "Mostra quais teclas respondem.", "table", KeyboardTest),
    ("Som", "Toca de um lado e do outro.", "music", SoundTest),
    ("Microfone", "Mostra o volume que ele capta.", "notification", MicrophoneTest),
    ("Câmera", "Mostra a imagem ao vivo.", "profile", CameraTest),
)


class ToolsPage(QWidget):
    """Health of this computer and of the other devices, and tests of this computer."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.tools_service
        self.facts: dict = {}
        self.analyzing = False
        self.running = ""
        self._reading = False
        self._monitor: Monitor | None = None
        self.mode_buttons = tab_bar((("health", "Saúde", "heart"), ("tests", "Testes", "check")), self.set_mode)
        self.device: Peer | None = None
        self.device_choice = QComboBox()
        self.device_choice.setAccessibleName("Aparelho analisado")
        self.device_choice.setMinimumWidth(180)
        self.device_choice.activated.connect(self._choose_device)
        root = page_layout(self, "Ferramentas", self.device_choice, *self.mode_buttons.values())
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_health())
        self.stack.addWidget(self._build_tests())
        root.addWidget(self.stack, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self._read_monitor)
        QApplication.instance().aboutToQuit.connect(self.service.stop.set)
        self.set_mode("health")

    def set_mode(self, key: str) -> None:
        check_tab(self.mode_buttons, key)
        self.stack.setCurrentIndex(list(self.mode_buttons).index(key))
        self.device_choice.setVisible(key == "health" and self.device_choice.count() > 1)

    def _show_devices(self) -> None:
        chosen = self.device.device_id if self.device else ""
        devices = self.service.devices()
        self.device_choice.clear()
        self.device_choice.addItem("Este computador", None)
        for device in devices:
            self.device_choice.addItem(device.name, device)
        position = next((n for n, item in enumerate(devices, start=1) if item.device_id == chosen), 0)
        self.device_choice.setCurrentIndex(position)
        self.device_choice.setVisible(bool(devices) and self.stack.currentIndex() == 0)
        if chosen and not position:
            self._choose_device(0)

    def _choose_device(self, position: int) -> None:
        self.device = self.device_choice.itemData(position)
        self.facts = {}
        clear_layout(self.checks)
        self.about.setText("...")
        self.analyzed_at.setText("")
        self.about_title.setText(self.device.name if self.device else "Este computador")
        # The numbers of the moment only exist for this computer.
        self.now.setVisible(self.device is None)
        self.analyze()

    def refresh(self) -> None:
        self._show_devices()
        self._show_results()
        if not self.facts and not self.analyzing:
            self.analyze()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.timer.start()
        self._read_monitor()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.timer.stop()

    # Health

    def _build_health(self) -> QWidget:
        page = QWidget()
        body = QHBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.summary = label("Analisando o computador...", "SectionTitle")
        self.analyzed_at = label("", wrap=False)
        self.analyze_button = button("Analisar de novo", self.analyze, "restore")
        header = row(self.summary, self.analyzed_at, self.analyze_button, spacing=12)
        header.setStretch(0, 1)
        left.addLayout(header)
        scroll, self.checks = scroll_column()
        left.addWidget(scroll, 1)
        body.addLayout(left, 1)

        self.usage: dict[str, tuple[QLabel, QProgressBar]] = {}
        self.now, layout = card("Agora")
        for key, text in (("cpu", "Processador"), ("memory", "Memória")):
            value, bar = label("...", "", wrap=False), QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setAccessibleName(f"Uso de {text.lower()}")
            layout.addLayout(row(label(text, wrap=False), 1, value))
            layout.addWidget(bar)
            self.usage[key] = (value, bar)
        layout.addSpacing(6)
        layout.addWidget(label("Programas que mais usam memória", "GroupTitle"))
        self.programs = [(ElidedLabel(), label(wrap=False)) for _line in range(PROGRAMS_SHOWN)]
        lines = QVBoxLayout()
        lines.setSpacing(5)
        for name, size in self.programs:
            line = row(name, size)
            line.setStretch(0, 1)
            lines.addLayout(line)
        layout.addLayout(lines)
        about, about_layout = card()
        self.about_title = label("Este computador", "SectionTitle")
        about_layout.addWidget(self.about_title)
        self.about = label("...", "")
        about_layout.addWidget(self.about)
        side = QWidget()
        side.setFixedWidth(300)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(self.now)
        column.addWidget(about)
        column.addStretch(1)
        body.addWidget(side)
        return page

    def analyze(self) -> None:
        self.analyzing = True
        self.analyze_button.setEnabled(False)
        device = self.device
        self.summary.setText(f"Analisando {device.name}..." if device else "Analisando o computador...")

        def work() -> tuple[dict, str]:
            return self.service.device_facts(device) if device else (self.service.facts(), utc_now_iso())

        def done(found: object) -> None:
            if self.device is not device:
                return
            self.analyzing = False
            self.facts, moment = found
            self.analyze_button.setEnabled(True)
            self.analyzed_at.setText(format_moment(moment))
            self._show_health()

        def failed(error: str) -> None:
            if self.device is not device:
                return
            self.analyzing = False
            self.analyze_button.setEnabled(True)
            self.summary.setText("A análise não terminou")
            toast(self, last_line(error, "Tente de novo."))

        run_in_background(self, work, done, failed)

    @refills(lambda self: self.checks)
    def _show_health(self) -> None:
        checks = health.evaluate(self.facts)
        self.summary.setText(health.summary(checks))
        clear_layout(self.checks)
        for check in checks:
            self.checks.addWidget(self._check_row(check))
        self.checks.addStretch(1)
        memory = self.facts.get("memory")
        lines = [
            self.facts.get("name", ""),
            self.facts.get("system", ""),
            self.facts.get("processor", ""),
            *self.facts.get("graphics", []),
            f"{memory['total'] / health.GIB:.0f} GB de memória" if memory else "",
        ]
        self.about.setText("\n".join(line for line in lines if line))

    def _check_row(self, check: health.Check) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        badge = label(STATES[check.state], "Badge", wrap=False)
        badge.setProperty("state", check.state)
        badge.setFixedWidth(82)
        badge.setAlignment(badge.alignment() | badge.alignment().AlignHCenter)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(ElidedLabel(f"{check.title}: {check.value}", "TaskTitle"))
        if check.advice:
            texts.addWidget(label(check.advice))
        layout = row(badge, texts, spacing=12)
        layout.setStretch(1, 1)
        layout.setAlignment(badge, Qt.AlignmentFlag.AlignVCenter)
        layout.setContentsMargins(12, 9, 10, 10)
        address = WINDOWS_PAGES.get(check.key)
        if address and self.device is None and check.state != "ok" and "Windows" in self.facts.get("system", ""):
            layout.addWidget(button("Abrir no Windows", lambda: QDesktopServices.openUrl(QUrl(address))))
        frame.setLayout(layout)
        return frame

    def _read_monitor(self) -> None:
        # Listing the programs takes a while when the computer is busy.
        if self._reading or self.device is not None or self.stack.currentIndex() != 0:
            return
        self._reading = True

        def read() -> dict:
            self._monitor = self._monitor or Monitor()
            return self._monitor.read()

        def done(found: object) -> None:
            self._reading = False
            for key, (value, bar) in self.usage.items():
                value.setText(f"{found[key]:.0f}%")
                bar.setValue(round(found[key]))
            # The same lines every time: new ones would make the window be arranged again every 3 seconds.
            for index, (name, used) in enumerate(found["programs"]):
                size = f"{used / health.GIB:.1f} GB".replace(".", ",") if used >= health.GIB else f"{used // 1024**2} MB"
                self.programs[index][0].setText(name.removesuffix(".exe"))
                self.programs[index][1].setText(size)

        def failed(_error: str) -> None:
            self._reading = False

        run_in_background(self, read, done, failed)

    # Tests

    def _build_tests(self) -> QWidget:
        scroll, content = scroll_column()
        content.setSpacing(8)
        content.addWidget(label("Medições", "SectionTitle"))
        content.addWidget(label("Para um resultado justo, feche os programas pesados e ligue o notebook na tomada."))
        self.test_buttons: dict[str, QPushButton] = {}
        self.test_results: dict[str, QLabel] = {}
        self.volume = QComboBox()
        self.volume.setAccessibleName("Disco do teste")
        self.volume.addItems([item["name"] for item in self.service.volumes()])
        for key, title, description in AUTOMATIC_TESTS:
            self.test_results[key] = result = label("", "")
            start = button("Testar", lambda name=key: self.run_test(name), "play")
            self.test_buttons[key] = start
            extra = [self.volume] if key == "disk" and self.volume.count() > 1 else []
            content.addWidget(self._test_row(title, description, *extra, start, result=result))
        content.addSpacing(10)
        content.addWidget(label("Para ver, ouvir e tocar", "SectionTitle"))
        for title, description, icon_name, panel in MANUAL_TESTS:
            start = button("Abrir", lambda kind=panel: self.open_panel(kind), icon_name)
            content.addWidget(self._test_row(title, description, start))
        content.addStretch(1)
        return scroll

    def _test_row(self, title: str, description: str, *controls: QWidget, result: QLabel | None = None) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(title, "TaskTitle", wrap=False))
        texts.addWidget(label(description))
        if result:
            texts.addWidget(result)
        layout = row(texts, *controls)
        layout.setStretch(0, 1)
        layout.setContentsMargins(14, 9, 12, 10)
        frame.setLayout(layout)
        return frame

    def run_test(self, name: str) -> None:
        if self.running:
            self.service.stop.set()
            return
        self.running = name
        for key, start in self.test_buttons.items():
            start.setEnabled(key == name)
        self.test_buttons[name].setText("Parar")
        self.test_results[name].setText("Testando...")
        self.test_results[name].show()
        volume = self.volume.currentText()

        def finish(message: str = "") -> None:
            self.running = ""
            self.test_buttons[name].setText("Testar")
            for start in self.test_buttons.values():
                start.setEnabled(True)
            self._show_results()
            if message:
                toast(self, message)

        run_in_background(
            self,
            lambda: self.service.run(name, volume),
            lambda _text: finish(),
            lambda error: finish(last_line(error, "O teste não terminou.")),
        )

    def _show_results(self) -> None:
        results = self.service.results()
        for key, target in self.test_results.items():
            if key == self.running:
                continue
            found = results.get(key)
            text = f"{found['text']} ({format_moment(found['at'])})" if found else ""
            if found and found.get("before"):
                text += f"\nAntes: {found['before']}"
            target.setText(text)
            target.setVisible(bool(text))

    def open_panel(self, panel) -> None:
        if panel is None:
            self.screen_test = ScreenTest(self.window())
            self.screen_test.showFullScreen()
            return
        content = panel()
        overlay = open_modal(self, content)
        content.closed.connect(overlay.close)
