from __future__ import annotations

import matplotlib.patheffects as path_effects
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget


class BarChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: dict[str, int | float] = {}
        self.figure = Figure(figsize=(5, 2.3), dpi=100)
        self.figure.patch.set_alpha(0)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumWidth(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)
        self.setMinimumHeight(190)
        self._draw()

    def set_data(self, data: dict[str, int | float]) -> None:
        self.data = data
        self._draw()

    def _draw(self) -> None:
        colors = self._theme_colors()
        self.figure.clear()
        axes = self.figure.add_subplot(111)
        axes.set_facecolor(colors["surface"])
        for spine in axes.spines.values():
            spine.set_color("#050407")
            spine.set_linewidth(3)

        if not self.data:
            axes.text(
                0.5,
                0.5,
                "Sem dados",
                ha="center",
                va="center",
                color=colors["text"],
                fontsize=12,
                fontweight="bold",
                transform=axes.transAxes,
            )
            axes.set_xticks([])
            axes.set_yticks([])
            self.canvas.draw_idle()
            return

        values = list(self.data.items())[:8]
        labels = [label[:10] for label, _value in values]
        heights = [float(value) for _label, value in values]
        bar_colors = ["#FF79A8", "#FFC170", "#55D48B", "#7FD7FF", "#D7A4FF", "#FF8F70"]
        bars = axes.bar(
            labels,
            heights,
            color=[bar_colors[index % len(bar_colors)] for index in range(len(values))],
            edgecolor="#050407",
            linewidth=3,
        )
        for bar in bars:
            bar.set_path_effects(
                [
                    path_effects.SimplePatchShadow(offset=(4, -4), shadow_rgbFace="#050407", alpha=1),
                    path_effects.Normal(),
                ]
            )

        axes.tick_params(colors=colors["text"], width=3)
        axes.grid(axis="y", color=colors["grid"], linewidth=1.2, alpha=0.65)
        axes.set_axisbelow(True)
        axes.margins(x=0.08)
        self.figure.tight_layout(pad=1.2)
        self.canvas.draw_idle()

    def _theme_colors(self) -> dict[str, str]:
        stylesheet = QApplication.instance().styleSheet() if QApplication.instance() else ""
        if "#FFF8E7" in stylesheet:
            return {"surface": "#FFFDF2", "text": "#181218", "grid": "#B88CA0"}
        return {"surface": "#2A2233", "text": "#FFF7EC", "grid": "#4E3F4B"}
