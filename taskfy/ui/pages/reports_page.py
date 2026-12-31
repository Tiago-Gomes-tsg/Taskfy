from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from taskfy.core.time_utils import format_duration, last_days, local_day
from taskfy.ui.components.chart_widgets import BarList, DayBars
from taskfy.ui.components.gym_report_view import week_text
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import (
    button,
    card,
    clear_layout,
    label,
    page_layout,
    row,
    scroll_column,
)
from taskfy.ui.icons.icon_loader import icon


class ReportsPage(QWidget):
    gym_requested = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        root = page_layout(self, "Relatórios")
        scroll, content = scroll_column()
        content.setSpacing(12)
        root.addWidget(scroll, 1)

        self.cards = {
            "done": StatCard("Concluídas"),
            "open": StatCard("Em aberto"),
            "overdue": StatCard("Atrasadas"),
            "focus": StatCard("Foco em 14 dias"),
            "level": StatCard("Nível"),
        }
        stats = QGridLayout()
        stats.setSpacing(12)
        for column, stat in enumerate(self.cards.values()):
            stats.addWidget(stat, 0, column)
            stats.setColumnStretch(column, 1)
        content.addLayout(stats)

        self.done_chart = DayBars("Tarefas concluídas por dia")
        self.focus_chart = DayBars("Tempo de foco por dia")
        self.category_chart = BarList("Tarefas por categoria")
        self.priority_chart = BarList("Tarefas por prioridade")
        charts = QGridLayout()
        charts.setSpacing(12)
        for index, (title, chart) in enumerate(
            [
                ("Tarefas concluídas por dia", self.done_chart),
                ("Tempo de foco por dia", self.focus_chart),
                ("Tarefas por categoria", self.category_chart),
                ("Tarefas por prioridade", self.priority_chart),
            ]
        ):
            charts.addWidget(card(title, chart, 1)[0], index // 2, index % 2)
            charts.setColumnStretch(index % 2, 1)
        content.addLayout(charts)

        self.gym = label("", "", wrap=False)
        content.addWidget(card("Academia nesta semana", row(self.gym, 1, button("Relatório da academia e do corpo", self.gym_requested.emit, "dumbbell")))[0])

        self.achievements_title = label("", "SectionTitle")
        self.achievements = QGridLayout()
        self.achievements.setSpacing(8)
        frame, _layout = card("", self.achievements_title, self.achievements)
        content.addWidget(frame)
        content.addStretch(1)

    def refresh(self) -> None:
        data = self.services.analytics_service.dashboard()
        progress = self.services.gamification_service.snapshot()
        focus = {row["day"]: row["seconds"] for row in data["focus_by_day"]}
        days = last_days(14)
        focus_rows = [
            (f"{day:%d/%m}", focus.get(day.isoformat(), 0), format_duration(focus.get(day.isoformat(), 0)))
            for day in days
        ]
        still_open = data["total"] - data["done"] - self._archived_open()
        self.cards["done"].set_values(str(data["done"]), f"{data['completion_rate']:g}% de todas as tarefas")
        self.cards["open"].set_values(str(max(0, still_open)), f"{data['in_progress']} em andamento")
        self.cards["overdue"].set_values(str(data["overdue"]), "com prazo vencido")
        self.cards["focus"].set_values(format_duration(sum(row[1] for row in focus_rows)), "em sessões terminadas")
        self.cards["level"].set_values(
            str(progress["level"]), f"{progress['xp_into_level']} de 100 XP para o próximo"
        )
        self.done_chart.set_rows([(f"{day:%d/%m}", count, str(count)) for day, count in data["done_by_day"]])
        self.focus_chart.set_rows(focus_rows)
        self.category_chart.set_rows(_ranking(data["by_category"]))
        self.priority_chart.set_rows(_ranking(data["by_priority"]))

        self.gym.setText(week_text(self.services.gym_report.report("week")))

        items = sorted(progress["achievements"], key=lambda item: not item["unlocked"])
        unlocked = sum(item["unlocked"] for item in items)
        self.achievements_title.setText(f"Conquistas  {unlocked} de {len(items)}")
        clear_layout(self.achievements)
        for index, item in enumerate(items):
            mark = QLabel()
            mark.setPixmap(icon("star_full" if item["unlocked"] else "star", "text" if item["unlocked"] else "muted").pixmap(16, 16))
            mark.setAccessibleName("Conquistada" if item["unlocked"] else "Ainda não conquistada")
            line = QWidget()
            layout = row(mark, label(item["title"], "" if item["unlocked"] else "Muted"))
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setStretch(1, 1)
            line.setLayout(layout)
            self.achievements.addWidget(line, index // 4, index % 4)
            self.achievements.setColumnStretch(index % 4, 1)

    def _archived_open(self) -> int:
        """Archived tasks that were never completed are neither done nor open."""
        archived = self.services.task_service.list_tasks(status="archived")
        return sum(1 for task in archived if not local_day(task.completed_at))


def _ranking(counts: dict[str, int], limit: int = 8) -> list[tuple[str, float, str]]:
    ordered = sorted(counts.items(), key=lambda item: -item[1])
    if len(ordered) > limit:
        ordered = [*ordered[: limit - 1], ("Outras", sum(count for _name, count in ordered[limit - 1 :]))]
    return [(name, count, str(count)) for name, count in ordered]
