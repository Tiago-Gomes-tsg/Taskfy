"""Filters for a camera picture. Each one takes and returns a BGR picture of the same size."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

import cv2
import numpy as np

Picture = np.ndarray


def _gray(picture: Picture) -> np.ndarray:
    return cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY)


def _color(gray: np.ndarray) -> Picture:
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def black_and_white(picture: Picture) -> Picture:
    return _color(cv2.convertScaleAbs(_gray(picture), alpha=1.15, beta=-12))


def sepia(picture: Picture) -> Picture:
    matrix = np.array([[0.131, 0.534, 0.272], [0.168, 0.686, 0.349], [0.189, 0.769, 0.393]], np.float32)
    return cv2.transform(picture, matrix)


def vivid(picture: Picture) -> Picture:
    hue, saturation, value = cv2.split(cv2.cvtColor(picture, cv2.COLOR_BGR2HSV))
    parts = (hue, cv2.convertScaleAbs(saturation, alpha=1.7), cv2.convertScaleAbs(value, alpha=1.08))
    return cv2.cvtColor(cv2.merge(parts), cv2.COLOR_HSV2BGR)


_STEPS = np.clip(np.round(np.arange(256) / 32) * 32 + 6, 0, 255).astype(np.uint8)


def comic(picture: Picture) -> Picture:
    height, width = picture.shape[:2]
    small = cv2.resize(picture, (max(1, width // 3), max(1, height // 3)), interpolation=cv2.INTER_AREA)
    for _ in range(2):
        small = cv2.bilateralFilter(small, 7, 40, 7)
    flat = cv2.LUT(cv2.resize(small, (width, height)), _STEPS)
    block = max(7, width // 110 | 1)
    lines = cv2.adaptiveThreshold(
        cv2.medianBlur(_gray(picture), 5), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, block, 5
    )
    return cv2.bitwise_and(vivid(flat), _color(lines))


def pencil(picture: Picture) -> Picture:
    gray = _gray(picture)
    spread = max(2.0, picture.shape[1] / 160)
    light = cv2.GaussianBlur(gray, (0, 0), spread)
    drawing = cv2.divide(gray, light, scale=250)
    return _color(cv2.convertScaleAbs(cv2.LUT(drawing, _PENCIL)))


_PENCIL = np.clip((np.arange(256) / 250) ** 3 * 250, 0, 255).astype(np.uint8)


def pop_art(picture: Picture) -> Picture:
    gray = cv2.equalizeHist(cv2.GaussianBlur(_gray(picture), (0, 0), 2))
    return cv2.LUT(_color(gray), _POP)


_POP = np.zeros((1, 256, 3), np.uint8)
for _start, _end, _tone in (
    (0, 64, (92, 27, 61)),
    (64, 128, (133, 46, 232)),
    (128, 192, (60, 170, 255)),
    (192, 256, (190, 245, 255)),
):
    _POP[0, _start:_end] = _tone


def thermal(picture: Picture) -> Picture:
    return cv2.applyColorMap(cv2.GaussianBlur(_gray(picture), (0, 0), 3), cv2.COLORMAP_JET)


def neon(picture: Picture) -> Picture:
    height, width = picture.shape[:2]
    soft = cv2.GaussianBlur(_gray(picture), (0, 0), 1.6)
    edges = cv2.dilate(cv2.Canny(soft, 30, 80), np.ones((2, 2), np.uint8))
    lines = cv2.bitwise_and(_rainbow(width, height), _color(edges))
    small = cv2.resize(lines, (width // 4 or 1, height // 4 or 1), interpolation=cv2.INTER_AREA)
    glow = cv2.resize(cv2.GaussianBlur(small, (0, 0), 3), (width, height))
    return cv2.add(cv2.addWeighted(picture, 0.12, glow, 1.8, 0), lines)


@lru_cache(maxsize=4)
def _rainbow(width: int, height: int) -> Picture:
    rows, columns = np.mgrid[0:height, 0:width]
    hue = (120 + (columns / width + rows / height) * 50).astype(np.uint8)
    full = np.full_like(hue, 255)
    return cv2.cvtColor(cv2.merge((hue, np.full_like(hue, 190), full)), cv2.COLOR_HSV2BGR)


def pixels(picture: Picture) -> Picture:
    height, width = picture.shape[:2]
    small = cv2.resize(picture, (80, max(1, 80 * height // width)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.LUT(small, _STEPS), (width, height), interpolation=cv2.INTER_NEAREST)


def old_tape(picture: Picture) -> Picture:
    height, width = picture.shape[:2]
    shift = max(1, width // 160)
    blue, green, red = cv2.split(picture)
    mixed = cv2.merge((np.roll(blue, shift, 1), green, np.roll(red, -shift, 1)))
    grain = cv2.resize(np.random.default_rng().integers(0, 46, (height // 3 or 1, width // 6 or 1, 1), np.uint8), (width, height))
    mixed = cv2.add(cv2.convertScaleAbs(mixed, alpha=0.86, beta=6), _color(grain))
    step = max(2, height // 240)
    mixed[:: step * 2] = (mixed[:: step * 2] * 0.62).astype(np.uint8)
    return mixed


def mirror_room(picture: Picture) -> Picture:
    half = picture.shape[1] // 2
    result = picture.copy()
    result[:, -half:] = picture[:, :half][:, ::-1]
    return result


def funhouse(picture: Picture) -> Picture:
    height, width = picture.shape[:2]
    return cv2.remap(picture, *_bulge(width, height), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@lru_cache(maxsize=4)
def _bulge(width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    rows, columns = np.mgrid[0:height, 0:width].astype(np.float32)
    x, y = (columns - width / 2) / (height / 2), (rows - height / 2) / (height / 2)
    reach = np.minimum(1, np.sqrt(x * x + y * y))
    pull = 0.45 + 0.55 * reach
    maps = cv2.convertMaps(x * pull * height / 2 + width / 2, y * pull * height / 2 + height / 2, cv2.CV_16SC2)
    return maps


FILTERS: dict[str, tuple[str, Callable[[Picture], Picture] | None]] = {
    "none": ("Sem filtro", None),
    "comic": ("Quadrinho", comic),
    "pencil": ("Lápis", pencil),
    "pop": ("Pop art", pop_art),
    "neon": ("Neon", neon),
    "pixels": ("Pixels", pixels),
    "tape": ("Fita antiga", old_tape),
    "thermal": ("Térmico", thermal),
    "funhouse": ("Olho de peixe", funhouse),
    "mirror": ("Espelho", mirror_room),
    "vivid": ("Cores vivas", vivid),
    "bw": ("Preto e branco", black_and_white),
    "sepia": ("Sépia", sepia),
}


def blurred(picture: Picture) -> Picture:
    height, width = picture.shape[:2]
    small = cv2.resize(picture, (width // 4 or 1, height // 4 or 1), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), max(1.0, width / 180)), (width, height))


def place_on(picture: Picture, person: np.ndarray, background: Picture) -> Picture:
    """Put the person from `picture` over `background`."""
    person = person.astype(np.float32)
    return cv2.blendLinear(picture, background, person, 1 - person)
