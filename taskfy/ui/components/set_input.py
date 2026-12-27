from __future__ import annotations

from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox, QWidget

from taskfy.core.services.gym_service import MAX_REPS, MAX_WEIGHT, STEP
from taskfy.ui.components.decimal_input import DecimalInput
from taskfy.ui.components.widgets import row


class _Whole(QSpinBox):
    def __init__(self, name: str, suffix: str, limit: int):
        super().__init__()
        self.setRange(0, limit)
        self.setSuffix(suffix)
        self.setAccessibleName(name)

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()  # As in DecimalInput.


class SetInput(QWidget):
    """What one set needs: load and repetitions, only repetitions, or a time."""

    def __init__(self, kind: str, weight: float = 0, reps: int = 0):
        super().__init__()
        self.kind = kind
        self.weight = DecimalInput(MAX_WEIGHT, step=STEP, unit="kg")
        self.weight.setAccessibleName("Carga")
        self.reps = _Whole("Repetições", " rep.", MAX_REPS["reps"])
        self.minutes = _Whole("Minutos", " min", MAX_REPS["time"] // 60)
        self.seconds = _Whole("Segundos", " s", 59)
        self.seconds.setSingleStep(5)
        shown: dict[str, tuple[QAbstractSpinBox, ...]] = {
            "weight": (self.weight, self.reps),
            "reps": (self.reps,),
            "time": (self.minutes, self.seconds),
        }
        for widget in shown[kind]:
            widget.setMinimumWidth(96)
        layout = row(*shown[kind])
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self.initial_focus = shown[kind][0]
        self.set_values(weight, reps)

    def set_values(self, weight: float, reps: int) -> None:
        self.weight.setValue(weight)
        self.reps.setValue(reps)
        self.minutes.setValue(reps // 60)
        self.seconds.setValue(reps % 60)
        self._start = self.values()

    def values(self) -> dict:
        timed = self.kind == "time"
        reps = self.minutes.value() * 60 + self.seconds.value() if timed else self.reps.value()
        return {"weight": self.weight.value(), "reps": reps}

    def changed(self) -> bool:
        return self.values() != self._start
