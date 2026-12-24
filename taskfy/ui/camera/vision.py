"""Finds the face and the person in a camera picture. Runs on this computer and identifies nobody."""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, sin

import cv2
import numpy as np

from taskfy.app.config import project_root

MODELS = project_root() / "taskfy" / "resources" / "models"
DETECTOR_SIDE = 128
LANDMARK_SIDE = 256
SEGMENT_SIZE = (256, 144)
MIN_SCORE = 0.5
# The crop around the face is this much larger than the face, as the landmark model expects.
CROP = 1.5

# Points of the MediaPipe face mesh. "Left" is the left side of the picture.
LEFT_EYE, RIGHT_EYE = (33, 133, 159, 145), (362, 263, 386, 374)  # two corners, top, bottom
LEFT_SIDE, RIGHT_SIDE, FOREHEAD, CHIN, NOSE = 234, 454, 10, 152, 1
LIP_TOP, LIP_BOTTOM, MOUTH_LEFT, MOUTH_RIGHT = 13, 14, 61, 291


@dataclass(frozen=True)
class Pose:
    """Where the face is and what it is doing.

    `x`, `y` (between the eyes) and `size` (face width) are pixels. The other positions use the face
    as a ruler: 1 is the width of the face, and y grows towards the chin.
    """

    x: float = 0
    y: float = 0
    size: float = 1
    angle: float = 0  # degrees, clockwise
    turn: float = 0  # -1 looks to the left of the picture, 1 to the right
    left_eye: tuple[float, float] = (-0.23, 0)
    right_eye: tuple[float, float] = (0.23, 0)
    left_open: float = 1
    right_open: float = 1
    nose: tuple[float, float] = (0, 0.34)
    mouth: tuple[float, float] = (0, 0.58)
    mouth_width: float = 0.38
    mouth_open: float = 0
    smile: float = 0.4
    chin: float = 0.9
    forehead: float = -0.42


def _unit(value: float, low: float, high: float) -> float:
    return float(min(1, max(0, (value - low) / (high - low))))


def pose_from(points: np.ndarray) -> Pose:
    """Describe the face from the mesh points, given in pixels."""

    def distance(a: int, b: int) -> float:
        return float(np.linalg.norm(points[a] - points[b]))

    left, right = points[list(LEFT_EYE[:2])].mean(0), points[list(RIGHT_EYE[:2])].mean(0)
    center = (left + right) / 2
    # A face turned sideways looks narrow, but keeps its height.
    size = max(distance(LEFT_SIDE, RIGHT_SIDE), 0.77 * distance(FOREHEAD, CHIN), 1.0)
    angle = atan2(right[1] - left[1], right[0] - left[0])
    turned = np.array([[cos(angle), -sin(angle)], [sin(angle), cos(angle)]])
    local = (points - center) @ turned / size

    def opening(eye: tuple[int, ...]) -> float:
        return _unit(distance(eye[2], eye[3]) / max(1.0, distance(eye[0], eye[1])), 0.12, 0.27)

    def place(point: np.ndarray) -> tuple[float, float]:
        return float(point[0]), float(point[1])

    middle = (local[LEFT_SIDE, 0] + local[RIGHT_SIDE, 0]) / 2
    width = distance(MOUTH_LEFT, MOUTH_RIGHT) / size
    return Pose(
        x=float(center[0]),
        y=float(center[1]),
        size=size,
        angle=degrees(angle),
        turn=float(np.clip((local[NOSE, 0] - middle) / 0.35, -1, 1)),
        left_eye=place(local[list(LEFT_EYE[:2])].mean(0)),
        right_eye=place(local[list(RIGHT_EYE[:2])].mean(0)),
        left_open=opening(LEFT_EYE),
        right_open=opening(RIGHT_EYE),
        nose=place(local[NOSE]),
        mouth=place(local[[MOUTH_LEFT, MOUTH_RIGHT, LIP_TOP, LIP_BOTTOM]].mean(0)),
        mouth_width=width,
        mouth_open=_unit(distance(LIP_TOP, LIP_BOTTOM) / size, 0.02, 0.28),
        smile=_unit(width, 0.34, 0.48),
        chin=float(local[CHIN, 1]),
        forehead=float(local[FOREHEAD, 1]),
    )


def _anchors() -> np.ndarray:
    """Centres of the 896 places where the detector looks for a face, from 0 to 1."""
    found = []
    for cells, repeat in ((16, 2), (8, 6)):
        rows, columns = np.mgrid[0:cells, 0:cells]
        centers = np.stack([columns, rows], -1).reshape(-1, 2)
        found.append(np.repeat((centers + 0.5) / cells, repeat, axis=0))
    return np.concatenate(found).astype(np.float32)


