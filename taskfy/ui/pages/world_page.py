from __future__ import annotations

import math
import time

import numpy as np
from PySide6.QtCore import QRectF, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.services.world_service import BY_KEY, HOUR, LAYERS, PLANE_LIFE
from taskfy.core.world import sky
from taskfy.core.world.model import Points, Snapshot
from taskfy.integrations.world.sources import AIR_HUBS
from taskfy.ui.components.form_dialog import Field, FormDialog
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    last_line,
    open_modal,
    page_layout,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.utils.outside import open_site
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.world import details, paint
from taskfy.ui.world.atlas import atlas
from taskfy.ui.world.details import ago, clock, distance, number
from taskfy.ui.world.renderer import unit
from taskfy.ui.world.view import LOOKS, GlobeView

POINT_LAYERS = [layer for layer in LAYERS if layer.key in LOOKS]
PAINTS = [("", "Sem pintura"), *((key, scale.title) for key, scale in paint.SCALES.items())]
TIMES = [("Agora", 0), ("Em 6 horas", 6), ("Em 12 horas", 12), ("Amanhã", 24), ("Em 2 dias", 48), ("Em 3 dias", 72)]
RETRY = 60
PLANE_GAP = 1.4  # Seconds between two questions to adsb.fi, which allows one a second.
BARENTSWATCH = "https://www.barentswatch.no/minside/"


class Legend(QWidget):
    """The colours of the painted map, with the values of both ends."""

    def __init__(self):
        super().__init__()
        self.scale: paint.Scale | None = None
        self.setFixedHeight(30)

    def show_scale(self, scale: paint.Scale | None) -> None:
        self.scale = scale
        self.setVisible(scale is not None)
        if scale:
            low, high = scale.stops[0][0], scale.stops[-1][0]
            self.setAccessibleName(f"{scale.title}: de {low} a {high} {scale.unit}")
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.scale:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        stops = self.scale.stops
        low, high = stops[0][0], stops[-1][0]
        colors = QLinearGradient(0, 0, self.width(), 0)
        for value, color, strength in stops:
            back = (12, 40, 62)
            mixed = [round(back[i] + (color[i] - back[i]) * strength) for i in range(3)]
            colors.setColorAt((value - low) / (high - low), QColor(*mixed))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors)
        painter.drawRoundedRect(QRectF(0, 0, self.width(), 9), 4, 4)
        painter.setPen(self.palette().color(self.foregroundRole()))
        area = QRectF(0, 11, self.width(), 18)
        painter.drawText(area, Qt.AlignmentFlag.AlignLeft, number(low, 0 if low == int(low) else 1))
        painter.drawText(area, Qt.AlignmentFlag.AlignRight, f"{number(high)} {self.scale.unit}")


