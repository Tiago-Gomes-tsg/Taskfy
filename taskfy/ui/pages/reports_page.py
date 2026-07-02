from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from taskfy.ui.components.chart_widgets import BarChartWidget


class ReportsPage(QWidget):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.category_chart = BarChartWidget()
        self.priority_chart = BarChartWidget()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Relatórios")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        root.addWidget(self.summary)
        root.addWidget(QLabel("Tarefas por categoria"))
        root.addWidget(self.category_chart)
        root.addWidget(QLabel("Tarefas por prioridade"))
        root.addWidget(self.priority_chart)
        root.addStretch(1)

    def refresh(self) -> None:
        data = self.services.analytics_service.dashboard()
        self.summary.setText(
            f"Total: {data['total']} | Concluídas: {data['done']} | "
            f"Atrasadas: {data['overdue']} | Conclusão: {data['completion_rate']}%"
        )
        self.category_chart.set_data(data["by_category"])
        self.priority_chart.set_data(data["by_priority"])
