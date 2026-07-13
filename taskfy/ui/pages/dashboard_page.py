from __future__ import annotations

from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from taskfy.ui.components.chart_widgets import BarChartWidget
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.effects import apply_cartoon_shadow


class DashboardPage(QWidget):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.cards: dict[str, StatCard] = {}
        self.category_chart = BarChartWidget()
        self.priority_chart = BarChartWidget()
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(14)

        grid = QGridLayout()
        grid.setSpacing(12)
        for index, key_title in enumerate(
            [
                ("total", "Total"),
                ("pending", "Pendentes"),
                ("in_progress", "Em andamento"),
                ("done", "Concluídas"),
                ("overdue", "Atrasadas"),
                ("today", "Hoje"),
                ("focus_today_seconds", "Foco hoje"),
                ("completion_rate", "Conclusão"),
                ("level", "Nivel"),
                ("xp", "XP"),
                ("streak", "Streak"),
                ("due_flashcards", "Flashcards"),
                ("top_category", "Categoria ativa"),
                ("top_priority", "Prioridade dominante"),
            ]
        ):
            key, label = key_title
            card = StatCard(label, "0")
            self.cards[key] = card
            grid.addWidget(card, index // 5, index % 5)
        layout.addLayout(grid)

        charts = QGridLayout()
        charts.setSpacing(12)
        charts.addWidget(self._chart_panel("Tarefas por categoria", self.category_chart), 0, 0)
        charts.addWidget(self._chart_panel("Tarefas por prioridade", self.priority_chart), 0, 1)
        layout.addLayout(charts)
        layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _chart_panel(self, title: str, chart: QWidget) -> QWidget:
        panel = QFrame()
        panel.setObjectName("Card")
        apply_cartoon_shadow(panel, offset=5)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 14)
        label = QLabel(title)
        label.setStyleSheet("font-weight: 700; font-size: 15px; background: transparent;")
        layout.addWidget(label)
        layout.addWidget(chart)
        return panel

    def refresh(self) -> None:
        data = self.services.analytics_service.dashboard()
        gamification = self.services.gamification_service.snapshot()
        streaks = gamification.get("streaks", {})
        current_streak = max(streaks.values()) if streaks else 0
        values = {
            "total": (str(data["total"]), "tarefas registradas"),
            "pending": (str(data["pending"]), "a fazer"),
            "in_progress": (str(data["in_progress"]), "em execução"),
            "done": (str(data["done"]), "finalizadas"),
            "overdue": (str(data["overdue"]), "fora do prazo"),
            "today": (str(data["today"]), "com prazo hoje"),
            "focus_today_seconds": (f"{round(data['focus_today_seconds'] / 3600, 1)} h", "registradas hoje"),
            "completion_rate": (f"{data['completion_rate']}%", "taxa de conclusão"),
            "level": (str(gamification["level"]), f"{gamification['xp_into_level']}/100 XP"),
            "xp": (str(gamification["xp"]), "pontos locais"),
            "streak": (f"{current_streak}d", "melhor sequência ativa"),
            "due_flashcards": (str(gamification["due_cards"]), "para revisar"),
            "top_category": (self._short(data["top_category"]), "mais usada"),
            "top_priority": (self._short(data["top_priority"]), "mais comum"),
        }
        for key, (value, subtitle) in values.items():
            self.cards[key].set_values(value, subtitle)
        self.category_chart.set_data(data["by_category"])
        self.priority_chart.set_data(data["by_priority"])

    def _short(self, value: str, limit: int = 18) -> str:
        return value if len(value) <= limit else f"{value[: limit - 1]}…"