class FaceTracker:
    """Follows the main face from one picture to the next."""

    def __init__(self) -> None:
        self._detector = cv2.dnn.readNetFromTFLite(str(MODELS / "face_detector.tflite"))
        self._landmarks = cv2.dnn.readNetFromTFLite(str(MODELS / "face_landmarks_detector.tflite"))
        self._anchors = _anchors()
        self._points: np.ndarray | None = None

    def reset(self) -> None:
        self._points = None

    def find(self, picture: np.ndarray) -> Pose | None:
        """Pose of the face in a BGR picture, or None."""
        points = None
        if self._points is not None:
            points = self._read(picture, *self._region(self._points))
        if points is None:
            self._points = None
            points = self._search(picture)
        if points is None:
            return None
        self._points = self._steady(points)
        return pose_from(self._points)

    def _search(self, picture: np.ndarray) -> np.ndarray | None:
        """Look for a face in squares of the picture, because a far face is too small in the whole one."""
        height, width = picture.shape[:2]
        side = min(height, width)
        slack = max(height, width) - side
        for start in dict.fromkeys((slack // 2, 0, slack)):
            corner = (start, 0) if width >= height else (0, start)
            part = picture[corner[1] : corner[1] + side, corner[0] : corner[0] + side]
            if region := self._detect(part):
                center, size, angle = region
                # The angle of a small face is a rough guess, so an upright one is tried as well.
                for tilt in (angle, 0.0):
                    points = self._read(picture, center + corner, size, tilt)
                    if points is not None:
                        return points
        return None

    def _detect(self, square: np.ndarray) -> tuple[np.ndarray, float, float] | None:
        side = square.shape[0]
        small = cv2.resize(square, (DETECTOR_SIDE, DETECTOR_SIDE), interpolation=cv2.INTER_AREA)
        self._detector.setInput(
            cv2.dnn.blobFromImage(small, 1 / 127.5, mean=(127.5, 127.5, 127.5), swapRB=True)
        )
        boxes, scores = self._detector.forward(["regressors", "classificators"])
        scores = scores.reshape(-1)
        boxes = boxes.reshape(-1, 16)
        likely = np.flatnonzero(scores > 0)  # Above 0 is a chance above one half.
        if not likely.size:
            return None
        # The largest face is the person in front of the camera.
        best = likely[np.argmax(boxes[likely, 2])]
        values = boxes[best].reshape(-1, 2) / DETECTOR_SIDE
        values[0] += self._anchors[best]
        values[2:] += self._anchors[best]
        box, eye_a, eye_b = values[0] * side, values[2] * side, values[3] * side
        angle = atan2(eye_b[1] - eye_a[1], eye_b[0] - eye_a[0])
        return box, float(values[1].max() * side) * CROP, angle

    def _region(self, points: np.ndarray) -> tuple[np.ndarray, float, float]:
        low, high = points.min(0), points.max(0)
        eyes = points[RIGHT_EYE[1]] - points[LEFT_EYE[0]]
        return (low + high) / 2, float((high - low).max()) * CROP, atan2(eyes[1], eyes[0])

    def _read(self, picture: np.ndarray, center: np.ndarray, side: float, angle: float) -> np.ndarray | None:
        if side < 24:
            return None
        scale = LANDMARK_SIDE / side
        matrix = cv2.getRotationMatrix2D((float(center[0]), float(center[1])), degrees(angle), scale)
        matrix[:, 2] += LANDMARK_SIDE / 2 - center
        crop = cv2.warpAffine(picture, matrix, (LANDMARK_SIDE, LANDMARK_SIDE))
        self._landmarks.setInput(cv2.dnn.blobFromImage(crop, 1 / 255, swapRB=True))
        mesh, score = self._landmarks.forward(["Identity", "Identity_1"])
        if 1 / (1 + np.exp(-float(score.reshape(-1)[0]))) < MIN_SCORE:
            return None
        points = mesh.reshape(-1, 3)[:, :2]
        back = cv2.invertAffineTransform(matrix)
        return points @ back[:, :2].T + back[:, 2]

    def _steady(self, points: np.ndarray) -> np.ndarray:
        """Remove the trembling of a still face without making a moving one lag."""
        if self._points is None:
            return points
        size = max(1.0, float(np.ptp(points[:, 0])))
        moved = np.linalg.norm(points - self._points, axis=1, keepdims=True) / size
        weight = np.clip(0.3 + moved * 25, 0, 1)
        return self._points + (points - self._points) * weight


class PersonMask:
    """Separates the person from what is behind."""

    def __init__(self) -> None:
        self._model = cv2.dnn.readNetFromTFLite(str(MODELS / "person_segmenter.tflite"))
        self._last: np.ndarray | None = None

    def reset(self) -> None:
        self._last = None

    def find(self, picture: np.ndarray) -> np.ndarray:
        """How much each pixel belongs to the person, from 0 to 1."""
        self._model.setInput(cv2.dnn.blobFromImage(picture, 1 / 255, SEGMENT_SIZE, swapRB=True))
        found = self._model.forward().reshape(SEGMENT_SIZE[::-1])
        if self._last is not None:
            found = cv2.addWeighted(found, 0.7, self._last, 0.3, 0)
        self._last = found
        height, width = picture.shape[:2]
        # Soft edge between 0.35 and 0.75.
        sharp = np.clip((found - 0.35) * 2.5, 0, 1)
        return cv2.resize(sharp, (width, height), interpolation=cv2.INTER_LINEAR)
