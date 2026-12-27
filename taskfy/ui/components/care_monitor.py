from __future__ import annotations

from collections import deque
from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QSpinBox, QVBoxLayout, QWidget

from taskfy.core.time_utils import format_duration
from taskfy.integrations.system import monitor
from taskfy.integrations.system.monitor import DetailedMonitor, Sample
from taskfy.integrations.system.places import size_text
from taskfy.ui.components.care_parts import VALUE, Tree
from taskfy.ui.components.chart_widgets import LineChart
from taskfy.ui.components.widgets import (
    button,
    card,
    clear_layout,
    confirm,
    label,
    last_line,
    refills,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.themes import theme
from taskfy.ui.utils.worker import run_in_background

EVERY_MS = 2000
KEPT = 60  # Two minutes.
SORTS = {1: "cpu", 2: "memory", 3: "disk"}


class Trace(QWidget):
    """The last two minutes of one or two numbers. The second is a dashed line."""

    def __init__(self, name: str, most: float = 0.0):
        super().__init__()
        self.most = most  # 0 fits the largest number on screen.
        self.series: tuple[deque[float], ...] = (deque(maxlen=KEPT), deque(maxlen=KEPT))
        self.setAccessibleName(name)
        self.setMinimumHeight(54)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def add(self, *values: float) -> None:
        for one, value in zip(self.series, values, strict=False):
            one.append(value)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 3, -1, -2)
        painter.setPen(QColor(theme.color("line")))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        top = self.most or max((max(one) for one in self.series if one), default=0) or 1
        step = area.width() / (KEPT - 1)
        for place, one in enumerate(self.series):
            if len(one) < 2:
                continue
            left = area.right() - step * (len(one) - 1)
            points = [QPointF(left + step * index, area.bottom() - area.height() * min(1.0, value / top)) for index, value in enumerate(one)]
            color = QColor(theme.color("secondary" if place else "primary"))
            if not place:
                path = QPainterPath(QPointF(left, area.bottom()))
                for point in points:
                    path.lineTo(point)
                path.lineTo(area.bottomRight())
                shade = QColor(color)
                shade.setAlpha(45)
                painter.fillPath(path, shade)
            painter.setPen(QPen(color, 2, Qt.PenStyle.DashLine if place else Qt.PenStyle.SolidLine))
            painter.drawPolyline(points)


class Cores(QWidget):
    """A small bar for each part of the processor."""

    def __init__(self):
        super().__init__()
        self.values: list[float] = []
        self.setFixedHeight(20)

    def show_values(self, values: list[float]) -> None:
        self.values = values
        self.setAccessibleName("Uso de cada núcleo: " + ", ".join(f"{value:.0f}%" for value in values))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.values:
            return
        painter = QPainter(self)
        width = self.width() / len(self.values)
        for place, value in enumerate(self.values):
            area = QRectF(place * width + 1, 0, max(2.0, width - 2), self.height())
            painter.fillRect(area, QColor(theme.color("surface_3")))
            area.setTop(self.height() * (1 - value / 100))
            painter.fillRect(area, QColor(theme.color("primary")))


