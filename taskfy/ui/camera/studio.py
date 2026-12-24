"""Turns a camera picture into the picture on the screen: background, costume and filter."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

import cv2
import numpy as np
from PySide6.QtGui import QImage, QPainter

from taskfy.ui.camera import drawings, scenes
from taskfy.ui.camera.effects import FILTERS, blurred, place_on
from taskfy.ui.camera.vision import FaceTracker, PersonMask, Pose

BACKGROUNDS = {
    "none": "Fundo real",
    "blur": "Desfocado",
    **{key: name for key, (name, _paint) in scenes.SCENES.items()},
    "own": "Sua imagem",
}
# How many pictures an avatar stays in place when the face is lost, for example behind a hand.
PATIENCE = 12


@dataclass(frozen=True)
class Look:
    """What the person chose."""

    filter: str = "none"
    background: str = "none"
    costume: str = "none"
    only_avatar: bool = False  # Hides the person and shows the avatar over the background.
    mirrored: bool = True
    own_background: QImage | None = None

    @property
    def hides_person(self) -> bool:
        return self.only_avatar and self.costume in drawings.AVATARS


def to_array(image: QImage) -> np.ndarray:
    """BGR copy of an image."""
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    raw = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)
    return cv2.cvtColor(raw[:, : image.width()], cv2.COLOR_BGRA2BGR)


def to_image(picture: np.ndarray) -> QImage:
    height, width = picture.shape[:2]
    raw = cv2.cvtColor(picture, cv2.COLOR_BGR2BGRA)
    return QImage(raw.data, width, height, width * 4, QImage.Format.Format_RGB32).copy()


class Studio:
    """Keeps the models and what was seen in the last pictures. Use it from one thread at a time."""

    def __init__(self) -> None:
        self._face: FaceTracker | None = None
        self._person: PersonMask | None = None
        self._background: tuple[tuple, np.ndarray] | None = None
        self._pose: Pose | None = None
        self._missed = 0
        self._pool = ThreadPoolExecutor(1, "taskfy-face")

    def reset(self) -> None:
        self._pose = None
        if self._face:
            self._face.reset()
        if self._person:
            self._person.reset()

    def render(self, image: QImage, look: Look) -> tuple[QImage, bool]:
        """The finished picture, and whether a face was found when the look needs one."""
        picture = to_array(image)
        if look.mirrored:
            picture = cv2.flip(picture, 1)
        dressed = look.costume != "none"
        # Both searches take most of the time, and OpenCV lets them run together.
        searching = self._pool.submit(self._find_pose, picture) if dressed else None
        behind = self._behind(picture, look)
        if look.hides_person:
            picture = behind
        elif behind is not None:
            picture = place_on(picture, self._find_person(picture), behind)
        pose = searching.result() if searching else None
        change = FILTERS[look.filter][1]
        result = None
        if pose:
            result = to_image(picture)
            painter = QPainter(result)
            drawings.draw(painter, look.costume, pose)
            painter.end()
            if change:
                picture = to_array(result)
        if change:
            picture, result = change(picture), None
        return result or to_image(picture), pose is not None or not dressed

    def _find_pose(self, picture: np.ndarray) -> Pose | None:
        self._face = self._face or FaceTracker()
        if pose := self._face.find(picture):
            self._pose, self._missed = pose, 0
        else:
            self._missed += 1
            if self._missed > PATIENCE:
                self._pose = None
        return self._pose

    def _find_person(self, picture: np.ndarray) -> np.ndarray:
        self._person = self._person or PersonMask()
        return self._person.find(picture)

    def _behind(self, picture: np.ndarray, look: Look) -> np.ndarray | None:
        """What goes behind the person, or None to keep the real background."""
        name = look.background
        if name == "own" and look.own_background is None:
            name = "none"
        if look.hides_person and name in {"none", "blur"}:
            name = "stage"
        if name == "none":
            return None
        if name == "blur":
            return blurred(picture)
        height, width = picture.shape[:2]
        return self._scene(name, width, height, look.own_background)

    def _scene(self, name: str, width: int, height: int, own: QImage | None) -> np.ndarray:
        key = (name, width, height, own.cacheKey() if name == "own" else 0)
        if self._background is None or self._background[0] != key:
            image = scenes.cover(own, width, height) if name == "own" else scenes.scene(name, width, height)
            self._background = key, to_array(image)
        return self._background[1]


THUMBNAIL = (192, 128)


def thumbnails() -> dict[str, QImage]:
    """A drawn example of every choice, so the camera does not have to be on to choose."""
    width, height = THUMBNAIL
    pose = Pose(x=width / 2, y=height * 0.48, size=height * 0.42)
    avatar = replace(pose, y=height * 0.52, size=height * 0.35)

    def paint(background: str | None, *, person: bool = True, costume: str = "none") -> QImage:
        image = scenes.scene(background or "stage", width, height)
        if background is None:
            image.fill(0xFFB9C4D6)
        painter = QPainter(image)
        if person:
            drawings.plain_face(painter, pose)
        drawings.draw(painter, costume, pose if person else avatar)
        painter.end()
        return image

    found = {}
    for key, (_name, change) in FILTERS.items():
        sample = paint("beach")
        found[f"filter:{key}"] = to_image(change(to_array(sample))) if change else sample
    for key in BACKGROUNDS:
        if key in scenes.SCENES:
            found[f"background:{key}"] = paint(key)
    found["background:none"] = paint(None)
    found["costume:none"] = paint(None)
    sample = to_array(scenes.scene("forest", width, height))
    canvas = to_image(blurred(blurred(sample)))
    painter = QPainter(canvas)
    drawings.plain_face(painter, pose)
    painter.end()
    found["background:blur"] = canvas
    for key in drawings.COSTUMES:
        found[f"costume:{key}"] = paint(None, person=key in drawings.MASKS, costume=key)
    return found
