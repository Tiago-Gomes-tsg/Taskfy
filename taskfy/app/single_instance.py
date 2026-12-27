from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from taskfy import __version__
from taskfy.integrations.system import predecessor


class SingleInstance(QObject):
    """Keeps one running app per data folder. A second start asks the first one to show its window."""

    activated = Signal()

    def __init__(self, data_dir: Path, parent=None):
        super().__init__(parent)
        digest = hashlib.sha256(str(data_dir).casefold().encode()).hexdigest()[:16]
        self._name = f"taskfy-{digest}"
        self._server: QLocalServer | None = None
        self.running: predecessor.Running | None = None  # The one that was already open.

    def acquire(self) -> bool:
        """Return False when another instance is already running, after waking it up."""
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if socket.waitForConnected(300) and predecessor.of_this_session(predecessor.owner(self._name)):
            self.running = self._meet(socket)
            socket.disconnectFromServer()
            return False
        # Outside Windows a crash leaves the socket file behind.
        QLocalServer.removeServer(self._name)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._wake)
        self._server.listen(self._name)
        return True

    def _meet(self, socket: QLocalSocket) -> predecessor.Running:
        """After 2.28.0 the open one says its version. The ones before stay silent, and only the file name tells it."""
        pid = predecessor.owner(self._name)
        version = predecessor.version_in_name(pid) if pid else ""
        if not version and (socket.canReadLine() or socket.waitForReadyRead(2000)):
            version = bytes(socket.readLine(40)).decode("ascii", "ignore").strip()
        return predecessor.Running(pid, version)

    def _wake(self) -> None:
        if socket := self._server.nextPendingConnection():
            socket.disconnected.connect(socket.deleteLater)
            # The one that called hangs up. If this side did, Windows would throw away what was not read yet.
            socket.write(f"{__version__}\n".encode())
            socket.flush()
            if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                socket.deleteLater()
        self.activated.emit()
