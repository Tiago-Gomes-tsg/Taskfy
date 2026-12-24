from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    """Keeps one running app per data folder. A second start asks the first one to show its window."""

    activated = Signal()

    def __init__(self, data_dir: Path, parent=None):
        super().__init__(parent)
        digest = hashlib.sha256(str(data_dir).casefold().encode()).hexdigest()[:16]
        self._name = f"taskfy-{digest}"
        self._server: QLocalServer | None = None

    def acquire(self) -> bool:
        """Return False when another instance is already running, after waking it up."""
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if socket.waitForConnected(300):
            socket.disconnectFromServer()
            return False
        # Outside Windows a crash leaves the socket file behind.
        QLocalServer.removeServer(self._name)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._wake)
        self._server.listen(self._name)
        return True

    def _wake(self) -> None:
        if socket := self._server.nextPendingConnection():
            socket.deleteLater()
        self.activated.emit()
