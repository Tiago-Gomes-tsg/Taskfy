"""Makes taskfy.ico from the drawings in taskfy/resources/svg. Run it after changing them: python packaging/icone.py"""

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def main() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QGuiApplication

    from taskfy.ui.icons.icon_loader import app_pixmap

    app = QGuiApplication([])
    pictures = []
    for size in SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        app_pixmap(size).save(buffer, "PNG")
        pictures.append(buffer.data().data())
    place = 6 + 16 * len(SIZES)
    head = struct.pack("<3H", 0, 1, len(SIZES))
    for size, data in zip(SIZES, pictures, strict=True):
        head += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(data), place)
        place += len(data)
    (ROOT / "packaging" / "taskfy.ico").write_bytes(head + b"".join(pictures))
    app.quit()


if __name__ == "__main__":
    main()