class MonitorPanel(QWidget):
    def __init__(self, service):
        super().__init__()
        self.service = service
        self.sample: Sample | None = None
        self.sort = "cpu"
        self._reading = False
        self._monitor: DetailedMonitor | None = None
        area, column = scroll_column()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(area)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.values, self.traces, self.cards = {}, {}, {}
        self.cores = Cores()
        for place, (key, title, most) in enumerate((
            ("cpu", "Processador", 100), ("memory", "Memória", 100), ("graphics", "Placa de vídeo", 100),
            ("disk", "Discos", 0), ("network", "Rede", 0), ("battery", "Bateria", 100),
        )):  # fmt: skip
            self.values[key], self.traces[key] = label("...", "", wrap=False), Trace(title, most)
            items = [self.values[key], self.traces[key]] + ([self.cores] if key == "cpu" else [])
            self.cards[key] = card(title, *items, 1)[0]
            grid.addWidget(self.cards[key], place // 3, place % 3)
        for place in range(3):
            grid.setColumnStretch(place, 1)
        column.addLayout(grid)

        self.end_button = button("Encerrar programa", self.ask_end, "close", danger=True)
        self.end_button.setEnabled(False)
        self.programs = Tree("Programas abertos", (("Programa", 0), ("Processador", 110), ("Memória", 100), ("Disco por segundo", 150)))
        self.programs.setRootIsDecorated(False)
        self.programs.setMinimumHeight(290)
        self.programs.header().setSectionsClickable(True)
        self.programs.header().sectionClicked.connect(self._sort_by)
        self.programs.currentItemChanged.connect(lambda *_: self.end_button.setEnabled(self.programs.currentItem() is not None))
        head = row(label("Programas", "SectionTitle", wrap=False), label("Clique no título de uma coluna para ordenar.", wrap=False), 1, self.end_button)
        column.addLayout(head)
        column.addWidget(self.programs)

        column.addWidget(label("Espaço livre dos discos", "SectionTitle"))
        self.warn = QSpinBox()
        self.warn.setRange(0, 2000)
        self.warn.setSuffix(" GB")
        self.warn.setSpecialValueText("Não avisar")
        self.warn.setAccessibleName("Avisar quando o espaço livre for menor que")
        self.warn.setValue(service.warn_limit())
        self.warn.editingFinished.connect(lambda: self.service.set_warn_limit(self.warn.value()))
        column.addLayout(row(label("O Taskfy anota uma vez por dia, enquanto está aberto. Avisar quando sobrar menos de", wrap=False), self.warn, 1))
        holder = QWidget()
        self.disks = QHBoxLayout(holder)
        self.disks.setContentsMargins(0, 0, 0, 0)
        self.disks.setSpacing(12)
        column.addWidget(holder)
        column.addStretch(1)

        self.timer = QTimer(self)
        self.timer.setInterval(EVERY_MS)
        self.timer.timeout.connect(self.read)

    def refresh(self) -> None:
        def look() -> list[dict]:
            self.service.watch()
            return self.service.volumes()

        run_in_background(self, look, self._show_disks)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.timer.start()
        self.read()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.timer.stop()

    def read(self) -> None:
        if self._reading:
            return
        self._reading = True

        def work() -> Sample:
            self._monitor = self._monitor or DetailedMonitor()
            return self._monitor.read()

        def done(sample: Sample) -> None:
            self._reading = False
            self.show_sample(sample)

        def failed(_error: str) -> None:
            self._reading = False

        run_in_background(self, work, done, failed)

    def show_sample(self, now: Sample) -> None:
        self.sample = now
        clock = f", {now.clock / 1000:.1f} GHz".replace(".", ",") if now.clock else ""
        texts = {
            "cpu": f"{now.cpu:.0f}%{clock}",
            "memory": f"{now.memory:.0f}%, {size_text(now.memory_used)} de {size_text(now.memory_total)}",
            "graphics": "Sem leitura" if now.graphics is None else f"{now.graphics:.0f}%",
            "disk": f"Lê {size_text(now.read)}/s, grava {size_text(now.written)}/s",
            "network": f"Baixa {size_text(now.received)}/s, envia {size_text(now.sent)}/s",
        }
        self.traces["cpu"].add(now.cpu)
        self.traces["memory"].add(now.memory)
        self.traces["graphics"].add(now.graphics or 0)
        self.traces["disk"].add(now.read, now.written)
        self.traces["network"].add(now.received, now.sent)
        self.cores.show_values(now.cores)
        self.cards["battery"].setVisible(now.battery is not None)
        if now.battery:
            percent, plugged, left = now.battery
            more = ", na tomada" if plugged else f", mais {format_duration(left)}" if 0 < left < 7 * 86400 else ""
            texts["battery"] = f"{percent}%{more}"
            self.traces["battery"].add(percent)
        for key, text in texts.items():
            self.values[key].setText(text)
        self._show_programs()

    def _sort_by(self, column: int) -> None:
        self.sort = SORTS.get(column, "name")
        self._show_programs()

    def _show_programs(self) -> None:
        if not self.sample:
            return
        found = sorted(self.sample.programs, key=lambda one: one.name.casefold())
        if self.sort != "name":
            found.sort(key=lambda one: -getattr(one, self.sort))
        chosen = self._chosen()
        tree = self.programs
        # The same lines every time, so that the list does not jump while it is being read.
        while tree.topLevelItemCount() > len(found):
            tree.takeTopLevelItem(tree.topLevelItemCount() - 1)
        while tree.topLevelItemCount() < len(found):
            tree.line(None, ["", "", "", ""], mark=False)
        for place, one in enumerate(found):
            line = tree.topLevelItem(place)
            count = f" ({one.windows})" if one.windows > 1 else ""
            texts = (
                one.name.removesuffix(".exe") + count, f"{one.cpu:.1f}%".replace(".", ","), size_text(one.memory),
                f"{size_text(one.disk)}/s" if one.disk >= 1 else "",
            )  # fmt: skip
            for column, text in enumerate(texts):
                if line.text(column) != text:
                    line.setText(column, text)
            line.setToolTip(0, "")
            line.setData(0, VALUE, one.name)
        if chosen:  # It follows the program, not the line.
            tree.setCurrentItem(next((line for line in tree.groups() if line.data(0, VALUE) == chosen), None))

    def _chosen(self) -> str:
        line = self.programs.currentItem()
        return line.data(0, VALUE) if line else ""

    def ask_end(self) -> None:
        if name := self._chosen():
            text = "O que não foi salvo nele se perde. Se ele responde, feche pela própria janela."
            confirm(self, f"Encerrar {name}?", text, "Encerrar", lambda: self.end(name))

    def end(self, name: str) -> None:
        run_in_background(
            self,
            lambda: monitor.end_program(name),
            lambda count: toast(self, f"{name} foi encerrado." if count else f"{name} já estava fechado."),
            lambda error: toast(self, last_line(error, "Não foi possível encerrar.")),
        )

    @refills(lambda self: self.disks)
    def _show_disks(self, volumes: list[dict]) -> None:
        clear_layout(self.disks)
        history = self.service.history()
        for item in volumes:
            chart = LineChart(f"Espaço livre em {item['name']} por dia")
            days = history.get(item["name"], [])[-30:]
            chart.set_rows([(f"{date.fromisoformat(day):%d/%m}", free / 1024**3, size_text(free)) for day, free in days])
            change = self.service.change(item["name"])
            text = f"{size_text(item['free'])} livres de {size_text(item['total'])}"
            if change:
                text += f". Em 7 dias: {'ganhou' if change > 0 else 'perdeu'} {size_text(abs(change))}"
            self.disks.addWidget(card(f"Disco {item['name']}", label(text, ""), chart)[0], 1)
