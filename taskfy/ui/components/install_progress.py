"""How each plugin of a list being installed is going."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QSizePolicy, QVBoxLayout, QWidget

from taskfy.integrations.agents.plugins import Step
from taskfy.ui.components.widgets import button, clear_layout, label, row, scroll_column

STATES = {
    "waiting": "Na fila",
    "running": "Instalando…",
    "done": "Instalado",
    "failed": "Não instalado",
    "stopped": "Cancelado",
}
LIST_HEIGHT = 190


def summary(active: bool, steps: list[Step]) -> str:
    count = {state: sum(step.state == state for step in steps) for state in STATES}
    if active:
        ended = len(steps) - count["waiting"] - count["running"]
        return f"Instalando {min(ended + 1, len(steps))} de {len(steps)}"
    parts = [f"{count['done']} instalado" + "s" * (count["done"] != 1)]
    if count["failed"]:
        parts.append(f"{count['failed']} não instalado" + "s" * (count["failed"] != 1))
    if count["stopped"]:
        parts.append(f"{count['stopped']} cancelado" + "s" * (count["stopped"] != 1))
    return ", ".join(parts)


class InstallProgress(QFrame):
    stop = Signal()
    retry = Signal(list)
    dismiss = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TaskCard")
        self._ids: list[str] = []
        self._steps: list[Step] = []
        self._states: list[QLabel] = []
        self.title = label("", "TaskTitle", wrap=False)
        self.stop_button = button("Parar", self._stop, "close")
        self.retry_button = button("Tentar de novo", self._retry, "restore")
        self.close_button = button("Fechar", self.dismiss.emit)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setAccessibleName("Andamento da instalação")
        self.scroll, self.column = scroll_column()
        self.column.setSpacing(4)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        header = row(self.title, self.stop_button, self.retry_button, self.close_button)
        header.setStretch(0, 1)
        layout.addLayout(header)
        layout.addWidget(self.bar)
        layout.addWidget(self.scroll)
        self.hide()

    def _stop(self) -> None:
        self.stop_button.setEnabled(False)
        self.stop.emit()

    def _retry(self) -> None:
        self.retry.emit([step.id for step in self._steps if step.state in {"failed", "stopped"}])

    def show_steps(self, active: bool, steps: list[Step]) -> None:
        self.setVisible(bool(steps))
        if not steps:
            self._ids = []
            return
        if not active:  # What needs attention comes first.
            steps = sorted(steps, key=lambda step: step.state == "done")
        self._steps = steps
        if [step.id for step in steps] != self._ids:
            self._ids = [step.id for step in steps]
            self._fill(steps)
            self.scroll.verticalScrollBar().setValue(0)
        for line, step in zip(self._states, steps, strict=True):
            text = f"{STATES[step.state]}. {step.reason}" if step.reason else STATES[step.state]
            if line.text() != text:
                line.setText(text)
                if active and step.state == "running":
                    self.scroll.ensureWidgetVisible(line)
        self.title.setText(summary(active, steps))
        self.bar.setRange(0, len(steps))
        self.bar.setValue(sum(step.state not in {"waiting", "running"} for step in steps))
        self.bar.setVisible(active)
        self.stop_button.setVisible(active)
        self.stop_button.setEnabled(any(step.state == "waiting" for step in steps))
        self.retry_button.setVisible(not active and any(step.state in {"failed", "stopped"} for step in steps))
        self.close_button.setVisible(not active)
        content = self.scroll.widget()
        height = content.heightForWidth(self.scroll.viewport().width())
        self.scroll.setFixedHeight(min(LIST_HEIGHT, max(height, content.sizeHint().height())))

    def _fill(self, steps: list[Step]) -> None:
        clear_layout(self.column)
        self._states = []
        for step in steps:
            name = label(step.name, "", wrap=False)
            state = label("", "Muted")
            state.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            line = QWidget()
            layout = row(name, state, spacing=12)
            layout.setStretch(1, 1)
            layout.setContentsMargins(0, 0, 0, 0)
            line.setLayout(layout)
            self.column.addWidget(line)
            line.show()  # A hidden line has no height when the list is measured.
            self._states.append(state)
