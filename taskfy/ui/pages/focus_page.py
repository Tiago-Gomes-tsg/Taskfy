from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QSizePolicy, QSpinBox, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.time_utils import format_duration, format_moment
from taskfy.ui.components.focus_ring import FocusRing
from taskfy.ui.components.widgets import button, card, clear_layout, label, page_layout, row, toast
from taskfy.ui.utils.outside import plain_tip

ACTIVE = {"running", "paused"}


class FocusPage(QWidget):
    data_changed = Signal()
    time_up = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.active_session = None
        self._announced: int | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self._build()

    def _build(self) -> None:
        root = page_layout(self, "Foco")
        self.ring = FocusRing()
        self.task_combo = QComboBox()
        self.task_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.task_combo.setAccessibleName("Tarefa do foco")
        self.task_combo.currentIndexChanged.connect(lambda _index: self._use_task_estimate())
        self.estimate = QSpinBox()
        self.estimate.setRange(1, 24 * 60)
        self.estimate.setValue(25)
        self.estimate.setSuffix(" min")
        self.estimate.setAccessibleName("Duração do foco")
        self.estimate.valueChanged.connect(lambda _value: self._tick())
        self.presets = [
            button(f"{minutes} min", lambda value=minutes: self.estimate.setValue(value))
            for minutes in (15, 25, 50)
        ]
        self.play_button = button("Iniciar", self.start, "play", primary=True)
        self.pause_button = button("Pausar", self.pause, "pause", primary=True)
        self.resume_button = button("Continuar", self.resume, "play", primary=True)
        self.stop_button = button("Parar", self.stop, "stop")
        self.finish_button = button("Concluir tarefa", lambda: self.stop(complete=True), "check")
        self.status_label = label()

        panel, panel_layout = card(name="FocusPanel")
        panel_layout.setSpacing(12)
        panel_layout.addWidget(self.ring, 1)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panel_layout.addWidget(self.status_label)
        panel_layout.addWidget(self.task_combo)
        panel_layout.addLayout(row(1, self.estimate, *self.presets, 1))
        panel_layout.addLayout(
            row(
                1,
                self.play_button,
                self.pause_button,
                self.resume_button,
                self.stop_button,
                self.finish_button,
                1,
            )
        )
        side, side_layout = card("Últimas sessões")
        side.setFixedWidth(300)
        self.history = QVBoxLayout()
        self.history.setSpacing(8)
        side_layout.addLayout(self.history)
        side_layout.addStretch(1)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(panel, 1)
        body.addWidget(side)
        root.addLayout(body, 1)

    def refresh(self) -> None:
        tasks = self.services.task_service.list_tasks(sort_by="priority_smart")
        titles = {task.id: task.title for task in tasks}
        selected = self.task_combo.currentData()
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem("Foco livre", None)
        for task in tasks:
            if task.status not in {"done", "archived"}:
                self.task_combo.addItem(task.title, task.id)
        self.task_combo.setCurrentIndex(max(0, self.task_combo.findData(selected)))
        self.task_combo.blockSignals(False)
        self._refresh_history(titles)
        self._reload()
        if self._state() in ACTIVE:
            self.focus_task(self.active_session.task_id)
        self._tick()

    def _refresh_history(self, titles: dict[int, str]) -> None:
        clear_layout(self.history)
        recent = [s for s in self.services.focus_service.list_recent(12) if s.state not in ACTIVE][:7]
        for session in recent:
            title = titles.get(session.task_id, "Tarefa removida") if session.task_id else "Foco livre"
            entry = label(title, "", wrap=False)
            entry.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            entry.setToolTip(plain_tip(title))
            self.history.addWidget(entry)
            detail = f"{format_duration(session.elapsed_seconds)}, {format_moment(session.started_at)}"
            self.history.addWidget(label(detail))
        if not recent:
            self.history.addWidget(label("As sessões que você terminar aparecem aqui."))

    def focus_task(self, task_id: int | None) -> None:
        index = self.task_combo.findData(task_id)
        if index >= 0:
            self.task_combo.setCurrentIndex(index)

    def _use_task_estimate(self) -> None:
        task_id = self.task_combo.currentData()
        if task_id is None or self._state() in ACTIVE:
            return
        if minutes := self.services.task_service.get(task_id).estimated_minutes:
            self.estimate.setValue(minutes)

    def start(self) -> None:
        def begin() -> None:
            self.active_session = self.services.focus_service.start(
                self.task_combo.currentData(), self.estimate.value()
            )

        self._change(begin)

    def pause(self) -> None:
        self._change(lambda: self.services.focus_service.pause(self._session_id()))

    def resume(self) -> None:
        self._change(lambda: self.services.focus_service.resume(self._session_id()))

    def stop(self, complete: bool = False) -> None:
        self._change(
            lambda: self.services.focus_service.stop(self._session_id(), complete_task=complete),
            "Foco registrado e tarefa concluída." if complete else "Foco registrado.",
        )

    def toggle(self) -> None:
        """Start, pause or continue, whichever applies."""
        self._reload()
        {"running": self.pause, "paused": self.resume}.get(self._state(), self.start)()

    def _change(self, action, message: str = "") -> None:
        # The tray may have changed the session since this page last looked.
        self._reload()
        try:
            action()
        except TaskfyError as exc:
            message = str(exc)
        if message:
            toast(self, message)
        self.refresh()
        self.data_changed.emit()

    def _session_id(self) -> int:
        if not self.active_session:
            raise ValidationError("Nenhuma sessão de foco ativa.")
        return self.active_session.id

    def _reload(self) -> None:
        self.active_session = self.services.focus_service.active_session()
        if self._state() == "running":
            self.timer.start()
        else:
            self.timer.stop()

    def _state(self) -> str:
        return self.active_session.state if self.active_session else "idle"

    def _tick(self) -> None:
        state = self._state()
        session = self.active_session
        if session:
            elapsed = self.services.focus_service.elapsed_seconds(session)
            minutes = session.estimated_minutes or 25
            if state == "running":
                if elapsed % 30 == 0:
                    self.services.focus_service.heartbeat(session)
                self._check_time(session, elapsed, minutes)
        else:
            elapsed, minutes = 0, self.estimate.value()
        self.ring.set_values(elapsed, minutes, state)
        over = elapsed >= minutes * 60
        self.status_label.setText(
            {
                "running": "O tempo planejado terminou. Pare quando quiser." if over else "Você está em foco.",
                "paused": "Foco pausado.",
            }.get(state, "Escolha uma tarefa ou comece um foco livre.")
        )
        active = state in ACTIVE
        self.play_button.setVisible(not active)
        self.pause_button.setVisible(state == "running")
        self.resume_button.setVisible(state == "paused")
        self.stop_button.setVisible(active)
        self.finish_button.setVisible(active and session.task_id is not None)
        for widget in (self.task_combo, self.estimate, *self.presets):
            widget.setEnabled(not active)

    def _check_time(self, session, elapsed: int, minutes: int) -> None:
        if elapsed >= minutes * 60 and self._announced != session.id:
            self._announced = session.id
            self.time_up.emit(f"{format_duration(minutes * 60)} de foco completos.")
