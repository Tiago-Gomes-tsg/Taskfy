from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QDateEdit,
    QGridLayout,
    QPlainTextEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.services.body_service import (
    BY_KEY,
    PARTS,
    BodyService,
    body_mass_index,
    gain_text,
    size_text,
)
from taskfy.ui.components.chart_widgets import LineChart
from taskfy.ui.components.decimal_input import DecimalInput
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import (
    button,
    card,
    check_tab,
    confirm,
    label,
    open_modal,
    row,
    scroll_column,
    tab_bar,
)

ABOUT = "Estes dados ficam nos seus aparelhos. A IA só lê quando você pede, e o que ela lê vai para o serviço de IA que você usa."
CHART = 40
SHOWN = 6


class BodyView(QWidget):
    """The measures of the body. `changed` runs after one of them changes, and `see` when another is chosen."""

    def __init__(self, body: BodyService, chosen: str, changed: Callable[[], object], see: Callable[[str], object]):
        super().__init__()
        self.body, self.changed, self.see = body, changed, see
        self.history = body.history()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.days = body.days()
        if not self.days:
            text = f"Anote peso, medidas, dobras, bioimpedância ou só o que você tiver, e veja como tudo muda. {ABOUT}"
            empty = EmptyState("Sua avaliação corporal", text, "Nova avaliação")
            empty.action_requested.connect(self.edit)
            layout.addWidget(empty)
            return
        layout.addLayout(row(label("Tudo é opcional.", wrap=False), 1, button("Nova avaliação", self.edit, "plus", primary=True)))
        layout.addLayout(self._cards())
        layout.addWidget(self._assessments())
        for title, sizes in PARTS:
            if known := [size for size in sizes if size.key in self.history]:
                layout.addWidget(self._table(title, known))
        if self.history:
            shown = chosen if chosen in self.history else "weight" if "weight" in self.history else next(iter(self.history))
            layout.addWidget(self._measure(shown))
        layout.addWidget(label(ABOUT))

    def _cards(self) -> QGridLayout:
        cards = [
            StatCard(BY_KEY[key].title, size_text(key, self.history[key][-1][1]), self._change(key))
            for key in ("height", "weight", "fat", "muscle_mass")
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
        if len(values) == 1:
            return f"em {values[0][0]:%d/%m/%Y}"
        return gain_text(key, values[0], values[-1][1])

    def _assessments(self) -> QWidget:
        frame, layout = card("Avaliações")
        notes = self.body.notes()
        for day in self.days[:SHOWN]:
            count = len(self.body.sheet(day))
            parts = [f"{count} {'medida' if count == 1 else 'medidas'}" if count else "", "observações" if day in notes else ""]
            when = label(f"{day:%d/%m/%Y}", "", wrap=False)
            when.setFixedWidth(90)
            layout.addLayout(row(when, label(" e ".join(part for part in parts if part), wrap=False), 1, button("Ver", lambda d=day: self.see_day(d))))
        if len(self.days) > SHOWN:
            older = QDateEdit()
            older.setCalendarPopup(True)
            older.setDisplayFormat("dd/MM/yyyy")
            older.setAccessibleName("Data de uma avaliação mais antiga")
            older.setMaximumDate(QDate.currentDate())
            older.setMinimumWidth(135)
            last = self.days[SHOWN]
            older.setDate(QDate(last.year, last.month, last.day))
            text = f"E mais {len(self.days) - SHOWN}. Abra pela data:"
            layout.addLayout(row(label(text, wrap=False), older, button("Ver", lambda: self.see_day(older.date().toPython())), 1))
        return frame

    def see_day(self, day: date) -> None:
        """What was measured on a day, against the time before."""
        dialog, layout = _dialog(f"Avaliação de {day:%d/%m/%Y}")
        scroll, content = scroll_column()
        rows = [(item.size.title, item.value, item.gain or "primeira vez") for item in self.body.changes(day, day)]
        rows += [(title, value, "calculado") for title, value in self.body.calculated(day)]
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setColumnStretch(2, 1)
        for line, (title, value, more) in enumerate(rows):
            grid.addWidget(label(title, "", wrap=False), line, 0)
            grid.addWidget(label(value, "TaskTitle", wrap=False), line, 1)
            grid.addWidget(label(more, wrap=False), line, 2)
        content.addLayout(grid)
        note = self.body.notes().get(day)
        if note:
            content.addWidget(label("Observações", "SectionTitle"))
            content.addWidget(label(note, ""))
        if not rows and not note:
            content.addWidget(label("Nada foi anotado neste dia."))
        content.addStretch(1)
        scroll.setMinimumHeight(min(440, 60 + 26 * len(rows) + (80 if note else 0)))
        layout.addWidget(scroll)

        def remove() -> None:
            def run() -> None:
                overlay.close()
                self.body.remove_day(day)
                self.changed()

            text = f"Tudo o que foi anotado em {day:%d/%m/%Y} sai de todos os seus aparelhos."
            confirm(self, "Excluir esta avaliação?", text, "Excluir", run)

        def edit() -> None:
            overlay.close()
            self.edit(day)

        delete = button("Excluir", remove, "delete")
        delete.setVisible(bool(rows or note))
        layout.addLayout(row(delete, 1, button("Fechar", lambda: overlay.close()), button("Editar", edit, "edit", primary=True)))
        overlay = open_modal(self, dialog)

    def _table(self, title: str, sizes: list) -> QWidget:
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setColumnStretch(2, 1)
        for line, size in enumerate(sizes):
            grid.addWidget(label(size.title, "", wrap=False), line, 0)
            grid.addWidget(label(size_text(size.key, self.history[size.key][-1][1]), "TaskTitle", wrap=False), line, 1)
            grid.addWidget(label(self._change(size.key), wrap=False), line, 2)
            see = button("", lambda k=size.key: self.see(k), "reports", tooltip=f"Evolução de {size.title}")
            grid.addWidget(see, line, 3)
        return card(title, grid)[0]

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

    def edit(self, day: date | None = None) -> None:
        """What the day already has is shown, and a value erased leaves it."""
        dialog, layout = _dialog("Avaliação corporal")
        notice = InlineNotice()
        today = QDate.currentDate()
        when = QDateEdit(QDate(day.year, day.month, day.day) if day else today)
        when.setCalendarPopup(True)
        when.setDisplayFormat("dd/MM/yyyy")
        when.setMaximumDate(today)
        when.setAccessibleName("Dia da avaliação")
        when.setMinimumWidth(135)
        when.setKeyboardTracking(False)
        inputs, stack = {}, QStackedWidget()
        for _title, sizes in PARTS:
            page, content = scroll_column()
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            half = (len(sizes) + 1) // 2
            for index, size in enumerate(sizes):
                field = inputs[size.key] = DecimalInput(size.most, unit=size.unit, optional=True)
                field.setAccessibleName(size.title)
                column = index // half * 2
                grid.addWidget(label(size.title, "", wrap=False), index % half, column)
                grid.addWidget(field, index % half, column + 1)
                grid.setColumnStretch(column + 1, 1)
            content.addLayout(grid)
            content.addStretch(1)
            stack.addWidget(page)
        note = QPlainTextEdit()
        note.setPlaceholderText("Quem avaliou, o aparelho usado, como você estava")
        note.setAccessibleName("Observações")
        note.setTabChangesFocus(True)
        stack.addWidget(note)
        stack.setMinimumHeight(330)
        titles = [title for title, _sizes in PARTS] + ["Observações"]

        def show(key: str) -> None:
            stack.setCurrentIndex(int(key))
            check_tab(tabs, key)

        tabs = tab_bar([(str(index), title, "") for index, title in enumerate(titles)], show)
        known: dict = {"values": {}, "note": ""}

        def load() -> None:
            """What the person typed stays, even when the date changes."""
            chosen = when.date().toPython()
            values, text = self.body.sheet(chosen), self.body.notes().get(chosen, "")
            for key, field in inputs.items():
                if field.value() == known["values"].get(key, 0):
                    field.setValue(values.get(key, 0))
            if note.toPlainText().strip() == known["note"]:
                note.setPlainText(text)
            known.update(values=values, note=text)

        load()
        when.dateChanged.connect(load)
        layout.addWidget(notice)
        layout.addWidget(label("Tudo é opcional: preencha só o que você tem. Apagar um valor tira ele desse dia."))
        layout.addLayout(row(label("Dia", "", wrap=False), when, 1))
        half = (len(titles) + 1) // 2
        layout.addLayout(row(*list(tabs.values())[:half], 1))
        layout.addLayout(row(*list(tabs.values())[half:], 1))
        layout.addWidget(stack)
        show("0")

        def save() -> None:
            values = {key: field.value() or None for key, field in inputs.items() if field.value() != known["values"].get(key, 0)}
            text = note.toPlainText().strip()
            try:
                self.body.save(values, when.date().toPython(), None if text == known["note"] else text)
            except TaskfyError as exc:
                notice.show_message(str(exc), timeout_ms=0)
                return
            overlay.close()
            self.changed()

        layout.addLayout(
            row(1, button("Cancelar", lambda: overlay.close()), button("Salvar", save, "check", primary=True)),
        )
        overlay = open_modal(self, dialog)
        inputs["weight"].setFocus(Qt.FocusReason.OtherFocusReason)


def _dialog(title: str) -> tuple[QWidget, QVBoxLayout]:
    dialog = QWidget()
    dialog.setObjectName("InlineModal")
    dialog.setFixedWidth(720)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 18, 22, 20)
    layout.setSpacing(12)
    layout.addWidget(label(title, "DialogTitle"))
    return dialog, layout
