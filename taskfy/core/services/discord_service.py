from __future__ import annotations

import json
import re
import time
from threading import RLock

from taskfy.core.errors import (
    IntegrationUnavailableError,
    SecretStorageError,
    TaskfyError,
    ValidationError,
)
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations import discord

CLIENT_ID = "discord.client_id"
TOKENS = "discord.tokens"


class DiscordService:
    """The microphone of the Discord program of this computer. Everything here may wait, so use a thread.

    The connection stays open on purpose: without it, Discord undoes the change.
    """

    def __init__(self, settings: SettingsService):
        self.settings = settings
        self._client: discord.Client | None = None
        self._lock = RLock()

    def client_id(self) -> str:
        return self.settings.get(CLIENT_ID) or ""

    def configured(self) -> bool:
        return self._tokens() is not None

    def _tokens(self) -> dict | None:
        try:
            return json.loads(self.settings.get_secret(TOKENS) or "null")
        except (ValueError, SecretStorageError):
            return None

    def connect(self, client_id: str) -> None:
        """Discord asks the person, in its own window."""
        client_id = client_id.strip()
        if not re.fullmatch(r"\d{15,22}", client_id):
            raise ValidationError("O Application ID é um número de 17 a 20 algarismos, na página do seu app no Discord.")
        self._check_online()
        with self._lock:
            self.close()
            client = discord.Client(client_id)
            try:
                tokens = client.authorize()
                client.ask("AUTHENTICATE", {"access_token": tokens["access"]})
            except TaskfyError:
                client.close()
                raise
            self.settings.set(CLIENT_ID, client_id)
            self.settings.set_secret(TOKENS, json.dumps(tokens))
            self._client = client

    def disconnect(self) -> None:
        with self._lock:
            self.close()
            self.settings.delete_secret(TOKENS)

    def close(self) -> None:
        with self._lock:
            if self._client:
                self._client.close()
            self._client = None

    def _check_online(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para conectar o Discord."
            )

    def _open(self) -> discord.Client:
        if self._client:
            return self._client
        tokens = self._tokens()
        if not tokens:
            raise IntegrationUnavailableError("Conecte o Discord primeiro, em Discord e OBS.")
        client = discord.Client(self.client_id())
        try:
            if tokens["expires"] < time.time():
                if not tokens["refresh"]:
                    raise discord.SignedOutError(discord.SIGN_IN_AGAIN)
                self._check_online()
                tokens = discord.renew(self.client_id(), tokens["refresh"])
                self.settings.set_secret(TOKENS, json.dumps(tokens))
            try:
                client.ask("AUTHENTICATE", {"access_token": tokens["access"]})
            except discord.DiscordRefusedError as exc:
                raise discord.SignedOutError(discord.SIGN_IN_AGAIN) from exc
        except TaskfyError as exc:
            client.close()
            if isinstance(exc, discord.SignedOutError):
                self.disconnect()
            raise
        self._client = client
        return client

    def _ask(self, command: str, args: dict | None = None) -> dict:
        with self._lock:
            old = self._client is not None
            try:
                return self._open().ask(command, args)
            except discord.DiscordClosedError:
                self.close()
                if not old:
                    raise
            return self._open().ask(command, args)  # Discord was opened again. Both commands can be repeated.

    def state(self) -> dict:
        """What the screens show. It never fails because Discord is closed."""
        empty = {"configured": self.configured(), "open": False, "problem": "", "muted": False, "deaf": False}
        if not empty["configured"]:
            return empty
        try:
            data = self._ask("GET_VOICE_SETTINGS")
        except TaskfyError as exc:
            return empty | {"configured": self.configured(), "problem": str(exc)}
        # Deafened, Discord does not send the voice either.
        return empty | {"open": True, "muted": bool(data.get("mute") or data.get("deaf")), "deaf": bool(data.get("deaf"))}

    def mute(self, muted: bool) -> None:
        data = self._ask("SET_VOICE_SETTINGS", {"mute": muted})
        if bool(data.get("mute", muted)) != muted:
            raise TaskfyError("O Discord não mudou o microfone. Outro programa pode estar no controle da voz dele.")
