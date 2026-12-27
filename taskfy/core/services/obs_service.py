from __future__ import annotations

import json
import time
from threading import RLock

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations import obs

PORT = "obs.port"
PASSWORD = "obs.password"
SCENES = "obs.scenes"  # The last ones seen, so that a routine can be written with OBS closed.
START_WAIT = 4.0


class ObsService:
    """Scenes, microphone and recording of the OBS of this computer. Everything here may wait, so use a thread."""

    def __init__(self, settings: SettingsService):
        self.settings = settings
        self._client: obs.Client | None = None
        self._lock = RLock()

    def configured(self) -> bool:
        return bool(self.settings.get(PORT))

    def connect(self, port: str | int, password: str) -> None:
        try:
            number = int(port)
        except ValueError:
            number = 0
        if not 1 <= number <= 65535:
            raise ValidationError("A porta é um número. No OBS, ela costuma ser 4455.")
        client = obs.Client(number, password)
        with self._lock:
            self.close()
            self._client = client
            self.settings.set_secret(PASSWORD, password)
            self.settings.set(PORT, str(number))

    def disconnect(self) -> None:
        with self._lock:
            self.close()
            self.settings.delete_secret(PASSWORD)
            for key in (PORT, SCENES):
                self.settings.set(key, "")

    def close(self) -> None:
        with self._lock:
            if self._client:
                self._client.close()
            self._client = None

    def _ask(self, kind: str, **data) -> dict:
        if not self.configured():
            raise IntegrationUnavailableError("Conecte o OBS primeiro, em Discord e OBS.")
        with self._lock:
            old = self._client is not None
            try:
                return self._open().ask(kind, **data)
            except obs.ObsClosedError:
                self.close()
                # The connection kept from before dies when OBS is opened again. A change is not sent twice.
                if not old or not kind.startswith("Get"):
                    raise
            return self._open().ask(kind, **data)

    def _open(self) -> obs.Client:
        if not self._client:
            self._client = obs.Client(self.settings.get_int(PORT, 0), self.settings.get_secret(PASSWORD) or "")
        return self._client

    # State

    def state(self) -> dict:
        """What the screens show. It never fails because OBS is closed."""
        empty = {"configured": self.configured(), "open": False, "problem": "", "scenes": [], "scene": "", "mics": []}
        empty |= {"recording": False, "paused": False, "seconds": 0}
        if not empty["configured"]:
            return empty
        try:
            with self._lock:
                found = self._ask("GetSceneList")
                record = self.recording()
                mics = [
                    {"name": name, "muted": bool(self._ask("GetInputMute", inputName=name).get("inputMuted"))}
                    for name in self._mics()
                ]
        except TaskfyError as exc:
            return empty | {"problem": str(exc)}
        # OBS lists them from the bottom to the top of its window.
        scenes = [str(item["sceneName"]) for item in reversed(found.get("scenes") or [])]
        if scenes != self.scenes():
            self.settings.set(SCENES, json.dumps(scenes, ensure_ascii=False))
        return empty | record | {
            "open": True, "scenes": scenes, "scene": str(found.get("currentProgramSceneName") or ""), "mics": mics,
        }  # fmt: skip

    def scenes(self) -> list[str]:
        """The last ones that OBS told, without asking it."""
        try:
            return [str(name) for name in json.loads(self.settings.get(SCENES) or "[]")]
        except (ValueError, TypeError):
            return []

    def recording(self) -> dict:
        data = self._ask("GetRecordStatus")
        return {
            "recording": bool(data.get("outputActive")),
            "paused": bool(data.get("outputPaused")),
            "seconds": int(data.get("outputDuration") or 0) // 1000,
        }

    def _mics(self) -> list[str]:
        found = self._ask("GetSpecialInputs")
        return [str(found[key]) for key in ("mic1", "mic2", "mic3", "mic4") if found.get(key)]

    # Actions

    def use_scene(self, name: str) -> None:
        with self._lock:
            known = [item.get("sceneName") for item in self._ask("GetSceneList").get("scenes") or []]
            if name not in known:
                raise ValidationError(f"A cena “{name}” não existe mais no OBS.")
            self._ask("SetCurrentProgramScene", sceneName=name)

    def mute(self, name: str, muted: bool) -> None:
        with self._lock:
            if name not in self._mics():
                raise ValidationError("Este microfone não está mais no OBS.")
            self._ask("SetInputMute", inputName=name, inputMuted=muted)

    def record(self, wanted: bool) -> None:
        """Start or stop. Asking for what already is changes nothing."""
        with self._lock:
            if self.recording()["recording"] == wanted:
                return
            self._ask("StartRecord" if wanted else "StopRecord")
            end = time.monotonic() + START_WAIT
            while self.recording()["recording"] != wanted:
                if time.monotonic() > end:
                    raise TaskfyError(
                        "O OBS não começou a gravar. Veja a pasta e o formato de gravação nas configurações dele."
                        if wanted
                        else "O OBS não confirmou que parou. Confira na janela dele."
                    )
                time.sleep(0.15)
