"""An OBS, a Discord and a house that only exist for the tests. Nothing here touches the real ones."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import sys
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Thread

from taskfy.integrations import obs

PASSWORD = "senha-de-teste"
TOKEN = "token-de-teste"
CLIENT_ID = "123456789012345678"


class FakeObs:
    def __init__(self, port: int = 0):
        fake = self
        self.scenes = ["Jogo", "Conversa", "Volto já"]
        self.scene, self.mics = "Jogo", {"Mic/Aux": False}
        self.recording, self.started = False, 0.0
        self.refuses_to_record = False
        self.asked: list[tuple[str, dict]] = []
        self.connections: list = []
        self.pongs: list[bytes] = []

        class Handler(StreamRequestHandler):
            def handle(self) -> None:
                fake.connections.append(self.connection)
                with suppress(OSError, ValueError, struct.error):
                    fake._talk(self)

        class Server(ThreadingTCPServer):
            daemon_threads = True

        self.server = Server(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        for connection in self.connections:
            with suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)

    def _talk(self, line) -> None:
        key = ""
        while (text := line.rfile.readline().decode().strip()) != "":
            if text.lower().startswith("sec-websocket-key:"):
                key = text.split(":", 1)[1].strip()
        accept = base64.b64encode(hashlib.sha1((key + obs.GUID).encode()).digest()).decode()
        line.wfile.write(
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n".encode()
        )

        def send(message: dict) -> None:
            data = json.dumps(message).encode()
            if len(data) < 126:
                head = bytes([0x81, len(data)])
            else:
                head = b"\x81\x7e" + struct.pack("!H", len(data))
            line.wfile.write(head + data)

        def read() -> dict:
            first, size = line.rfile.read(2)
            size &= 0x7F
            if size == 126:
                (size,) = struct.unpack("!H", line.rfile.read(2))
            mask = line.rfile.read(4)
            data = bytes(byte ^ mask[n % 4] for n, byte in enumerate(line.rfile.read(size)))
            if first == 0x8A:
                self.pongs.append(data)
                return read()
            return json.loads(data)

        proof = {"challenge": "desafio", "salt": "sal"}
        send({"op": 0, "d": {"rpcVersion": 1, "authentication": proof}})
        if read()["d"].get("authentication") != obs.answer_to(PASSWORD, "sal", "desafio"):
            line.wfile.write(b"\x88\x02" + struct.pack("!H", 4009))
            return
        line.wfile.write(b"\x89\x02oi")  # A ping, which the standard allows at any moment.
        send({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        while True:
            message = read()
            if message.get("op") != 6:
                continue
            asked = message["d"]
            kind, data = asked["requestType"], asked.get("requestData") or {}
            if not kind.startswith("Get"):
                self.asked.append((kind, data))
            found = self._answer(kind, data)
            status = {"result": found is not None, "code": 100 if found is not None else 600}
            answer = {"requestType": kind, "requestId": asked["requestId"], "requestStatus": status, "responseData": found}
            send({"op": 7, "d": answer})

    def _answer(self, kind: str, data: dict) -> dict | None:
        if kind == "GetSceneList":
            # As OBS does: from the bottom to the top.
            listed = [{"sceneName": name, "sceneIndex": n} for n, name in enumerate(reversed(self.scenes))]
            return {"currentProgramSceneName": self.scene, "scenes": listed}
        if kind == "GetSpecialInputs":
            return {f"mic{n}": name for n, name in enumerate(self.mics, 1)} | {"desktop1": "Som", "mic4": None}
        if kind == "GetInputMute":
            return {"inputMuted": self.mics[data["inputName"]]}
        if kind == "GetRecordStatus":
            passed = int((time.monotonic() - self.started) * 1000) if self.recording else 0
            return {"outputActive": self.recording, "outputPaused": False, "outputDuration": passed}
        if kind == "SetCurrentProgramScene":
            self.scene = data["sceneName"]
        elif kind == "SetInputMute":
            self.mics[data["inputName"]] = data["inputMuted"]
        elif kind == "StartRecord":
            self.recording, self.started = not self.refuses_to_record, time.monotonic()
        elif kind == "StopRecord":
            self.recording = False
            return {"outputPath": "C:/video.mkv"}
        else:
            return None
        return {}


class FakeDiscord:
    """Speaks through a named pipe with another name, so the real Discord is never reached."""

    def __init__(self, pipe: str):
        assert sys.platform == "win32" and "discord-ipc" not in pipe
        self.pipe = pipe.format(0)
        self.muted = self.deaf = False
        self.accepts = True
        self.asked: list[tuple[str, dict]] = []
        self.token = "acesso-1"
        self._ended = False
        self._thread = Thread(target=self._serve, daemon=True)
        self._ready = False
        self._thread.start()
        while not self._ready:
            time.sleep(0.005)

    def close(self) -> None:
        """The program closes: whoever is connected loses the conversation."""
        self._ended = True
        with suppress(OSError):
            open(self.pipe, "r+b", buffering=0).close()  # Wakes who waits for a connection.
        self._thread.join(2)

    def _serve(self) -> None:
        import _winapi

        def place():
            return _winapi.CreateNamedPipe(self.pipe, 3, 0, 255, 65536, 65536, 0, 0)

        handle = place()
        self._ready = True
        while not self._ended:
            with suppress(OSError):
                _winapi.ConnectNamedPipe(handle, False)
            following = None if self._ended else place()
            Thread(target=self._serve_one, args=(_winapi, handle), daemon=True).start()
            handle = following

    def _serve_one(self, api, handle) -> None:
        before = self.muted
        with suppress(OSError):
            self._talk(api, handle)
        self.muted = before  # As Discord does when the app that changed it leaves.
        api.CloseHandle(handle)

    def _talk(self, api, handle) -> None:
        def read(size: int) -> bytes:
            data = b""
            while len(data) < size:
                while not api.PeekNamedPipe(handle, 0)[0]:
                    if self._ended:
                        raise OSError("fechado")
                    time.sleep(0.005)
                data += api.ReadFile(handle, size - len(data))[0]
            return data

        def send(code: int, message: dict) -> None:
            data = json.dumps(message).encode()
            api.WriteFile(handle, struct.pack("<II", code, len(data)) + data)

        while True:
            code, size = struct.unpack("<II", read(8))
            message = json.loads(read(size))
            if code == 0:
                if message["client_id"] != CLIENT_ID:
                    send(2, {"code": 4000, "message": "Invalid Client ID"})
                    return
                send(1, {"cmd": "DISPATCH", "evt": "READY", "data": {"v": 1}})
                send(3, {"oi": 1})
            elif code == 1:
                command, args = message["cmd"], message["args"]
                self.asked.append((command, args))
                data, event = self._answer(command, args)
                send(1, {"cmd": command, "data": data, "evt": event, "nonce": message["nonce"]})

    def _answer(self, command: str, args: dict) -> tuple[dict, str | None]:
        if command == "AUTHORIZE":
            return ({"code": "codigo"}, None) if self.accepts else ({"code": 5000, "message": "OAuth2 Error"}, "ERROR")
        if command == "AUTHENTICATE":
            right = args["access_token"] == self.token
            return ({"user": {}}, None) if right else ({"code": 4009, "message": "Invalid token"}, "ERROR")
        if command == "SET_VOICE_SETTINGS":
            self.muted = args["mute"]
        return {"mute": self.muted, "deaf": self.deaf}, None


class FakeHome:
    def __init__(self):
        fake = self
        self.states = {
            "light.sala": ["Luz da sala", "off"], "light.quarto": ["Luz do quarto", "on"],
            "switch.cafeteira": ["Cafeteira", "off"], "media_player.tv": ["TV da sala", "standby"],
            "switch.quintal": ["Tomada do quintal", "unavailable"], "scene.cinema": ["Cinema", "2026-12-24T10:00:00"],
            "lock.porta": ["Porta da frente", "locked"], "sensor.sala": ["Temperatura", "27"],
        }  # fmt: skip
        self.called: list[tuple[str, list]] = []
        self.redirects = ""

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

            def reply(self, code: int, body: object) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                if fake.redirects:
                    self.send_header("Location", fake.redirects)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def answer(self, body: dict | None = None) -> None:
                if self.headers["Authorization"] != f"Bearer {TOKEN}":
                    return self.reply(401, {"message": "Unauthorized"})
                if fake.redirects:
                    return self.reply(302, {})
                if self.path == "/api/":
                    return self.reply(200, {"message": "API running."})
                if self.path == "/api/states":
                    listed = [
                        {"entity_id": key, "state": state, "attributes": {"friendly_name": name}}
                        for key, (name, state) in fake.states.items()
                    ]
                    return self.reply(200, listed)
                _nothing, _api, _services, kind, action = self.path.split("/")
                fake.called.append((f"{kind}.{action}", body["entity_id"]))
                for key in body["entity_id"]:
                    if kind != "scene":
                        fake.states[key][1] = "on" if action == "turn_on" else "off"
                return self.reply(200, [])

            def do_GET(self) -> None:  # noqa: N802
                self.answer()

            def do_POST(self) -> None:  # noqa: N802
                self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
