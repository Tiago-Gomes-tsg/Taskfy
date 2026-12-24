"""Draws the globe with the graphics chip, outside of the window, and gives back a picture.

An OpenGL widget would make Windows compose the whole Taskfy window through the graphics chip, on every
page. A picture costs one copy for each frame and leaves the rest of the program as it was.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import (
    QImage,
    QMatrix4x4,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
    QVector2D,
    QVector3D,
    QVector4D,
)
from PySide6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLFramebufferObject,
    QOpenGLFramebufferObjectFormat,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLTexture,
    QOpenGLVertexArrayObject,
)

from taskfy.ui.holo.ascii import STEPS, ramp_sheet

DISTANCE = 3.4  # From the eye to the centre, in radii of the Earth.
FLOAT, LINES, STRIP, POINTS = 0x1406, 0x0001, 0x0005, 0x0000
BLEND, POINT_SIZE, ALPHA, ONE_MINUS_ALPHA, ONE = 0x0BE2, 0x8642, 0x0302, 0x0303, 1

HEAD = "#version 330 core\n"
CAMERA = """
uniform mat4 view; uniform vec2 size; uniform float focal; uniform float now;
const float D = 3.4;
vec4 place(vec3 v) { return vec4(v.xy * focal * 2.0 / size, 0.0, D - v.z); }
float seen(vec3 v) {
    vec3 d = v - vec3(0.0, 0.0, D);
    float a = dot(d, d), b = D * d.z, c = b * b - a * (D * D - 1.0);
    return (c > 0.0 && (-b - sqrt(c)) / a < 0.9995) ? 0.0 : 1.0;
}
"""
BODY_VERTEX = """
void main() { gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0 - 1.0, 0.0, 1.0); }
"""
BODY = f"const float STEPS = {STEPS}.0;" + """
uniform mat4 view; uniform vec2 size; uniform float focal; uniform float now; uniform float radius;
uniform vec3 sun; uniform float paint; uniform float spacing;
uniform sampler2D land; uniform sampler2D field; uniform sampler2D lights;
uniform sampler2D glyphs; uniform vec2 cell; uniform vec3 GLOW; uniform float mono;
out vec4 color;
const float D = 3.4, PI = 3.14159265;
vec2 spot;  // The pixel, or the middle of its character in the hologram theme.
vec3 tint(vec3 c) { return mix(c, GLOW * max(c.r, max(c.g, c.b)), mono); }
void show(vec3 c) {
    if (mono > 0.5) {
        float light = clamp(max(c.r, max(c.g, c.b)) * 1.15, 0.0, 0.999);
        vec2 inside = fract(gl_FragCoord.xy / cell);
        float mark = textureLod(glyphs, vec2((floor(light * STEPS) + inside.x) / STEPS, 1.0 - inside.y), 0.0).r;
        c = vec3(0.043, 0.027, 0.067) + c * (0.10 + 1.25 * mark);
    }
    color = vec4(c, 1.0);
}
float noise(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
    spot = mix(gl_FragCoord.xy, (floor(gl_FragCoord.xy / cell) + 0.5) * cell, mono);
    vec2 p = (spot - size * 0.5) / focal;
    vec3 d = vec3(p, -1.0);
    float a = dot(d, d), c = D * D - a * (D * D - 1.0);
    float r = length(p) * focal / radius;
    vec3 back = mix(vec3(0.012, 0.027, 0.055), vec3(0.018, 0.05, 0.092), exp(-r * 0.9));
    float star = noise(floor(gl_FragCoord.xy / mix(vec2(3.0), cell, mono)));
    back += step(0.9985, star) * vec3(0.5, 0.65, 0.8) * (0.35 + 0.3 * sin(now * 0.8 + star * 9000.0));
    vec3 halo = GLOW * (0.42 * exp(-(max(r, 1.0) - 1.0) * 14.0) + 0.10 * exp(-(max(r, 1.0) - 1.0) * 3.5));
    back = tint(back);
    if (c <= 0.0) { show(back + halo); return; }

    vec3 v = vec3(0.0, 0.0, D) + d * ((D - sqrt(c)) / a);
    vec3 w = transpose(mat3(view)) * v;
    float facing = max(dot(v, -normalize(d)), 0.0);
    float lat = degrees(asin(clamp(w.z, -1.0, 1.0))), lon = degrees(atan(w.y, w.x));
    float pixel = degrees(1.0 / radius) / max(facing, 0.12);
    float day = smoothstep(-0.13, 0.10, dot(w, sun));
    vec2 uv = vec2(lon / 360.0 + 0.5, 0.5 - lat / 180.0);

    vec3 base = mix(vec3(0.010, 0.028, 0.062), vec3(0.018, 0.105, 0.175), day);
    float ground = textureLod(land, uv, 0.0).r;
    base += ground * mix(vec3(0.006, 0.030, 0.055), vec3(0.018, 0.115, 0.150), day);
    base = tint(base) + mono * ground * GLOW * mix(0.27, 0.50, day);
    vec4 value = textureLod(field, uv, 0.0);
    float amount = value.a * paint;
    base = mix(base, value.rgb * mix(0.74, 1.0, day), amount);

    float row = (floor(lat / spacing) + 0.5) * spacing;
    float count = max(1.0, floor(360.0 * cos(radians(row)) / spacing));
    float column = (floor((lon / 360.0 + 0.5) * count) + 0.5) / count - 0.5;
    vec2 off = vec2((lon - column * 360.0) * cos(radians(lat)), lat - row);
    float dot_ = 1.0 - smoothstep(spacing * 0.30 - pixel, spacing * 0.30 + pixel, length(off));
    dot_ *= step(0.5, textureLod(land, vec2(column + 0.5, 0.5 - row / 180.0), 0.0).r);
    base += (1.0 - mono) * dot_ * mix(vec3(0.05, 0.22, 0.36), vec3(0.16, 0.62, 0.76), day) * mix(0.85, 0.30, amount);

    vec2 grid = abs(fract(vec2(lon, lat) / 15.0 - 0.5) - 0.5) * 15.0 * vec2(cos(radians(lat)), 1.0);
    base += GLOW * 0.10 * (1.0 - smoothstep(0.0, pixel * 1.6, min(grid.x, grid.y))) * step(abs(lat), 82.0);
    base += vec3(1.0, 0.70, 0.32) * textureLod(lights, uv, 0.0).r * (1.0 - day) * 0.95 * min(1.0, 700.0 / radius) * (1.0 - amount * 0.7);

    float sweep = fract(now * 0.045) * 3.0 - 1.5;
    base += GLOW * 0.05 * exp(-pow((v.y - sweep) * 9.0, 2.0));
    base += GLOW * 0.75 * pow(1.0 - facing, 3.2);
    float edge = smoothstep(1.0 - 1.5 / radius, 1.0, r);
    show(mix(base, back + halo, edge));
}
"""
LINE_VERTEX = """
layout(location = 0) in vec3 position; layout(location = 1) in vec4 tint;
uniform vec4 shade; uniform float far_side; uniform float own;
out vec4 ink;
void main() {
    vec3 v = mat3(view) * position;
    gl_Position = place(v);
    ink = mix(shade, tint, own);
    ink.a *= mix(far_side, 1.0, seen(v));
}
"""
INK = """
in vec4 ink; out vec4 color;
void main() { if (ink.a < 0.004) discard; color = ink; }
"""
WIND_VERTEX = """
layout(location = 0) in vec3 position; layout(location = 1) in vec3 trail;
out vec3 flow; out float front;
void main() {
    vec3 v = mat3(view) * position;
    gl_Position = place(v); flow = trail; front = seen(v);
}
"""
WIND = """
in vec3 flow; in float front; out vec4 color; uniform float now; uniform float strength;
void main() {
    float behind = fract(now * 0.16 + flow.y) * 1.5 - flow.x;
    if (front < 0.5 || behind < 0.0) discard;
    float alpha = exp(-behind * 5.0) * strength;
    vec3 calm = vec3(0.45, 0.80, 0.95), strong = vec3(1.0, 0.95, 0.65), storm = vec3(1.0, 0.45, 0.35);
    vec3 tint = flow.z < 14.0 ? mix(calm, strong, flow.z / 14.0) : mix(strong, storm, min((flow.z - 14.0) / 14.0, 1.0));
    color = vec4(tint, alpha * mix(0.45, 1.0, min(flow.z / 10.0, 1.0)));
}
"""
POINT_VERTEX = """
layout(location = 0) in vec3 position; layout(location = 1) in vec3 motion;
layout(location = 2) in vec4 tint; layout(location = 3) in vec2 look;
uniform float since; uniform float grow;
flat out vec2 turn; flat out float shape; flat out float pixels; out vec4 ink;
void main() {
    float far = length(position);
    vec3 w = normalize(position + motion * since) * far;
    vec3 v = mat3(view) * w;
    gl_Position = place(v);
    vec4 ahead = place(mat3(view) * (w + normalize(motion + vec3(1e-9)) * 0.01));
    vec2 way = (ahead.xy / ahead.w - gl_Position.xy / gl_Position.w) * size;
    turn = length(way) > 1e-4 ? normalize(way) : vec2(0.0, 1.0);
    shape = look.y; ink = tint;
    if (seen(v) < 0.5) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); }
    pixels = look.x * grow; gl_PointSize = pixels;
}
"""
POINT = """
flat in vec2 turn; flat in float shape; flat in float pixels; in vec4 ink; out vec4 color; uniform float now;
void main() {
    vec2 c = gl_PointCoord * 2.0 - 1.0; c.y = -c.y;
    float soft = 2.2 / pixels, a = 0.0, r = length(c);
    vec2 q = vec2(c.x * turn.y - c.y * turn.x, dot(c, turn));  // q.y points to where it goes.
    if (shape < 0.5) {  // Glowing dot
        a = (1.0 - smoothstep(0.34 - soft, 0.34 + soft, r)) + 0.35 * exp(-r * r * 5.0);
    } else if (shape < 1.5) {  // Plane
        float body = max(abs(q.x) - 0.12, abs(q.y) - 0.88);
        float wing = max(abs(q.y + 0.10 + abs(q.x) * 0.55) - 0.17, abs(q.x) - 0.88);
        float tail = max(abs(q.y + 0.70 + abs(q.x) * 0.5) - 0.11, abs(q.x) - 0.36);
        a = 1.0 - smoothstep(-soft * 0.5, soft * 0.5, min(body, min(wing, tail)));
    } else if (shape < 2.5) {  // Quake: rings that grow
        float wave = fract(now * 0.45);
        a = (1.0 - smoothstep(soft, soft * 2.0, abs(r - wave * 0.9))) * (1.0 - wave);
        a = max(a, 1.0 - smoothstep(0.20 - soft, 0.20 + soft, r));
    } else if (shape < 3.5) {  // Satellite: diamond
        float d = abs(c.x) + abs(c.y);
        a = 1.0 - smoothstep(0.55 - soft, 0.55 + soft, d);
        a = max(a, 0.8 * (1.0 - smoothstep(soft, soft * 2.0, abs(d - 0.86))));
    } else if (shape < 4.5) {  // Ship: hull
        float side = abs(q.x) - 0.34 * clamp((0.92 - q.y) * 1.6, 0.0, 1.0);
        a = 1.0 - smoothstep(-soft * 0.5, soft * 0.5, max(side, -0.85 - q.y));
    } else if (shape < 5.5) {  // Event: triangle
        a = 1.0 - smoothstep(-soft * 0.5, soft * 0.5, max(abs(c.x) * 0.88 + c.y * 0.5 - 0.42, -c.y - 0.62));
    } else {  // Rocket: square with a ring
        float s = max(abs(c.x), abs(c.y));
        a = max(1.0 - smoothstep(0.30 - soft, 0.30 + soft, s), 1.0 - smoothstep(soft, soft * 2.0, abs(s - 0.78)));
    }
    if (a < 0.01) discard;
    color = vec4(ink.rgb, ink.a * min(a, 1.0));
}
"""


class NoGraphicsError(Exception):
    """This computer cannot draw the globe."""


@dataclass
class Eye:
    """Where the globe is seen from. `zoom` 1 shows it whole."""

    longitude: float = -52.0
    latitude: float = -12.0
    zoom: float = 1.0

    def matrix(self) -> np.ndarray:
        """Rows: the directions to the right, up, and to the eye."""
        lon, lat = np.radians(self.longitude), np.radians(self.latitude)
        return np.array(
            [
                [-np.sin(lon), np.cos(lon), 0.0],
                [-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)],
                [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)],
            ]
        )

    def radius(self, width: float, height: float) -> float:
        return 0.43 * min(width, height) * self.zoom

    def project(self, points: np.ndarray, width: float, height: float) -> tuple[np.ndarray, np.ndarray]:
        """Place on the picture of points of the globe, and which of them are on the side that shows."""
        v = points @ self.matrix().T
        focal = self.radius(width, height) * np.sqrt(DISTANCE**2 - 1)
        depth = DISTANCE - v[:, 2]
        flat = np.stack([width / 2 + v[:, 0] * focal / depth, height / 2 - v[:, 1] * focal / depth], axis=1)
        ray = v - np.array([0.0, 0.0, DISTANCE])
        a, b = np.sum(ray * ray, axis=1), DISTANCE * ray[:, 2]
        c = b * b - a * (DISTANCE**2 - 1)
        hidden = (c > 0) & ((-b - np.sqrt(np.maximum(c, 0))) / a < 0.9995)
        return flat, ~hidden

    def ground(self, x: float, y: float, width: float, height: float) -> tuple[float, float] | None:
        """Longitude and latitude under a point of the picture."""
        focal = self.radius(width, height) * np.sqrt(DISTANCE**2 - 1)
        ray = np.array([(x - width / 2) / focal, (height / 2 - y) / focal, -1.0])
        a = ray @ ray
        c = DISTANCE**2 - a * (DISTANCE**2 - 1)
        if c <= 0:
            return None
        w = self.matrix().T @ (np.array([0.0, 0.0, DISTANCE]) + ray * (DISTANCE - np.sqrt(c)) / a)
        return float(np.degrees(np.arctan2(w[1], w[0]))), float(np.degrees(np.arcsin(np.clip(w[2], -1, 1))))


def unit(longitude, latitude, radius=1.0) -> np.ndarray:
    lon, lat = np.radians(longitude), np.radians(latitude)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=-1) * np.asarray(
        radius
    )[..., None]


@dataclass
class Batch:
    """Numbers kept in the graphics chip."""

    array: QOpenGLVertexArrayObject
    buffer: QOpenGLBuffer
    count: int = 0
    born: float = 0.0


@dataclass
class Scene:
    """What changes from one frame to the next."""

    now: float
    sun: np.ndarray
    paint: float = 0.0
    wind: bool = False
    layers: list[str] = field(default_factory=list)
    borders: bool = True
    ink: tuple[float, float, float] | None = None  # The colour of the hologram theme, which draws with characters.
    cell: tuple[int, int] = (1, 1)


class Renderer:
    def __init__(self, land: QImage, lights: QImage, coast: np.ndarray, borders: np.ndarray):
        wanted = QSurfaceFormat()
        wanted.setVersion(3, 3)
        wanted.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        self.context = QOpenGLContext()
        self.context.setFormat(wanted)
        self.surface = QOffscreenSurface()
        self.surface.setFormat(wanted)
        self.surface.create()
        if not self.context.create() or not self._enter() or self.context.format().version() < (3, 3):
            raise NoGraphicsError
        self.gl = self.context.functions()
        self.name = str(self.gl.glGetString(0x1F01) or "")
        self._targets: list[QOpenGLFramebufferObject] = []
        self._waiting: Eye | None = None
        self._batches: dict[str, Batch] = {}
        self._textures: dict[str, QOpenGLTexture] = {}
        self._empty = QOpenGLVertexArrayObject()
        self._empty.create()
        self._body = self._program(BODY_VERTEX, BODY)
        self._line = self._program(CAMERA + LINE_VERTEX, INK)
        self._wind = self._program(CAMERA + WIND_VERTEX, WIND)
        self._point = self._program(CAMERA + POINT_VERTEX, POINT)
        self._texture("land", land)
        self._texture("lights", lights)
        blank = QImage(1, 1, QImage.Format.Format_RGBA8888)
        blank.fill(0)
        self._texture("field", blank)
        self._texture("glyphs", blank)
        self._glyphs_for: tuple[int, int] | None = None
        self._upload("coast", coast, (3,))
        self._upload("borders", borders, (3,))
        self._leave()

    def _enter(self) -> bool:
        return self.context.makeCurrent(self.surface)

    def _leave(self) -> None:
        self.context.doneCurrent()

    def _program(self, vertex: str, fragment: str) -> QOpenGLShaderProgram:
        program = QOpenGLShaderProgram()
        kinds = QOpenGLShader.ShaderTypeBit
        if not (
            program.addShaderFromSourceCode(kinds.Vertex, HEAD + vertex)
            and program.addShaderFromSourceCode(kinds.Fragment, HEAD + fragment)
            and program.link()
        ):
            raise NoGraphicsError(program.log())
        return program

    def _texture(self, name: str, image: QImage) -> None:
        if old := self._textures.pop(name, None):
            old.destroy()
        texture = QOpenGLTexture(image, QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
        texture.setMinMagFilters(QOpenGLTexture.Filter.Linear, QOpenGLTexture.Filter.Linear)
        texture.setWrapMode(QOpenGLTexture.CoordinateDirection.DirectionS, QOpenGLTexture.WrapMode.Repeat)
        texture.setWrapMode(QOpenGLTexture.CoordinateDirection.DirectionT, QOpenGLTexture.WrapMode.ClampToEdge)
        self._textures[name] = texture

    def _upload(self, name: str, numbers: np.ndarray, parts: tuple[int, ...], born: float = 0.0) -> None:
        """Send rows of numbers. `parts` tells how many of them go to each input of the shader."""
        numbers = np.ascontiguousarray(numbers, np.float32)
        batch = self._batches.get(name)
        if batch is None:
            array = QOpenGLVertexArrayObject()
            array.create()
            buffer = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            buffer.create()
            batch = self._batches[name] = Batch(array, buffer)
            array.bind()
            buffer.bind()
            offset, stride = 0, sum(parts) * 4
            for index, width in enumerate(parts):
                self._point.enableAttributeArray(index)
                self._point.setAttributeBuffer(index, FLOAT, offset, width, stride)
                offset += width * 4
            array.release()
        batch.buffer.bind()
        batch.buffer.allocate(numbers.tobytes(), numbers.nbytes)
        batch.buffer.release()
        batch.count, batch.born = len(numbers), born

    def set_points(self, name: str, numbers: np.ndarray, born: float) -> None:
        """Rows of place (3), motion each second (3), colour (4), size in pixels and shape."""
        self._enter()
        self._upload(f"points-{name}", numbers, (3, 3, 4, 2), born)
        self._leave()

    def set_lines(self, numbers: np.ndarray) -> None:
        """Pairs of rows of place (3) and colour (4): orbits, routes and trails."""
        self._enter()
        self._upload("lines", numbers, (3, 4))
        self._leave()

    def set_wind(self, numbers: np.ndarray) -> None:
        self._enter()
        self._upload("wind", numbers, (3, 3))
        self._leave()

    def set_field(self, image: QImage) -> None:
        self._enter()
        self._texture("field", image)
        self._leave()

    def draw(self, size: QSize, eye: Eye, scene: Scene) -> tuple[QImage, Eye] | None:
        """Start a frame, and give back the one before it with the place it was seen from.

        Copying a frame that has just started would stop the whole interface until the chip ends it.
        """
        self._enter()
        if not self._targets or self._targets[0].size() != size:
            shape = QOpenGLFramebufferObjectFormat()
            shape.setSamples(4)
            shape.setInternalTextureFormat(0x8058)
            self._targets = [QOpenGLFramebufferObject(size, shape) for _ in range(2)]
            self._waiting = None
        ready = (self._targets[0].toImage(), self._waiting) if self._waiting else None
        self._targets.reverse()
        self._waiting = replace(eye)
        gl, width, height = self.gl, size.width(), size.height()
        self._targets[0].bind()
        gl.glViewport(0, 0, width, height)
        gl.glDisable(BLEND)
        gl.glEnable(POINT_SIZE)
        radius = eye.radius(width, height)
        matrix = np.eye(4)
        matrix[:3, :3] = eye.matrix()
        view = QMatrix4x4(*(float(value) for value in matrix.flat))

        def use(program: QOpenGLShaderProgram) -> None:
            program.bind()
            program.setUniformValue("view", view)
            program.setUniformValue("size", QVector2D(width, height))
            program.setUniformValue1f("focal", float(radius * np.sqrt(DISTANCE**2 - 1)))
            program.setUniformValue1f("now", scene.now % 3600)

        use(self._body)
        self._body.setUniformValue1f("radius", radius)
        self._body.setUniformValue("sun", QVector3D(*(float(value) for value in scene.sun)))
        self._body.setUniformValue1f("paint", scene.paint)
        # The dots keep about the same distance on the screen at any zoom.
        spacing = 1.5
        while spacing > 0.3 and np.radians(spacing) * radius > 14:
            spacing /= 2
        self._body.setUniformValue1f("spacing", spacing)
        if scene.ink and scene.cell != self._glyphs_for:
            self._glyphs_for = scene.cell
            self._texture("glyphs", ramp_sheet(scene.cell))
        glow = scene.ink or (0.22, 0.78, 1.0)
        self._body.setUniformValue("GLOW", QVector3D(*glow))
        self._body.setUniformValue("cell", QVector2D(*scene.cell))
        self._body.setUniformValue1f("mono", 1.0 if scene.ink else 0.0)
        for index, name in enumerate(("land", "field", "lights", "glyphs")):
            self._textures[name].bind(index)
            self._body.setUniformValue1i(name, index)
        self._empty.bind()
        gl.glDrawArrays(STRIP, 0, 4)
        self._empty.release()

        gl.glEnable(BLEND)
        gl.glBlendFuncSeparate(ALPHA, ONE_MINUS_ALPHA, ONE, ONE_MINUS_ALPHA)  # The picture stays opaque.
        use(self._line)
        self._line.setUniformValue1f("own", 0.0)
        self._line.setUniformValue1f("far_side", 0.10 if eye.zoom < 2 else 0.0)
        self._line.setUniformValue("shade", QVector4D(*(glow if scene.ink else (0.35, 0.90, 1.0)), 0.62))
        self._draw("coast", LINES)
        if scene.borders:
            self._line.setUniformValue1f("far_side", 0.0)
            self._line.setUniformValue("shade", QVector4D(*(glow if scene.ink else (0.35, 0.80, 1.0)), 0.24 if eye.zoom < 2 else 0.42))
            self._draw("borders", LINES)
        if scene.wind:
            use(self._wind)
            self._wind.setUniformValue1f("strength", 0.75)
            self._draw("wind", LINES)
        use(self._line)
        self._line.setUniformValue1f("own", 1.0)
        self._line.setUniformValue1f("far_side", 0.18)
        self._draw("lines", LINES)
        use(self._point)
        self._point.setUniformValue1f("grow", float(min(1.6, max(0.75, 0.85 * eye.zoom**0.3))))
        for name in scene.layers:
            if batch := self._batches.get(f"points-{name}"):
                self._point.setUniformValue1f("since", scene.now - batch.born)
                self._draw(f"points-{name}", POINTS)
        self._point.release()
        self._targets[0].release()
        gl.glFlush()
        self._leave()
        return ready

    def _draw(self, name: str, mode: int) -> None:
        batch = self._batches.get(name)
        if batch and batch.count:
            batch.array.bind()
            self.gl.glDrawArrays(mode, 0, batch.count)
            batch.array.release()

    def close(self) -> None:
        """Give the memory of the graphics chip back."""
        if self._enter():
            for texture in self._textures.values():
                texture.destroy()
            for batch in self._batches.values():
                batch.buffer.destroy()
                batch.array.destroy()
            self._empty.destroy()
            self._targets = []
            self._leave()
        self._textures, self._batches = {}, {}
        self.surface.destroy()
