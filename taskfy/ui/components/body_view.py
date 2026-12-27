from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDateEdit, QGridLayout, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.services.body_service import BY_KEY, SIZES, BodyService, body_mass_index, size_text
from taskfy.ui.components.chart_widgets import LineChart
from taskfy.ui.components.decimal_input import DecimalInput
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import button, card, confirm, label, open_modal, row

ABOUT = "Estes dados ficam só nos seus aparelhos. A IA não tem acesso a eles."
CHART = 40


class BodyView(QWidget):
    """The measures of the body. `changed` runs after one of them changes, and `see` when another is chosen."""

    def __init__(self, body: BodyService, chosen: str, changed: Callable[[], object], see: Callable[[str], object]):
        super().__init__()
        self.body, self.changed, self.see = body, changed, see
        self.history = body.history()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        if not self.history:
            text = f"Anote altura, peso e as medidas que quiser, e veja como elas mudam. {ABOUT}"
            empty = EmptyState("Seus dados físicos", text, "Anotar medidas")
            empty.action_requested.connect(self.edit)
            layout.addWidget(empty)
            return
        layout.addLayout(row(label(ABOUT, wrap=False), 1, button("Atualizar medidas", self.edit, "edit", primary=True)))
        layout.addLayout(self._cards())
        layout.addWidget(self._table())
        shown = chosen if chosen in self.history else "weight" if "weight" in self.history else next(iter(self.history))
        layout.addWidget(self._measure(shown))

    def _cards(self) -> QGridLayout:
        cards = [
            StatCard(BY_KEY[key].title, size_text(key, self.history[key][-1][1]), self._change(key))
            for key in ("height", "weight", "fat")
            if key in self.history
        ]
        if index := body_mass_index(self.history):
            text = f"{index:g}".replace(".", ",")
            cards.append(StatCard("IMC", text, "não separa músculo de gordura"))
        grid = QGridLayout()
        grid.setSpacing(12)
        for column, item in enumerate(cards):
            grid.addWidget(item, 0, column)
            grid.setColumnStretch(column, 1)
        return grid

    def _change(self, key: str) -> str:
        """Since the first time it was written."""
        values = self.history[key]
        (first, before), (last, now) = values[0], values[-1]
        if first == last:
            return f"em {last:%d/%m/%Y}"
        if now == before:
            return f"igual a {first:%d/%m/%Y}"
        return f"{'+' if now > before else '−'}{size_text(key, abs(now - before))} desde {first:%d/%m/%Y}"

    def _table(self) -> QWidget:
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setColumnStretch(2, 1)
        for line, size in enumerate(item for item in SIZES if item.key in self.history):
            grid.addWidget(label(size.title, "", wrap=False), line, 0)
            grid.addWidget(label(size_text(size.key, self.history[size.key][-1][1]), "TaskTitle", wrap=False), line, 1)
            grid.addWidget(label(self._change(size.key), wrap=False), line, 2)
            see = button("", lambda k=size.key: self.see(k), "reports", tooltip=f"Evolução de {size.title}")
            grid.addWidget(see, line, 3)
        return card("Medidas", grid)[0]

    def _measure(self, key: str) -> QWidget:
        values = self.history[key]
        frame, layout = card(f"Evolução: {BY_KEY[key].title}")
        if len(values) > 1:
            chart = LineChart(BY_KEY[key].title)
            chart.set_rows([(f"{day:%d/%m}", value, size_text(key, value)) for day, value in values[-CHART:]])
            layout.addWidget(chart)
        for day, value in reversed(values[-10:]):
            when = label(f"{day:%d/%m/%Y}", wrap=False)
            when.setFixedWidth(90)
            text = size_text(key, value)
            layout.addLayout(
                row(
                    when,
                    label(text, "", wrap=False),
                    1,
                    button("", lambda d=day, t=text: self._remove(key, d, t), "delete", tooltip=f"Excluir {text} de {day:%d/%m/%Y}"),
                )
            )
        return frame

    def _remove(self, key: str, day: date, text: str) -> None:
        def run() -> None:
            self.body.remove(key, day)
            self.changed()

        confirm(self, f"Excluir {text}?", f"{BY_KEY[key].title} de {day:%d/%m/%Y}.", "Excluir", run)

    def edit(self) -> None:
        dialog = QWidget()
        dialog.setObjectName("InlineModal")
        dialog.setFixedWidth(620)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(12)
        notice = InlineNotice()
        when = QDateEdit(QDate.currentDate())
        when.setCalendarPopup(True)
        when.setDisplayFormat("dd/MM/yyyy")
        when.setMaximumDate(QDate.currentDate())
        when.setAccessibleName("Dia das medidas")
        inputs = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        half = (len(SIZES) + 1) // 2
        for index, size in enumerate(SIZES):
            field = inputs[size.key] = DecimalInput(size.most, unit=size.unit, optional=True)
            field.setAccessibleName(size.title)
            if size.key == "height" and size.key in self.history:
                field.setValue(self.history[size.key][-1][1])
            column = index // half * 2
            grid.addWidget(label(size.title, "", wrap=False), index % half, column)
            grid.addWidget(field, index % half, column + 1)
            grid.setColumnStretch(column + 1, 1)
        for item in (label("Atualizar medidas", "DialogTitle"), notice):
            layout.addWidget(item)
        layout.addWidget(label("Preencha só o que você mediu. O que ficar vazio não muda."))
        layout.addLayout(row(label("Dia", "", wrap=False), when, 1))
        layout.addLayout(grid)

        def save() -> None:
            values = {key: field.value() for key, field in inputs.items() if field.value()}
            known = self.history.get("height")
            if len(values) > 1 and known and values.get("height") == known[-1][1]:
                del values["height"]  # It was only shown, so it is not a new measure.
            try:
                self.body.save(values, when.date().toPython())
            except TaskfyError as exc:
                notice.show_message(str(exc), timeout_ms=0)
                return
            overlay.close()
            self.changed()

        layout.addLayout(
            row(1, button("Cancelar", lambda: overlay.close()), button("Salvar", save, "check", primary=True)),
        )
        overlay = open_modal(self, dialog)
        inputs["weight" if "height" in self.history else "height"].setFocus(Qt.FocusReason.OtherFocusReason)

