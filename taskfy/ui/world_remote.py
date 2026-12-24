"""Live data of the globe for the phones of the group: what is too heavy for them to fetch and read alone.

It is public data and no choice of the user goes with it, so no permission is asked beyond being in the group.
"""

from __future__ import annotations

import base64

from taskfy.core.errors import ValidationError

STEP = 2  # Degrees between the values that are sent. The sources have one.
HOURS = (0, 6, 12, 24, 48, 72)


class WorldAnswers:
    def __init__(self, services):
        self.world = services.world_service
        for name, handler in (
            ("satelites", self._satellites),
            ("navios", self._ships),
            ("tempo", self._weather),
            ("aurora", self._aurora),
        ):
            services.link.routes.add("GET", f"/mundo/{name}", handler)

    def _satellites(self, _request) -> dict:
        shot = self.world.load("satellites")
        orbits = shot.data
        fields = (
            orbits.numbers, orbits.epoch, orbits.motion, orbits.eccentricity, orbits.inclination,
            orbits.node, orbits.perigee, orbits.anomaly, orbits.drag,
        )  # fmt: skip
        rows = zip(orbits.names, *(field.tolist() for field in fields), strict=True)
        return {"taken": shot.taken, "problem": shot.problem, "rows": [list(row) for row in rows]}

    def _ships(self, _request) -> dict:
        shot = self.world.load("ships")
        points = shot.data
        columns = (
            points.longitude.round(4), points.latitude.round(4), points.speed.round(1),
            points.heading.round(), points.when.round(), points.kind,
        )  # fmt: skip
        rows = zip(points.names, *(column.tolist() for column in columns), points.raw, strict=True)
        return {"taken": shot.taken, "problem": shot.problem, "rows": [list(row) for row in rows]}

    def _weather(self, request) -> dict:
        import numpy as np

        hours = request.query.get("horas", "0")
        if hours not in map(str, HOURS):
            raise ValidationError("Pedido inválido: horas.")
        shot = self.world.weather(int(hours))
        weather = shot.data

        def small(grid, scale: float, kind: type) -> str:
            limits = np.iinfo(kind)
            values = np.nan_to_num(grid[::STEP, ::STEP] * scale).round().clip(limits.min, limits.max)
            return base64.b64encode(values.astype(kind).tobytes()).decode("ascii")

        return {
            "taken": shot.taken,
            "problem": shot.problem,
            "temperature": small(weather.temperature, 1, np.int8),
            "rain": small(weather.rain, 10, np.uint8),
            "clouds": small(weather.clouds, 1, np.uint8),
            "east": small(weather.east, 2, np.int8),
            "north": small(weather.north, 2, np.int8),
        }

    def _aurora(self, _request) -> dict:
        import numpy as np

        shot = self.world.load("aurora")
        grid = np.asarray(shot.data)[::STEP, ::STEP].clip(0, 255).astype(np.uint8)
        return {
            "taken": shot.taken,
            "problem": shot.problem,
            "aurora": base64.b64encode(grid.tobytes()).decode("ascii"),
        }
