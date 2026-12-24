"""The shape of the land, without what only the big globe needs."""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from PySide6.QtGui import QImage

from taskfy.app.config import project_root

FOLDER = project_root() / "taskfy" / "resources" / "world"


def gray(name: str) -> np.ndarray:
    image = QImage(str(FOLDER / name)).convertToFormat(QImage.Format.Format_Grayscale8)
    bits = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    return bits[:, : image.width()].copy()


@lru_cache(maxsize=1)
def land_mask() -> np.ndarray:
    """One for land and zero for sea."""
    return (gray("land.png") > 127).astype(np.uint8)
