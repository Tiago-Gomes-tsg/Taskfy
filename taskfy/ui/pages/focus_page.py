from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.ui.components.focus_ring import FocusRing
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon


class FocusPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.active_session = None
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)
        title = QLabel("Foco")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        panel = QFrame()
        panel.setObjectName("FocusPanel")
        panel_layout = QHBoxLayout(panel)
        panel_layout.setContentsMargins(20, 20, 20, 20)
        panel_layout.setSpacing(22)
        self.ring = FocusRing()
        panel_layout.addWidget(self.ring, 1)

        controls = QVBoxLayout()
        controls.setSpacing(12)
        self.status_label = QLabel("Escolha uma tarefa ou inicie um foco livre.")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        controls.addWidget(self.status_label)

        row = QHBoxLayout()
        self.task_combo = QComboBox()
        self.estimate = QSpinBox()
        self.estimate.setRange(1, 24 * 60)
        self.estimate.setValue(25)
        self.estimate.setSuffix(" min")
        self.estimate.valueChanged.connect(lambda _value: self._tick())
        row.addWidget(self.task_combo, 2)
        row.addWidget(self.estimate)
        controls.addLayout(row)

        presets = QHBoxLayout()
        for minutes in (15, 25, 50):
            preset = QPushButton(f"{minutes} min")
            preset.setProperty("buttonRole", "mode")
            preset.clicked.connect(lambda checked=False, value=minutes: self.set_estimate(value))
            presets.addWidget(preset)
        controls.addLayout(presets)

        buttons = QHBoxLayout()
        self.play_button = QPushButton("Iniciar")
        self.pause_button = QPushButton("Pausar")
        self.resume_button = QPushButton("Continuar")
        self.stop_button = QPushButton("Parar")
        self.finish_button = QPushButton("Concluir tarefa")
        self.play_button.setObjectName("PrimaryButton")
        self.play_button.setIcon(icon("play"))
        self.pause_button.setIcon(icon("pause"))
        self.resume_button.setIcon(icon("play"))
        self.stop_button.setIcon(icon("stop"))
        self.finish_button.setIcon(icon("check"))
        self.play_button.clicked.connect(self.start)
        self.pause_button.clicked.connect(self.pause)
        self.resume_button.clicked.connect(self.resume)
        self.stop_button.clicked.connect(self.stop)
        self.finish_button.clicked.connect(lambda: self.stop(complete=True))
        for button in (
            self.play_button,
            self.pause_button,
            self.resume_button,
            self.stop_button,
            self.finish_button,
        ):
            buttons.addWidget(button)
        controls.addLayout(buttons)
        controls.addStretch(1)
        panel_layout.addLayout(controls, 2)
        root.addWidget(panel, 1)
        root.addStretch(1)

    def refresh(self) -> None:
        selected = self.task_combo.currentData()
        self.task_combo.clear()
        self.task_combo.addItem("Foco livre", None)
        for task in self.services.task_service.list_tasks(sort_by="priority"):
            if task.status not in {"done", "archived"}:
                self.task_combo.addItem(task.title, task.id)
        if selected is not None:
            self.focus_task(selected)
        self.active_session = self.services.focus_service.active_session()
        if self.active_session:
            if self.active_session.state == "running":
                self.timer.start()
            else:
                self.timer.stop()
            self._set_status("Sessão de foco ativa recuperada.")
        self._tick()

    def focus_task(self, task_id: int) -> None:
        for index in range(self.task_combo.count()):
            if self.task_combo.itemData(index) == task_id:
                self.task_combo.setCurrentIndex(index)
                break

    def start(self) -> None:
        self._reload_active_session()
        if self.active_session and self.active_session.state in {"running", "paused"}:
            self._set_status("Já existe uma sessão ativa. Pause, continue ou pare antes de iniciar outra.", True)
            return
        try:
            self.active_session = self.services.focus_service.start(
                self.task_combo.currentData(), self.estimate.value()
            )
            self.timer.start()
            self._set_status("Foco iniciado.")
            self._tick()
            self.data_changed.emit()
        except TaskfyError as exc:
            self._set_status(str(exc), True)

    def pause(self) -> None:
        self._reload_active_session()
        if not self.active_session:
            self._set_status("Nenhuma sessão ativa para pausar.", True)
            return
        if self.active_session.state != "running":
            self._set_status("A sessao precisa estar em execucao para pausar.", True)
            self._sync_buttons()
            return
        try:
            self.active_session = self.services.focus_service.pause(self.active_session.id)
            self.timer.stop()
            self._tick()
            self._set_status("Foco pausado.")
        except TaskfyError as exc:
            self._set_status(str(exc), True)

    def resume(self) -> None:
        self._reload_active_session()
        if not self.active_session:
            self._set_status("Nenhuma sessão pausada para continuar.", True)
            return
        if self.active_session.state != "paused":
            self._set_status("A sessao precisa estar pausada para continuar.", True)
            self._sync_buttons()
            return
        try:
            self.active_session = self.services.focus_service.resume(self.active_session.id)
            self.timer.start()
            self._tick()
            self._set_status("Foco retomado.")
        except TaskfyError as exc:
            self._set_status(str(exc), True)

    def stop(self, complete: bool = False) -> None:
        self._reload_active_session()
        if not self.active_session:
            self._set_status("Nenhuma sessão ativa para parar.", True)
            return
        if self.active_session.state not in {"running", "paused"}:
            self._set_status("Nenhuma sessao em execucao para parar.", True)
            self._sync_buttons()
            return
        try:
            self.active_session = self.services.focus_service.stop(
                self.active_session.id, complete_task=complete
            )
            self.timer.stop()
            self._tick()
            self._set_status("Tarefa finalizada." if complete else "Foco parado.")
            self.data_changed.emit()
        except TaskfyError as exc:
            self._set_status(str(exc), True)

    def _tick(self) -> None:
        if not self.active_session:
            self.ring.set_values(0, self.estimate.value(), "idle")
            self._sync_buttons()
            return
        elapsed = self.services.focus_service.elapsed_seconds(self.active_session)
        self.ring.set_values(elapsed, self.active_session.estimated_minutes, self.active_session.state)
        if self.active_session.state in {"stopped", "completed"}:
            self.timer.stop()
        self._sync_buttons()

    def set_estimate(self, minutes: int) -> None:
        self.estimate.setValue(minutes)
        self._tick()

    def _set_status(self, message: str, notice: bool = False) -> None:
        self.status_label.setText(message)
        if notice:
            self.notice.show_message(message)

    def _reload_active_session(self) -> None:
        active = self.services.focus_service.active_session()
        if active:
            self.active_session = active
            if active.state == "running":
                self.timer.start()
            else:
                self.timer.stop()
            return
        if self.active_session and self.active_session.state in {"running", "paused"}:
            self.active_session = None
            self.timer.stop()

    def _sync_buttons(self) -> None:
        state = self.active_session.state if self.active_session else "idle"
        active = state in {"running", "paused"}
        self.play_button.setEnabled(not active)
        self.pause_button.setEnabled(state == "running")
        self.resume_button.setEnabled(state == "paused")
        self.stop_button.setEnabled(active)
        self.finish_button.setEnabled(active and bool(self.active_session and self.active_session.task_id))
        self.task_combo.setEnabled(not active)
        self.estimate.setEnabled(not active)
