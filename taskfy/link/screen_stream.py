"""The screen of this computer for one device that watches it. Only what changed leaves, as small JPEG pieces.

The device asks for the next image after it has the last one. A slow network then gets fewer images, never old ones.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from taskfy.core.errors import TaskfyError
from taskfy.integrations.system import screen

logger = logging.getLogger(__name__)
# The longest side in pixels and the quality of the JPEG.
KINDS = {"fast": (960, 50), "even": (1280, 70), "sharp": (2560, 82)}
SECOND_LOOK = 92  # What stays still is sent once more, clean enough to read small letters.
QUIET_SECONDS = 0.6
MOST_WAIT = 1.0
SHORTEST = 1 / 30
IDLE_SECONDS = 1.5  # Nobody asked for an image. The computer rests.


class ScreenStream:
    def __init__(self):
        self._lock = threading.Condition()
        self._wanted = (0, "even")
        self._made: tuple[int, str] | None = None
        self._image: np.ndarray | None = None
        self._pending = np.zeros((0, 0), bool)
        self._rough = np.zeros((0, 0), bool)
        self._changed_at = 0.0
        self._cursor: list[float] | None = None
        self._cursor_sent: list[float] | None = None
        self._note = self._note_sent = ""
        self._number = 0
        self._asked = time.monotonic()
        self._closed = False
        self._screens: list[screen.Monitor] = screen.monitors()
        if not self._screens:
            raise TaskfyError("Não foi possível ver a tela deste computador.")
        self._thread = threading.Thread(target=self._run, name="taskfy-tela", daemon=True)
        self._thread.start()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._lock.notify_all()

    def screens(self) -> list[dict]:
        return [{"width": one.width, "height": one.height} for one in self._screens]

    def monitor(self, index: int) -> screen.Monitor:
        screens = self._screens
        return screens[index if 0 <= index < len(screens) else 0]

    def next(self, index: int, kind: str, seen: int, wait: float = MOST_WAIT) -> bytes:
        """The changes since the image `seen`. Without one, or after a missed answer, the whole screen."""
        kind = kind if kind in KINDS else "even"
        with self._lock:
            index = index if 0 <= index < len(self._screens) else 0
            self._wanted, self._asked = (index, kind), time.monotonic()
            self._lock.notify_all()
            if seen != self._number or not seen:
                self._pending[:] = True
                self._cursor_sent, self._note_sent = None, ""
            until = time.monotonic() + wait
            while not self._closed and not self._ready():
                left = until - time.monotonic()
                if left <= 0:
                    break
                self._lock.wait(min(left, 0.2))
            clean = False
            tiles = np.zeros((0, 0), bool)
            image = self._image if self._made == (index, kind) and not self._closed else None
            if image is not None:
                if self._pending.any():
                    tiles = self._pending.copy()
                    self._rough |= tiles
                elif self._calm():
                    tiles, clean = self._rough.copy(), True
                    self._rough[:] = False
                self._pending[:] = False
            self._number += 1
            self._cursor_sent, self._note_sent = self._cursor, self._note
            header = {
                "number": self._number,
                "screen": index,
                "screens": self.screens(),
                "cursor": self._cursor,
                "note": self._note,
                "width": 0,
                "height": 0,
                "parts": [],
            }
        pieces: list[bytes] = []
        if image is not None:
            height, width = image.shape[:2]
            header |= {"width": width, "height": height}
            if tiles.any():
                quality = SECOND_LOOK if clean else KINDS[kind][1]
                for x, y, wide, high in screen.areas(tiles, width, height):
                    piece = _jpeg(image[y : y + high, x : x + wide], quality)
                    header["parts"].append([x, y, wide, high, len(piece)])
                    pieces.append(piece)
        return screen.pack(header, pieces)

    def _calm(self) -> bool:
        return bool(self._rough.any()) and time.monotonic() - self._changed_at > QUIET_SECONDS

    def _ready(self) -> bool:
        if self._note != self._note_sent:
            return True
        if self._made != self._wanted or self._image is None:
            return False
        return bool(self._pending.any()) or self._cursor != self._cursor_sent or self._calm()

    # The thread that looks at the screen

    def _run(self) -> None:
        grabber: screen.Grabber | None = None
        looked = 0.0
        try:
            while True:
                began = time.monotonic()
                with self._lock:
                    while not self._closed and time.monotonic() - self._asked > IDLE_SECONDS:
                        self._lock.wait(1)
                    if self._closed:
                        return
                    index, kind = self._wanted
                if began - looked > 1:
                    looked = began
                    self._look_around()
                monitor = self.monitor(index)
                if grabber is None or grabber.monitor != monitor:
                    if grabber:
                        grabber.close()
                    grabber = screen.Grabber(monitor)
                self._take(grabber, index, kind)
                time.sleep(max(0.002, SHORTEST - (time.monotonic() - began)))
        except Exception:
            logger.exception("Falha ao ver a tela")
            with self._lock:
                self._note = "failed"
                self._lock.notify_all()
        finally:
            if grabber:
                grabber.close()

    def _look_around(self) -> None:
        """What changes rarely: the monitors, and a window that Windows keeps out of reach."""
        screens = screen.monitors()
        administrator = screen.front_is_administrator()
        screen.stay_awake()
        with self._lock:
            if screens:
                self._screens = screens
            if self._note in ("", "administrator"):
                self._note = "administrator" if administrator else ""

    def _take(self, grabber, index: int, kind: str) -> None:
        import cv2  # 50 MB that only this and the camera need.

        locked = screen.out_of_reach()
        raw = None if locked else grabber.grab()
        with self._lock:
            if locked or self._note == "locked":
                self._note = "locked" if locked else ""
                self._lock.notify_all()
        if raw is None:
            time.sleep(0.2)
            return
        height, width = raw.shape[:2]
        scale = min(1.0, KINDS[kind][0] / max(width, height))
        if scale < 1:
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            image = cv2.resize(raw, size, interpolation=cv2.INTER_AREA)
        else:
            image = raw.copy()
        image = np.ascontiguousarray(image)
        spot, area = screen.cursor(), grabber.monitor
        inside = spot and area.x <= spot[0] < area.x + area.width and area.y <= spot[1] < area.y + area.height
        cursor = [round((spot[0] - area.x) / area.width, 5), round((spot[1] - area.y) / area.height, 5)] if inside else None
        before = self._image
        same = self._made == (index, kind) and before is not None and before.shape == image.shape
        if same:
            tiles = screen.changed_tiles(before, image)
        else:
            rows, columns = -(-image.shape[0] // screen.TILE), -(-image.shape[1] // screen.TILE)
            tiles = np.ones((rows, columns), bool)
        with self._lock:
            if not same:
                self._pending, self._rough = tiles, np.zeros_like(tiles)
            else:
                self._pending |= tiles
            if tiles.any():
                self._changed_at = time.monotonic()
            self._image, self._made, self._cursor = image, (index, kind), cursor
            if self._ready():
                self._lock.notify_all()


def _jpeg(image: np.ndarray, quality: int) -> bytes:
    import cv2

    done, data = cv2.imencode(".jpg", image[..., :3], [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not done:
        raise TaskfyError("Não foi possível enviar a imagem da tela.")
    return data.tobytes()