class WorldPage(QWidget):
    """The globe, with live data of planes, ships, satellites, weather and the Earth."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.world = services.world_service
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self._due: dict[str, float] = {}
        self._loading: set[str] = set()
        self._shots: dict[str, Snapshot] = {}
        self._said: dict[str, str] = {}
        self._weather: dict[int, Snapshot] = {}
        self._planes = Points.build([])
        self._visited: dict[object, float] = {}
        self._next_plane = 0.0
        self._plane_problem = ""
        self._planes_heard = 0.0
        self._trails: dict[str, list[tuple[float, float]]] = {}
        self._routes: dict[str, dict | None] = {}
        self._passes: tuple[object, list] = (None, [])
        self._ground: dict | None = None  # The place that was clicked or searched.

        root = page_layout(self, "Mundo")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar cidade")
        self.search.setAccessibleName("Ir para uma cidade")
        self.search.setMaxLength(80)
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(260)
        self.search.returnPressed.connect(self._search)
        self.globe = GlobeView()
        self.globe.home = self.world.home()
        self.globe.picked.connect(self._pick)
        self.globe.ground_picked.connect(self._pick_ground)
        self.globe.failed.connect(self._no_globe)
        self.spin = QCheckBox("Girar sozinho")
        self._can_spin = self.globe.spinning
        self.spin.setChecked(self._can_spin and self.world.settings.get_bool("world.spin", True))
        self.globe.spinning = self.spin.isChecked()
        self.spin.toggled.connect(self._spin)
        self.controls = QWidget()
        controls = row(
            self.search,
            button("", self._search, "search", tooltip="Procurar a cidade"),
            1,
            self.spin,
            button("", lambda: self.globe.zoom_by(1 / 1.5), "minus", tooltip="Afastar"),
            button("", lambda: self.globe.zoom_by(1.5), "plus", tooltip="Aproximar"),
            button("", self._whole, "globe", tooltip="Ver o globo inteiro"),
        )
        controls.setContentsMargins(0, 0, 0, 0)
        self.controls.setLayout(controls)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self.globe, 1)
        left.addWidget(self.controls)

        side = QWidget()
        side.setFixedWidth(286)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        self.tabs = tab_bar([("layers", "Camadas", "list"), ("near", "Perto de mim", "home")], self._open_tab)
        column.addLayout(row(*self.tabs.values(), 1))
        self.info, self.info_layout = card()
        self.info.hide()
        self.info_lines: QGridLayout | None = None
        column.addWidget(self.info)
        self.layers_area, layers = scroll_column()
        self.near_area, self.near_layout = scroll_column()
        column.addWidget(self.layers_area, 1)
        column.addWidget(self.near_area, 1)
        self._build_layers(layers)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addLayout(left, 1)
        body.addWidget(side)
        root.addLayout(body, 1)
        self._open_tab("layers")

        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._every_second)

    def _build_layers(self, layout: QVBoxLayout) -> None:
        self.checks: dict[str, QCheckBox] = {}
        self.states: dict[str, object] = {}
        box, inside = card("No globo")
        inside.setSpacing(7)
        for layer in POINT_LAYERS:
            check = QCheckBox(layer.title)
            check.setToolTip(f"{layer.about}\nFonte: {layer.source}")
            check.setChecked(self.world.enabled(layer.key))
            check.toggled.connect(lambda on, key=layer.key: self._toggle(key, on))
            state = label("")
            state.setContentsMargins(28, 0, 0, 0)
            inside.addWidget(check)
            inside.addWidget(state)
            self.checks[layer.key], self.states[layer.key] = check, state
        layout.addWidget(box)

        box, inside = card("Tempo")
        self.wind = QCheckBox("Vento em movimento")
        self.wind.setChecked(self.world.settings.get_bool("world.wind", True))
        self.wind.toggled.connect(self._weather_chosen)
        self.paint = QComboBox()
        self.paint.setAccessibleName("Pintar o mapa com")
        for key, title in PAINTS:
            self.paint.addItem(title, key)
        self.paint.setCurrentIndex(max(0, self.paint.findData(self.world.settings.get("world.paint", ""))))
        self.paint.currentIndexChanged.connect(self._weather_chosen)
        self.when = QComboBox()
        self.when.setAccessibleName("Previsão para")
        for title, hours in TIMES:
            self.when.addItem(title, hours)
        self.when.currentIndexChanged.connect(self._weather_chosen)
        self.legend = Legend()
        self.legend.show_scale(paint.SCALES.get(self.paint.currentData()))
        self.states["weather"] = label("")
        for widget in (self.wind, self.paint, self.legend, self.when, self.states["weather"]):
            inside.addWidget(widget)
        layout.addWidget(box)
        layout.addWidget(button("Fontes e acessos", self._show_sources, "list"))
        layout.addStretch(1)

    # Life of the page

    def refresh(self) -> None:
        self.globe.home = self.world.home()
        self._follow_settings()
        self._show_near()

    def _follow_settings(self) -> None:
        """What the agent changed. All is read before, because each control saves when it changes."""
        settings = self.world.settings
        wind, paint_key = settings.get_bool("world.wind", True), settings.get("world.paint", "")
        spin = self._can_spin and settings.get_bool("world.spin", True)
        layers = {key: self.world.enabled(key) for key in self.checks}
        self.wind.setChecked(wind)
        self.paint.setCurrentIndex(max(0, self.paint.findData(paint_key)))
        self.spin.setChecked(spin)
        for key, on in layers.items():
            self.checks[key].setChecked(on)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.clock.start()
        QTimer.singleShot(0, self, self._every_second)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.clock.stop()

    def _every_second(self) -> None:
        if not self.isVisible() or self.window().isMinimized():
            return
        now = time.time()
        for layer in POINT_LAYERS:
            if layer.key != "planes" and self.checks[layer.key].isChecked() and now >= self._due.get(layer.key, 0):
                self._load(layer.key)
        if self.checks["planes"].isChecked():
            self._ask_planes(now)
        if self._needs_weather() and now >= self._due.get("weather", 0):
            self._load_weather()
        if self.paint.currentData() == "aurora" and now >= self._due.get("aurora", 0):
            self._load("aurora")
        self._show_states()
        if self.globe.selected:
            self._show_selected()
        elif not self._ground and self.info.isVisible():
            self._close_info()  # It left the globe.
        if self.near_area.isVisible() and int(now) % 10 == 0:
            self._show_near()

    def _spin(self, on: bool) -> None:
        self.globe.spinning = on
        self.world.settings.set_bool("world.spin", on)

    def _whole(self) -> None:
        self.globe.following = False
        self.globe.fly_to(self.globe.eye.longitude, max(-35, min(35, self.globe.eye.latitude)), 1.0)

    def _no_globe(self) -> None:
        self.controls.setEnabled(False)

    # Loading

    def _toggle(self, key: str, on: bool) -> None:
        self.world.enable(key, on)
        if self.globe.selected and self.globe.selected[0] == key and not on:
            self._close_info()
        if not on:
            self.globe.set_layer(key, None)
        elif key == "planes":
            self._visited.clear()
            self._put_planes(self._planes)
        elif key in self._shots:
            self.globe.set_layer(key, self._shots[key].data)
        self._every_second()

    def _load(self, key: str) -> None:
        if key in self._loading:
            return
        self._loading.add(key)

        def done(shot: Snapshot) -> None:
            self._loading.discard(key)
            self._shots[key] = shot
            self._said.pop(key, None)
            self._due[key] = time.time() + (RETRY if shot.problem else BY_KEY[key].every)
            if key == "aurora":
                self._show_paint()
            elif self.checks[key].isChecked():
                self.globe.set_layer(key, shot.data)
            self._show_states()

        def failed(error: str) -> None:
            self._loading.discard(key)
            self._said[key] = last_line(error, "Não foi possível carregar.")
            self._due[key] = time.time() + RETRY
            self._show_states()

        run_in_background(self, lambda: self.world.load(key), done, failed, self.pool)

    def _every_plane(self) -> None:
        if self.isVisible() and not self.window().isMinimized() and self.checks["planes"].isChecked():
            self._ask_planes(time.time())

    def _areas(self) -> list[tuple[object, tuple[float, float] | None, float]]:
        """Places to ask for planes: name, place, and seconds until asking again."""
        areas: list[tuple[object, tuple[float, float] | None, float]] = [("military", None, 180)]
        if home := self.world.home():
            # Rounded, so the site does not learn the exact place.
            areas.append(("home", (round(home["lon"]), round(home["lat"])), 40))
        eye = self.globe.eye
        if eye.zoom >= 2.5:
            place = (float(round(eye.longitude)), float(round(eye.latitude)))
            areas.append((place, place, 20))
        areas += [(hub, hub, 300) for hub in AIR_HUBS]
        return areas

    def _ask_planes(self, now: float) -> None:
        if "planes" in self._loading or now < self._next_plane:
            return
        eye = (self.globe.eye.longitude, self.globe.eye.latitude)
        waiting = []
        for name, place, every in self._areas():
            late = (now - self._visited.get(name, 0)) / every
            if late >= 1:
                near = float(distance(eye, *place)) if place else 0.0
                # Places never seen come first, from the nearest to what is on screen.
                waiting.append((name not in self._visited, -near if name not in self._visited else late, name, place))
        if not waiting:
            return
        _new, _late, name, place = max(waiting, key=lambda item: item[:2])
        self._visited[name] = now
        self._loading.add("planes")

        def done(found: Points) -> None:
            self._loading.discard("planes")
            self._next_plane = time.time() + PLANE_GAP
            self._plane_problem = ""
            self._planes_heard = time.time()
            self._merge_planes(found)
            QTimer.singleShot(int(PLANE_GAP * 1000) + 20, self, self._every_plane)

        def failed(error: str) -> None:
            self._loading.discard("planes")
            self._visited.pop(name, None)
            self._plane_problem = last_line(error, "Não foi possível carregar.")
            self._next_plane = time.time() + 30
            self._put_planes(self._planes)

        run_in_background(self, lambda: self.world.planes(place), done, failed, self.pool)

    def _merge_planes(self, found: Points) -> None:
        new = {raw["id"] for raw in found.raw}
        for index, raw in enumerate(found.raw):
            trail = self._trails.setdefault(raw["id"], [])
            place = (float(found.longitude[index]), float(found.latitude[index]))
            if not trail or trail[-1] != place:
                trail.append(place)
                del trail[:-80]
        old = self._planes.keep(np.array([raw["id"] not in new for raw in self._planes.raw], dtype=bool))
        self._put_planes(Points.join([found, old]))

    def _put_planes(self, points: Points) -> None:
        self._planes = points = points.keep(time.time() - points.when < PLANE_LIFE)
        if len(self._trails) > len(points) + 2000:
            here = {raw["id"] for raw in points.raw}
            self._trails = {key: trail for key, trail in self._trails.items() if key in here}
        if self.checks["planes"].isChecked():
            self.globe.set_layer("planes", points)
            if self.globe.selected and self.globe.selected[0] == "planes":
                self._draw_lines()

    # Weather

    def _needs_weather(self) -> bool:
        return (
            self.wind.isChecked()
            or self.paint.currentData() not in ("", "aurora")
            or self.near_area.isVisible()
            or self._ground is not None
        )

    def _weather_chosen(self, *_args) -> None:
        self.world.settings.set_bool("world.wind", self.wind.isChecked())
        self.world.settings.set("world.paint", self.paint.currentData())
        self.legend.show_scale(paint.SCALES.get(self.paint.currentData()))
        self._due.pop("weather", None)
        self._show_paint()
        self._every_second()

    def _load_weather(self) -> None:
        hours = self.when.currentData()
        # The place of the user always shows the weather of now.
        wanted = [hours] if hours == 0 or not (self.near_area.isVisible() or self._ground) else [hours, 0]
        if "weather" in self._loading:
            return
        self._loading.add("weather")

        def done(shots: list[Snapshot]) -> None:
            self._loading.discard("weather")
            self._weather.update(zip(wanted, shots, strict=True))
            self._said.pop("weather", None)
            problem = any(shot.problem for shot in shots)
            self._due["weather"] = time.time() + (RETRY if problem else 15 * 60)
            if self.when.currentData() not in wanted:
                self._due.pop("weather", None)
            self._show_paint()
            self._show_near()
            if self._ground:
                self._show_ground()

        def failed(error: str) -> None:
            self._loading.discard("weather")
            self._said["weather"] = last_line(error, "Não foi possível carregar.")
            self._due["weather"] = time.time() + RETRY
            self._show_states()

        run_in_background(self, lambda: [self.world.weather(item) for item in wanted], done, failed, self.pool)

    def _show_paint(self) -> None:
        kind = self.paint.currentData()
        shot = self._weather.get(self.when.currentData())
        self.globe.set_wind(shot.data if shot and self.wind.isChecked() else None)
        image = None
        if kind == "aurora":
            if "aurora" in self._shots:
                image = paint.SCALES["aurora"].image(self._shots["aurora"].data)
        elif kind and shot:
            image = paint.weather_image(shot.data, kind)
        self.globe.set_field(image)
        self.when.setEnabled(kind != "aurora" or self.wind.isChecked())
        self._show_states()

    # States

    def _show_states(self) -> None:
        for layer in POINT_LAYERS:
            state = self.states[layer.key]
            text = self._state(layer.key) if self.checks[layer.key].isChecked() else ""
            state.setVisible(bool(text))
            if state.text() != text:
                state.setText(text)
        text = ""
        if self._needs_weather() or self.paint.currentData() == "aurora":
            shots = []
            if self.paint.currentData() == "aurora":
                shots.append(("Aurora prevista para", self._shots.get("aurora"), self._said.get("aurora")))
            if self._needs_weather():
                shot = self._weather.get(self.when.currentData())
                shots.append(("Tempo previsto para", shot, self._said.get("weather")))
            for title, shot, problem in shots:
                problem = problem or (shot.problem if shot else "")
                parts = [f"{title} {clock(shot.taken)}." if shot else "" if problem else "Carregando..."]
                parts.append(f"{problem} {'Esta é a última cópia.' if shot else ''}" if problem else "")
                text += " ".join(part.strip() for part in parts if part) + "\n"
        text = text.strip()
        self.states["weather"].setVisible(bool(text))
        if self.states["weather"].text() != text:
            self.states["weather"].setText(text)

    def _state(self, key: str) -> str:
        if key == "planes":
            count = len(self._planes)
            shown = f"{number(count)} ouvidos nos últimos minutos" if count else ""
            if self._plane_problem:
                heard = f" Última resposta {ago(self._planes_heard)}." if self._planes_heard else ""
                return f"{self._plane_problem}{heard}"
            total, seen = len(AIR_HUBS), sum(hub in self._visited for hub in AIR_HUBS)
            if seen < total:
                return f"{shown or 'Procurando'}. Região {seen} de {total}"
            return shown or "Nenhum avião"
        shot, problem = self._shots.get(key), self._said.get(key, "")
        if not shot:
            return problem or "Carregando..."
        count = number(len(shot.data))
        if shot.problem or problem:
            return f"{count}, de {clock(shot.taken)}. {shot.problem or problem}"
        if key == "ships":
            return "\n".join(shot.notes)
        return f"{count}, {ago(shot.taken)}"

    # What was clicked

    def _pick(self, key: str, index: int) -> None:
        self._ground = None
        self.globe.following = False
        self.globe.select(key, index)
        self._build_info()
        self._draw_lines()
        if key == "planes":
            self._find_route()

    def _describe(self) -> tuple[str, str, list[tuple[str, str]], str]:
        """Title, kind, lines and official page of the selected thing."""
        key, _id, index = self.globe.selected
        data = self.globe.layers[key].data
        name, url = data.names[index], ""
        if key in ("satellites", "starlink"):
            kind, lines = details.satellite(data, index)
        elif key == "planes":
            kind, lines = details.plane(data, index, self._routes.get(data.raw[index]["callsign"]))
        else:
            read = {"ships": details.ship, "quakes": details.quake, "events": details.event, "launches": details.launch}
            kind, lines = read[key](data, index)
            url = data.raw[index].get("url", "")
        return name, kind, lines, url

    def _build_info(self) -> None:
        name, kind, lines, url = self._describe()
        actions = [button("Seguir", self._follow)] if self.globe.selected[0] not in ("quakes", "events", "launches") else []
        if url.startswith("https://"):
            actions.append(button("Página oficial", lambda: open_site(url), "right"))
        self._fill_info(name, kind, lines, actions)

    def _fill_info(self, name: str, kind: str, lines: list[tuple[str, str]], actions: list) -> None:
        clear_layout(self.info_layout)
        title = ElidedLabel(name, "SectionTitle")
        self.info_layout.addLayout(row(title, button("", self._close_info, "close", tooltip="Fechar")))
        self.info_kind = label(kind)
        self.info_layout.addWidget(self.info_kind)
        self.info_lines = QGridLayout()
        self.info_lines.setHorizontalSpacing(10)
        self.info_lines.setVerticalSpacing(4)
        self.info_lines.setColumnStretch(1, 1)
        self.info_layout.addLayout(self.info_lines)
        self._fill_lines(lines)
        if actions:
            self.info_layout.addLayout(row(*actions, 1))
        self.info.show()

    def _fill_lines(self, lines: list[tuple[str, str]]) -> None:
        """Change the texts in place while the same lines are shown, so the card does not blink."""
        grid = self.info_lines
        titles = [grid.itemAtPosition(at, 0).widget().text() for at in range(grid.rowCount()) if grid.itemAtPosition(at, 0)]
        if titles == [title for title, _text in lines]:
            for at, (_title, text) in enumerate(lines):
                widget = grid.itemAtPosition(at, 1).widget()
                if widget.text() != text:
                    widget.setText(text)
            return
        clear_layout(grid)
        self._fill_grid(grid, lines)

    @staticmethod
    def _fill_grid(grid: QGridLayout, lines: list[tuple[str, str]]) -> None:
        for at, (title, text) in enumerate(lines):
            grid.addWidget(label(title, wrap=False), at, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label(text, ""), at, 1, Qt.AlignmentFlag.AlignTop)

    def _show_selected(self) -> None:
        _name, kind, lines, _url = self._describe()
        self.info_kind.setText(kind)
        self._fill_lines(lines)

    def _close_info(self) -> None:
        self._ground = None
        self.info.hide()
        self.globe.clear_selection()

    def _follow(self) -> None:
        self.globe.following = not self.globe.following
        if self.globe.following:
            key, _id, index = self.globe.selected
            zoom = {"planes": 5.0, "ships": 6.0}.get(key, 1.6)
            self.globe.fly_to(*self.globe.where(key, index), max(zoom, self.globe.eye.zoom))
        self.sender().setText("Parar de seguir" if self.globe.following else "Seguir")

    def _find_route(self) -> None:
        key, _id, index = self.globe.selected
        callsign = self.globe.layers[key].data.raw[index]["callsign"]
        if not callsign or callsign in self._routes:
            return

        def done(route: dict | None) -> None:
            self._routes[callsign] = route
            if self.globe.selected and self.globe.selected[0] == "planes":
                self._show_selected()
                self._draw_lines()

        run_in_background(self, lambda: self.world.route(callsign), done, None, self.pool)

    def _draw_lines(self) -> None:
        """The way of the selected thing: orbit, route, trail or path of a storm."""
        key, _id, index = self.globe.selected
        data, parts = self.globe.layers[key].data, []
        if key in ("satellites", "starlink"):
            now, one = time.time(), data.pick(index)
            period = 2 * math.pi / float(one.motion[0])
            times = now + np.linspace(0, min(period, 86400), 240)
            path = sky.turn(one.positions(times), times) / sky.EARTH_KM
            if np.linalg.norm(path, axis=1).max() < 1.8:
                parts.append(paint.strip(path, (0.85, 0.78, 1.0, 0.85)))
        elif key == "planes":
            raw, here = data.raw[index], (float(data.longitude[index]), float(data.latitude[index]))
            if route := self._routes.get(raw["callsign"]):
                start, end = ((route[side]["lon"], route[side]["lat"]) for side in ("origin", "destination"))
                parts.append(paint.strip(paint.curve(start, here, 0.0), (1.0, 0.86, 0.42, 0.55)))
                parts.append(paint.strip(paint.curve(here, end, 0.0), (1.0, 0.86, 0.42, 0.95)))
            trail = self._trails.get(raw["id"], [])
            if len(trail) > 1:
                lon, lat = np.array(trail).T
                parts.append(paint.strip(unit(lon, lat, 1.006), (1.0, 1.0, 1.0, 0.9), fade=True))
        elif key == "events" and len(data.raw[index]["path"]) > 1:
            lon, lat = np.array(data.raw[index]["path"], dtype=float).T
            parts.append(paint.strip(unit(lon, lat, 1.004), (0.80, 0.72, 1.0, 0.95), fade=True))
        self.globe.set_lines(parts)

    def _pick_ground(self, longitude: float, latitude: float) -> None:
        country = atlas().country(longitude, latitude) or "Mar"
        near = self._place_name(country, longitude, latitude)
        area = details.spot(longitude, latitude)
        self._open_ground({"name": near, "title": country, "area": area, "lon": longitude, "lat": latitude})

    def _open_ground(self, place: dict) -> None:
        self.globe.clear_selection()
        self.globe.pin = (place["lon"], place["lat"])
        self._ground = place
        if 0 not in self._weather:
            self._due.pop("weather", None)
        self._show_ground()
        self._every_second()

    def _show_ground(self) -> None:
        place = self._ground
        lines = self._weather_lines(place["lon"], place["lat"]) + self._sun_lines(place["lon"], place["lat"])
        action = button("Usar como meu lugar", lambda: self._set_home(place), "home")
        self._fill_info(place.get("title", place["name"]), place["area"], lines, [action])

    def _place_name(self, country: str, longitude: float, latitude: float) -> str:
        world = atlas()
        first = len(world.country_names)
        near = world.label_places[first:] @ unit(longitude, latitude)
        best = int(np.argmax(near))
        return world.labels[first + best][0] if near[best] > math.cos(60 / 6371) else country

    def _weather_lines(self, longitude: float, latitude: float) -> list[tuple[str, str]]:
        shot = self._weather.get(0)
        if not shot:
            return [("Tempo", self._said.get("weather", "Carregando..."))]
        found = shot.data.at(longitude, latitude)
        clouds, rain = found["clouds"], found["rain"]
        look = "Céu limpo" if clouds < 25 else "Algumas nuvens" if clouds < 65 else "Nublado"
        if rain >= 0.1:
            look = "Chuva fraca" if rain < 2.5 else "Chuva" if rain < 10 else "Chuva forte"
            if found["temperature"] < 0.5:
                look = "Neve"
        lines = [
            ("Tempo", f"{number(found['temperature'])} °C, {look.lower()}"),
            ("Vento", f"{number(found['wind'])} km/h, do {details.compass(found['from'])}"),
        ]
        if abs(shot.taken - time.time()) > 3 * HOUR:
            lines.append(("Previsão de", clock(shot.taken)))
        return lines

    def _sun_lines(self, longitude: float, latitude: float) -> list[tuple[str, str]]:
        now = time.time()
        up = sky.sun_height(longitude, latitude, now) > -0.833
        rise, down = sky.sun_times(longitude, latitude, now)
        if rise is None and down is None:
            return [("Sol", "Não se põe hoje" if up else "Não nasce hoje")]
        events = sorted((moment, title) for moment, title in ((rise, "Nascer do sol"), (down, "Pôr do sol")) if moment)
        return [("Agora", "Dia" if up else "Noite"), *((title, clock(moment)) for moment, title in events)]

    # My place

    def _open_tab(self, key: str) -> None:
        check_tab(self.tabs, key)
        self.layers_area.setVisible(key == "layers")
        self.near_area.setVisible(key == "near")
        if key == "near":
            if 0 not in self._weather:
                self._due.pop("weather", None)
            self._show_near()

    def _set_home(self, place: dict | None) -> None:
        self.world.set_home(place)
        self.globe.home = self.world.home()
        self._passes = (None, [])
        if place:
            self._close_info()
            toast(self, f"{place['name']} é o seu lugar no globo.")
            self._open_tab("near")
        self._show_near()

    def _show_near(self) -> None:
        if not self.near_area.isVisible():
            return
        home = self.world.home()
        state = self._near_state(home) if home else None
        if state == getattr(self, "_near_shown", 0):
            return
        self._near_shown = state
        clear_layout(self.near_layout)
        if not home:
            box, inside = card("Escolha o seu lugar")
            inside.addWidget(
                label(
                    "Procure a sua cidade no campo abaixo do globo, ou clique nela no mapa. "
                    "O Taskfy mostra o tempo, o próximo voo da estação espacial, o avião e o tremor mais próximos."
                )
            )
            inside.addWidget(button("Procurar cidade", self.search.setFocus, "search", primary=True))
            self.near_layout.addWidget(box)
        else:
            for title, lines, action in state:
                box, inside = card(title)
                if lines[0][0]:
                    grid = QGridLayout()
                    grid.setHorizontalSpacing(10)
                    grid.setVerticalSpacing(4)
                    grid.setColumnStretch(1, 1)
                    self._fill_grid(grid, lines)
                    inside.addLayout(grid)
                else:
                    for _name, text in lines:
                        inside.addWidget(label(text, ""))
                if action:
                    inside.addLayout(row(button("Ver no globo", lambda a=action: self._go(*a), "globe"), 1))
                self.near_layout.addWidget(box)
            self.near_layout.addLayout(
                row(
                    button("Ir para lá", lambda: self.globe.fly_to(home["lon"], home["lat"], 5), "home"),
                    button("Esquecer", self._forget_home, "delete"),
                    1,
                )
            )
        self.near_layout.addStretch(1)

    def _forget_home(self) -> None:
        confirm(self, "Esquecer o seu lugar?", "O Taskfy deixa de mostrar o que está perto de você.", "Esquecer", lambda: self._set_home(None))

    def _near_state(self, home: dict) -> list[tuple]:
        here = (home["lon"], home["lat"])
        cards = [(home["name"], self._weather_lines(*here) + self._sun_lines(*here), None)]
        if shot := self._shots.get("satellites"):
            station = next((i for i, name in enumerate(shot.data.names) if name.startswith("ISS (ZARYA)")), None)
            if station is not None:
                key = (here, int(time.time() // 1800))
                if self._passes[0] != key:
                    self._passes = (key, sky.visible_passes(shot.data.pick(station), *here, time.time() - 600))
                passes = [item for item in self._passes[1] if item.end > time.time()]
                if passes:
                    best = passes[0]
                    text = (
                        f"Surge a {details.compass(best.comes_from)} e some a {details.compass(best.goes_to)}, "
                        f"até {round(best.height)}° de altura. Parece uma estrela forte que anda. O céu precisa estar limpo."
                    )
                    lines = [("", f"{clock(best.start)}, por {max(1, round((best.end - best.start) / 60))} min"), ("", text)]
                else:
                    lines = [("", "Não passa à vista nos próximos 5 dias.")]
                cards.append(("Estação espacial no céu", lines, ("satellites", int(shot.data.numbers[station]))))
        if len(self._planes) and self.checks["planes"].isChecked():
            flying = self._planes.keep(np.array([not raw["ground"] for raw in self._planes.raw], dtype=bool))
            if len(flying):
                away = distance(here, flying.longitude, flying.latitude)
                index = int(np.argmin(away))
                if away[index] < 460:
                    raw = flying.raw[index]
                    side = details.compass(details.direction(here, (flying.longitude[index], flying.latitude[index])))
                    text = f"{flying.names[index]}, a {number(away[index])} km, a {side}"
                    cards.append(("Avião mais próximo", [("", text), ("", raw["model"])], ("planes", raw["id"])))
        if (shot := self._shots.get("quakes")) and len(shot.data):
            points = shot.data
            away = distance(here, points.longitude, points.latitude)
            index = int(np.argmin(away))
            text = f"{points.names[index]}, a {number(away[index])} km, {ago(points.when[index])}"
            cards.append(("Tremor mais próximo", [("", text)], ("quakes", points.raw[index]["id"])))
        if (shot := self._shots.get("launches")) and len(shot.data):
            raws = shot.data.raw
            index = min(range(len(raws)), key=lambda item: raws[item]["launch"])
            lines = [("", shot.data.names[index]), ("", f"{clock(raws[index]['launch'])}")]
            cards.append(("Próximo foguete", lines, ("launches", raws[index]["id"])))
        return cards

    def _go(self, key: str, name: object) -> None:
        shown = self.globe.layers.get(key)
        index = shown.find(name) if shown else None
        if index is None:
            toast(self, "Ligue esta camada para ver no globo.")
            return
        self._pick(key, index)
        self.globe.fly_to(*self.globe.where(key, index), {"planes": 6.0, "quakes": 3.0, "launches": 3.0}.get(key, 1.4))

    def _search(self) -> None:
        name = self.search.text().strip()
        if not name:
            self.search.setFocus()
            return

        def done(found: list[dict]) -> None:
            if not found:
                toast(self, "Nenhuma cidade com esse nome.")
                return
            place = found[0]
            self.globe.following = False
            self._open_ground(place)
            self.globe.fly_to(place["lon"], place["lat"], 6)

        def failed(error: str) -> None:
            toast(self, last_line(error, "Não foi possível procurar."))

        run_in_background(self, lambda: self.world.find_places(name), done, failed, self.pool)

    # Sources

    def _show_sources(self) -> None:
        dialog = QWidget()
        dialog.setObjectName("InlineModal")
        dialog.setFixedWidth(560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(8)
        layout.addWidget(label("Fontes e acessos", "DialogTitle"))
        layout.addWidget(label("Tudo vem de fontes gratuitas, para uso pessoal. Nenhuma pede cadastro, menos a da Noruega."))
        area, links = scroll_column()
        links.setSpacing(2)
        area.setFixedHeight(250)
        extra = [
            ("Rota dos voos", "adsbdb (dados de David Taylor e Jim Mason)", "https://www.adsbdb.com"),
            ("Busca de cidades", "Open-Meteo (CC BY 4.0)", "https://open-meteo.com"),
            ("Mapa", "Natural Earth (domínio público)", "https://www.naturalearthdata.com"),
        ]
        for title, source, url in [(layer.title, layer.source, layer.url) for layer in LAYERS if layer.key != "starlink"] + extra:
            link = button("", lambda url=url: QDesktopServices.openUrl(QUrl(url)), "right", tooltip=f"Abrir {source}")
            links.addLayout(row(ElidedLabel(f"{title}: {source}", ""), link))
        layout.addWidget(area)
        layout.addWidget(label("Navios da Noruega", "SectionTitle"))
        if self.world.has_norway():
            layout.addWidget(label("O acesso da BarentsWatch está guardado neste computador."))
            norway = button("Remover acesso", lambda: (self.world.remove_norway(), overlay.close(), self._ships_again()), "delete")
        else:
            layout.addWidget(
                label("Opcional e gratuito: crie uma conta e um cliente de API do tipo AIS na página da BarentsWatch, e cole aqui.")
            )
            norway = button("Colar acesso", lambda: (overlay.close(), self._ask_norway()), "edit")
        site = button("Abrir BarentsWatch", lambda: QDesktopServices.openUrl(QUrl(BARENTSWATCH)), "right")
        close = button("Fechar", lambda: overlay.close(), primary=True)
        layout.addLayout(row(norway, site, 1, close))
        overlay = open_modal(self, dialog)

    def _ask_norway(self) -> None:
        fields = [Field("id", "Client ID", hint="seu@email.com:nome-do-cliente"), Field("secret", "Client secret", kind="secret")]
        dialog = FormDialog("Navios da Noruega", fields, "Testar e guardar")
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)

        def submit() -> None:
            values = dialog.values()
            dialog.setEnabled(False)

            def done(_result: object) -> None:
                overlay.close()
                toast(self, "Acesso guardado. Os navios da Noruega aparecem em instantes.")
                self._ships_again()

            def failed(error: str) -> None:
                dialog.setEnabled(True)
                dialog.notice.show_message(last_line(error, "O acesso não foi aceito."), timeout_ms=0)

            run_in_background(dialog, lambda: self.world.set_norway(values["id"], values["secret"]), done, failed, self.pool)

        dialog.submitted.connect(submit)

    def _ships_again(self) -> None:
        self._due.pop("ships", None)
        self._every_second()
