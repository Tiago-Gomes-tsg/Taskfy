from __future__ import annotations

from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox, QVBoxLayout, QWidget

from taskfy.core.services.gym_service import (
    ASSIST,
    MAX_DROPS,
    MAX_REPS,
    MAX_WEIGHT,
    STEP,
    next_drop,
    set_text,
)
from taskfy.ui.components.decimal_input import DecimalInput
from taskfy.ui.components.widgets import button, label, row

UNITS = {"total": "kg total", "side": "kg cada lado", "body": "kg extra", ASSIST: "kg de ajuda"}


class _Whole(QSpinBox):
    def __init__(self, name: str, suffix: str, limit: int):
        super().__init__()
        self.setRange(0, limit)
        self.setSuffix(suffix)
        self.setAccessibleName(name)

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()  # As in DecimalInput.


class SetInput(QWidget):
    """What one set needs: load and repetitions, only repetitions, or a time.

    When the weight is lowered in the middle of the set, what was done until then is written above, and the fields go on
    with the next part.
    """

    def __init__(self, kind: str, weight: float = 0, reps: int = 0, drops=(), way: str = "", goal: int = 0):
        super().__init__()
        self.kind, self.way, self.goal, self.parts = kind, way, goal, []
        self.weight = DecimalInput(MAX_WEIGHT, step=STEP, unit=UNITS.get(way, "kg"))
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
        fields = row(*shown[kind])
        self.before = label("", "")
        self.back = button("", self.undo_drop, "restore", tooltip="Voltar ao trecho anterior")
        above = row(self.before, self.back)
        above.setStretch(0, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(above)
        layout.addLayout(fields)
        if kind == "weight":
            if way:
                self.weight.setMinimumWidth(170)
            self.lower = button(
                "Aumentei a ajuda" if way == ASSIST else "Baixei o peso",
                self.drop,
                "down",
                tooltip="Guarda o que você já fez e continua a mesma série com outro peso",
            )
            fields.addWidget(self.lower)
        self.initial_focus = shown[kind][0]
        self.set_values(weight, reps, drops)

    def set_values(self, weight: float, reps: int, drops=()) -> None:
        *self.parts, last = [(weight, reps), *drops]
        self._show(*last)
        self._start = self.values()

    def _show(self, weight: float, reps: int) -> None:
        self.weight.setValue(weight)
        self.reps.setValue(reps)
        self.minutes.setValue(reps // 60)
        self.seconds.setValue(reps % 60)
        texts = [set_text("weight", *part, self.way if not index else "") for index, part in enumerate(self.parts)]
        self.before.setText(f"Nesta série: {' + '.join(texts)} +" if texts else "")
        self.before.setVisible(bool(texts))
        self.back.setVisible(bool(texts))
        if self.kind == "weight":
            self.lower.setEnabled(len(self.parts) < MAX_DROPS)

    def drop(self) -> None:
        weight, reps = self.weight.value(), self.reps.value()
        if not reps:
            self.reps.setFocus()
            return
        self.parts.append((weight, reps))
        self._show(*next_drop(weight, reps, self.goal - sum(part[1] for part in self.parts[:-1]), self.way))
        self.weight.setFocus()

    def undo_drop(self) -> None:
        self._show(*self.parts.pop())

    def values(self) -> dict:
        timed = self.kind == "time"
        reps = self.minutes.value() * 60 + self.seconds.value() if timed else self.reps.value()
        (weight, reps), *drops = [*self.parts, (self.weight.value(), reps)]
        return {"weight": weight, "reps": reps, "drops": tuple(drops)}

    def changed(self) -> bool:
        return self.values() != self._start
