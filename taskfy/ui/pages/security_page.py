from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.cyber import lessons, protection, rooms
from taskfy.core.errors import TaskfyError
from taskfy.core.services.security_service import script_about
from taskfy.core.time_utils import format_moment, utc_now_iso
from taskfy.integrations.cyber import programs
from taskfy.ui.components.check_list import CheckList, CheckRow, open_link
from taskfy.ui.components.defense_panel import DefensePanel
from taskfy.ui.components.pentest_panel import PentestPanel
from taskfy.ui.components.training_rooms import RoomList, RoomView
from taskfy.ui.components.widgets import (
    button,
    card,
    clear_layout,
    confirm,
    label,
    last_line,
    page_layout,
    row,
    scroll_column,
    toast,
)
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
MODES = (("protection", "Proteção", "shield"), ("defense", "Defesa", "tools"), ("pentest", "Pentest", "search"), ("lab", "Laboratório", "play"), ("study", "Estudo", "book"))


class SecurityPage(QWidget):
    """Protection of this computer, and a safe place to study how attacks work."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.security_service
        self.analyzing = self.analyzed = False
        self.lab_busy = ""
        self.docker = ""
        self.running: set[str] = set()
        self.mode_buttons: dict[str, QPushButton] = {}
        for key, text, icon_name in MODES:
            mode = QPushButton(text)
            mode.setCheckable(True)
            mode.setIcon(icon(icon_name))
            mode.clicked.connect(lambda _checked=False, k=key: self.set_mode(k))
            self.mode_buttons[key] = mode
        root = page_layout(self, "Segurança", *self.mode_buttons.values())
        self.practice_timer = QTimer(self, interval=2000)
        self.practice_timer.timeout.connect(self._show_practice)
        self.stack = QStackedWidget()
        self.defense = DefensePanel(self.service)
        self.pentest = PentestPanel(self.service)
        for page in (self._build_protection(), self.defense, self.pentest, self._build_laboratory(), self._build_study()):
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

    def refresh(self) -> None:
        if self.mode == "protection" and not self.analyzed and not self.analyzing:
            self.analyze()
        elif self.mode == "defense":
            self.defense.refresh()
        elif self.mode == "pentest":
            self.pentest.refresh()
        elif self.mode == "lab":
            self.rooms.refresh()
            self._show_practice()
            self._show_programs()
            self._show_scripts()
            self.look_at_docker()
        elif self.mode == "study":
            self._show_progress()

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

    # Laboratory

    def _build_laboratory(self) -> QWidget:
        self.lab_stack = QStackedWidget()
        self.rooms = RoomList(self.service, self.open_room)
        self.lab_stack.addWidget(self._build_lab())
        self.room: RoomView | None = None
        return self.lab_stack

    def open_room(self, room: rooms.Room) -> None:
        self.close_room()
        self.room = RoomView(self.service, room, self.close_room, self.open_site)
        self.lab_stack.addWidget(self.room)
        self.lab_stack.setCurrentWidget(self.room)

    def close_room(self) -> None:
        if self.room:
            self.lab_stack.removeWidget(self.room)
            self.room.deleteLater()
            self.room = None
        self.lab_stack.setCurrentIndex(0)
        self.rooms.refresh()

    def open_site(self) -> None:
        if self.service.practice.address:
            self.open_practice()
        else:
            self.toggle_practice()

    def _build_lab(self) -> QWidget:
        area, column = scroll_column()
        column.addWidget(label("Salas de treino", "SectionTitle"))
        column.addWidget(label("Cada sala tem uma história, objetivos para cumprir e a defesa no fim. No modo guiado, eu ensino cada passo. No modo sozinho, você tenta, pede dicas aos poucos e vê a explicação se travar."))
        column.addWidget(self.rooms)
        column.addSpacing(8)
        column.addWidget(label("Site de treino", "SectionTitle"))
        column.addWidget(label("Uma lanchonete de mentira com cinco falhas de propósito. Já vem no Taskfy, não precisa do Docker e só este PC alcança. Cada falha tem a versão corrigida, para você ver a defesa funcionar."))
        self.practice_text = label("", "")
        self.practice_open = button("Abrir", self.open_practice)
        self.practice_power = button("Ligar", self.toggle_practice, "play", primary=True)
        practice_line = row(self.practice_text, self.practice_open, self.practice_power)
        practice_line.setStretch(0, 1)
        column.addLayout(practice_line)
        column.addSpacing(8)
        column.addWidget(label("Máquinas de treino", "SectionTitle"))
        column.addWidget(label("Sites cheios de falhas de propósito, que rodam no Docker e só este PC alcança. É o lugar certo para atacar sem risco. Desligue quando terminar."))
        self.docker_text = label("", "")
        self.docker_button = button("Abrir o Docker", self.start_docker, "play")
        self.docker_check = button("Verificar de novo", self.look_at_docker, "restore")
        docker_line = row(self.docker_text, self.docker_button, self.docker_check)
        docker_line.setStretch(0, 1)
        column.addLayout(docker_line)
        self.lab_buttons: dict[str, tuple[QPushButton, QPushButton]] = {}
        for lab in lessons.LABS:
            opened = button("Abrir", lambda item=lab: open_link(f"http://127.0.0.1:{item.ports[0]}{item.path}"))
            power = button("Ligar", lambda item=lab: self.toggle_lab(item), "play")
            self.lab_buttons[lab.key] = (opened, power)
            column.addWidget(_line(lab.name, f"{lab.about} O primeiro uso baixa {lab.size}.", opened, power))
        column.addSpacing(8)
        column.addWidget(label("Programas de profissional", "SectionTitle"))
        column.addWidget(label("Estes você instala pelo site oficial, e cada um abre na própria janela. As ferramentas de proteção que rodam dentro do Taskfy ficam na aba Defesa."))
        self.programs = QVBoxLayout()
        column.addLayout(self.programs)
        column.addSpacing(8)
        folder = button("Abrir pasta", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.service.scripts_dir))))
        column.addLayout(row(label("Scripts para ler, mudar e rodar", "SectionTitle", wrap=False), 1, folder))
        column.addWidget(label("São cópias suas. Mude à vontade e ponha os seus .py e .ps1 na mesma pasta."))
        self.scripts = QVBoxLayout()
        column.addLayout(self.scripts)
        column.addStretch(1)
        return area

    def _show_practice(self) -> None:
        address = self.service.practice.address
        solved, total = len(self.service.solved()), len(lessons.CHALLENGES)
        self.practice_text.setText(f"{f'Ligado em {address}' if address else 'Desligado'}. {solved} de {total} desafios resolvidos.")
        self.practice_open.setEnabled(bool(address))
        self.practice_power.setText("Desligar" if address else "Ligar")
        self.practice_power.setIcon(icon("stop" if address else "play", "on_primary"))
        (self.practice_timer.start if address else self.practice_timer.stop)()
        if self.room:
            self.room.refresh()

    def toggle_practice(self) -> None:
        try:
            if self.service.practice.address:
                self.service.practice.stop()
            else:
                self.service.start_practice()
                self.open_practice()
        except TaskfyError as error:
            toast(self, str(error))
        self._show_practice()

    def open_practice(self) -> None:
        open_link(self.service.practice.address)

    def _show_programs(self) -> None:
        clear_layout(self.programs)
        for program in lessons.PROGRAMS:
            path = programs.find(program)
            controls = [button("Site oficial", lambda item=program: open_link(item.page))]
            # Nmap is a terminal program: it is used from the Pentest tab.
            if path and program.key != "nmap":
                controls.append(button("Abrir", lambda found=path: self._start(found), "play"))
            state = "Instalado." if path else "Não instalado."
            self.programs.addWidget(_line(program.name, f"{program.about} {state}", *controls))

    def _start(self, path: str) -> None:
        try:
            programs.start(path)
        except OSError:
            # Windows refuses here a program that needs administrator rights.
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _show_scripts(self) -> None:
        clear_layout(self.scripts)
        for path in self.service.scripts():
            read = button("Ler e mudar", lambda item=path: programs.edit(item))
            run = button("Rodar", lambda item=path: self.run_script(item), "play")
            self.scripts.addWidget(_line(path.name, script_about(path), read, run))

    def run_script(self, path) -> None:
        try:
            programs.run_script(path)
        except (OSError, TaskfyError) as error:
            toast(self, last_line(error, "O script não abriu."))

    def look_at_docker(self) -> None:
        self.docker_check.setEnabled(False)

        def look() -> tuple[str, set[str]]:
            state = programs.docker_state()
            return state, programs.labs_running() if state == "ready" else set()

        def done(found: tuple[str, set[str]]) -> None:
            self.docker_check.setEnabled(True)
            self.docker, self.running = found
            self._show_labs()

        run_in_background(self, look, done, lambda _error: self.docker_check.setEnabled(True))

    def _show_labs(self) -> None:
        texts = {
            "ready": "O Docker está ligado.",
            "stopped": "O Docker está instalado, mas fechado.",
            "missing": "O Docker não está instalado neste PC.",
        }
        self.docker_text.setText(texts.get(self.docker, "Procurando o Docker..."))
        self.docker_button.setVisible(self.docker == "stopped" and bool(programs.docker_desktop()))
        for key, (opened, power) in self.lab_buttons.items():
            on = key in self.running
            opened.setEnabled(on)
            power.setEnabled(self.docker == "ready" and not self.lab_busy)
            busy = self.lab_busy == key
            power.setText(("Desligando..." if on else "Ligando...") if busy else "Desligar" if on else "Ligar")

    def start_docker(self) -> None:
        programs.start(programs.docker_desktop())
        self.docker_button.setEnabled(False)
        self.docker_text.setText("Abrindo o Docker. Leva cerca de um minuto...")

        def finish(ready: bool = False) -> None:
            self.docker_button.setEnabled(True)
            if not ready:
                toast(self, "O Docker não abriu. A janela dele mostra o motivo. Depois use Verificar de novo.")
            self.look_at_docker()

        run_in_background(self, programs.wait_for_docker, finish, lambda _error: finish())

    def toggle_lab(self, lab: lessons.Lab) -> None:
        if lab.key in self.running:
            self._change_lab(lab, programs.stop_lab)
            return
        free = programs.free_memory()
        memory = "" if free >= lab.memory else (
            f" Há só {free} MB de memória livre e ele costuma precisar de {lab.memory} MB, então o PC pode ficar lento."
        )

        def turn_on(chosen: lessons.Lab) -> None:
            programs.start_lab(chosen)
            programs.wait_for_lab(chosen)

        confirm(
            self,
            f"Ligar {lab.name}?",
            f"O Docker vai baixar {lab.image}, {lab.size}, se ainda não tiver. O site é vulnerável de propósito e só "
            f"este PC consegue abrir.{memory}",
            "Ligar",
            lambda: self._change_lab(lab, turn_on),
        )

    def _change_lab(self, lab: lessons.Lab, change) -> None:
        self.lab_busy = lab.key
        self._show_labs()

        def finish(message: str = "") -> None:
            self.lab_busy = ""
            if message:
                toast(self, message)
            self.look_at_docker()

        run_in_background(
            self,
            lambda: change(lab),
            lambda _result: finish(),
            lambda error: finish(last_line(error, "Não funcionou. Veja se o Docker está aberto.")),
        )

    # Study

    def _build_study(self) -> QWidget:
        area, column = scroll_column()
        self.progress_text = label("", "SectionTitle")
        cards = button("Criar cartões em Estudar", self.add_cards, "copy")
        head = row(self.progress_text, cards)
        head.setStretch(0, 1)
        column.addLayout(head)
        column.addWidget(label(lessons.RULES))
        self.lesson_checks: dict[str, QCheckBox] = {}
        self.lesson_cards: dict[str, LessonStudy] = {}
        for lesson in lessons.LESSONS:
            frame, layout = card()
            layout.addWidget(label(lesson.title, "SectionTitle"))
            layout.addWidget(label(lesson.about, ""))
            study = LessonStudy(lesson)
            self.lesson_cards[lesson.key] = study
            layout.addWidget(study)
            for step in lesson.practice:
                layout.addWidget(label(f"Prática: {step}"))
            done = QCheckBox("Feito")
            done.setAccessibleName(f"Feito: {lesson.title}")
            done.toggled.connect(lambda checked, key=lesson.key: self._learn(key, checked))
            self.lesson_checks[lesson.key] = done
            links = [button(text, lambda address=address: open_link(address)) for text, address in lesson.links]
            practice = button("Praticar aqui", lambda place=lesson.place: self.practise(place), "play")
            practice.setAccessibleName(f"Praticar aqui: {lesson.title}")
            layout.addLayout(row(done, 1, *links, study.toggle_button, practice))
            column.addWidget(frame)
        column.addSpacing(8)
        column.addWidget(label("Onde treinar", "SectionTitle"))
        for name, about, address in lessons.TRAINING:
            column.addWidget(_line(name, about, button("Abrir site", lambda link=address: open_link(link))))
        column.addStretch(1)
        return area

    def _show_progress(self) -> None:
        learned = self.service.learned()
        for key, check in self.lesson_checks.items():
            check.blockSignals(True)
            check.setChecked(key in learned)
            check.blockSignals(False)
        self.progress_text.setText(f"Trilha: {len(learned & set(self.lesson_checks))} de {len(self.lesson_checks)} etapas feitas")

    def practise(self, place: str) -> None:
        if place in self.mode_buttons:
            self.set_mode(place)
            return
        self.set_mode("pentest")
        self.pentest.show_tool(place)

    def _learn(self, key: str, done: bool) -> None:
        self.service.set_learned(key, done)
        self._show_progress()

    def add_cards(self) -> None:
        added = self.service.add_cards()
        if added:
            toast(self, f"{added} cartões no baralho {lessons.DECK}, na página Estudar.")
        else:
            toast(self, f"O baralho {lessons.DECK} já tem todos.")


class LessonStudy(QWidget):
    """The ideas of a lesson and questions to check them, closed until asked for."""

    def __init__(self, lesson: lessons.Lesson):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 4)
        root.setSpacing(7)
        for idea in lesson.ideas:
            root.addWidget(label(f"• {idea}", ""))
        self.answers: list[tuple[list[QPushButton], QLabel]] = []
        for question in lesson.questions:
            root.addSpacing(4)
            root.addWidget(label(question.text, "TaskTitle"))
            verdict = label("", "")
            verdict.hide()
            choices = []
            for index, option in enumerate(question.options):
                choice = button(option, lambda q=question, i=index, v=verdict: self.answer(q, i, v))
                choices.append(choice)
                root.addLayout(row(choice, 1))
            root.addWidget(verdict)
            self.answers.append((choices, verdict))
        self.toggle_button = button("Aprender", self.toggle, "book")
        self.toggle_button.setAccessibleName(f"Aprender: {lesson.title}")
        self.hide()

    def toggle(self) -> None:
        self.setVisible(self.isHidden())
        self.toggle_button.setText("Aprender" if self.isHidden() else "Fechar")

    @staticmethod
    def answer(question: lessons.Question, index: int, verdict: QLabel) -> None:
        verdict.setText(f"Certo. {question.why}" if index == question.right else "Ainda não. Releia as ideias acima e tente outra.")
        verdict.show()


def _summary(checks: list[protection.Check]) -> str:
    bad = sum(check.state == "bad" for check in checks)
    warn = sum(check.state == "warn" for check in checks)
    parts = []
    if bad:
        parts.append("1 problema" if bad == 1 else f"{bad} problemas")
    if warn:
        parts.append("1 ponto de atenção" if warn == 1 else f"{warn} pontos de atenção")
    return " e ".join(parts) or "Nenhum problema encontrado"


def _line(title: str, about: str, *controls: QWidget) -> QWidget:
    frame, layout = card(name="TaskCard")
    layout.setContentsMargins(14, 9, 12, 10)
    texts = QVBoxLayout()
    texts.setSpacing(2)
    texts.addWidget(label(title, "TaskTitle"))
    texts.addWidget(label(about))
    line = row(texts, *controls)
    line.setStretch(0, 1)
    layout.addLayout(line)
    return frame
