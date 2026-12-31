from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit, QGridLayout, QVBoxLayout, QWidget

from taskfy.core.services.gym_report import KINDS, GymReport, Report, beside
from taskfy.core.time_utils import local_today
from taskfy.ui.components.chart_widgets import BarList, DayBars
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import button, card, check_tab, label, row, tab_bar

SHOWN = 12


class GymReportView(QWidget):
    """The gym and the body in a day, week, month or year. `see` runs when another period is chosen."""

    def __init__(self, reports: GymReport, kind: str, day: date | None, see: Callable[[str, date | None], object], open_body: Callable[[], object]):
        super().__init__()
        self.see = see
        self.report = report = reports.report(kind, day)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        tabs = tab_bar([(key, title, "") for key, title in KINDS], lambda key: see(key, day))
        check_tab(tabs, kind)
        layout.addLayout(row(*tabs.values(), 1, *self._arrows(day)))
        layout.addLayout(self._numbers())
        compared = f"“Antes” é {report.before_text}." if report.totals.sets else "Nenhuma série neste período."
        layout.addWidget(label(compared, wrap=False))
        if report.bars and report.totals.sets:
            chart = DayBars("Séries no período")
            chart.set_rows([(name, count, str(count)) for name, count in report.bars])
            layout.addWidget(card("Séries por mês" if kind == "year" else "Séries por dia", chart)[0])
        if report.exercises:
            layout.addLayout(self._work())
        if report.records:
            layout.addWidget(_table("Recordes", [(f"{when:%d/%m/%Y}", title, "") for when, title in report.records]))
        layout.addWidget(self._body(open_body))

    def _go(self, day: date) -> None:
        self.see(self.report.kind, day if day < local_today() else None)

    def _arrows(self, day: date | None) -> list[QWidget]:
        report, today = self.report, local_today()
        following = beside(report.kind, report.start, 1)
        back = button("", lambda: self._go(beside(report.kind, report.start, -1)), "left", tooltip="Período anterior")
        ahead = button("", lambda: self._go(following), "right", tooltip="Período seguinte")
        ahead.setEnabled(following <= today)
        shown = day or today
        picker = QDateEdit(QDate(shown.year, shown.month, shown.day))
        picker.setCalendarPopup(True)
        picker.setDisplayFormat("dd/MM/yyyy")
        picker.setMaximumDate(QDate.currentDate())
        picker.setAccessibleName("Ir para uma data")
        picker.setMinimumWidth(135)
        picker.setKeyboardTracking(False)  # A date being typed would open other periods on the way.
        picker.dateChanged.connect(lambda chosen: self._go(chosen.toPython()))
        return [back, label(report.title, "SectionTitle", wrap=False), ahead, picker]

    def _numbers(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(12)
        titles = ("Dias treinados", "Séries", "Peso levantado", "Tempo de treino")
        pairs = zip(titles, self.report.totals.numbers, self.report.before.numbers, strict=True)
        for column, (title, (now, _what), (before, _same)) in enumerate(pairs):
            grid.addWidget(StatCard(title, now, f"antes {before}"), 0, column)
            grid.setColumnStretch(column, 1)
        return grid

    def _work(self) -> QGridLayout:
        muscles = BarList("Séries por grupo")
        muscles.set_rows([(name, count, str(count)) for name, count in self.report.muscles])
        works = self.report.exercises
        exercises = _table("Exercícios", [(item.name, item.text, "") for item in works[:SHOWN]])
        if len(works) > SHOWN:
            exercises.layout().addWidget(label(f"E mais {len(works) - SHOWN}."))
        grid = QGridLayout()
        grid.setSpacing(12)
        grid.addWidget(card("Séries por grupo", muscles, 1)[0], 0, 0)
        grid.addWidget(exercises, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return grid

    def _body(self, open_body: Callable[[], object]) -> QWidget:
        changes = self.report.body
        frame = _table("Corpo", [(item.size.title, item.value, item.gain or "primeira vez") for item in changes])
        if not changes:
            frame.layout().addWidget(label("Nenhuma medida neste período."))
        frame.layout().addLayout(row(button("Abrir avaliações", open_body, "profile"), 1))
        return frame


def week_text(report: Report) -> str:
    return ", ".join(" ".join(pair) for pair in report.totals.numbers) if report.totals.sets else "Nenhuma série nesta semana."


def _table(title: str, rows: list[tuple[str, str, str]]) -> QWidget:
    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setColumnStretch(2, 1)
    for line, (first, second, third) in enumerate(rows):
        grid.addWidget(label(first, "", wrap=False), line, 0)
        grid.addWidget(label(second, "TaskTitle", wrap=False), line, 1)
        grid.addWidget(label(third, wrap=False), line, 2)
    return card(title, grid)[0]
