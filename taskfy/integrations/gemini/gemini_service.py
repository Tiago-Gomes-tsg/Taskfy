from __future__ import annotations

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.services.settings_service import SettingsService


class GeminiService:
    SECRET_NAME = "gemini.api_key"

    def __init__(self, settings: SettingsService):
        self.settings = settings

    def has_key(self) -> bool:
        return bool(self.settings.get_secret(self.SECRET_NAME))

    def status(self) -> str:
        if not self.has_key():
            return "not_configured"
        return self.settings.get("gemini.status", "saved") or "saved"

    def save_key(self, api_key: str, *, mark_valid: bool = False) -> None:
        api_key = api_key.strip()
        if not api_key:
            raise ValidationError("Informe uma chave Gemini.")
        self.settings.set_secret(self.SECRET_NAME, api_key)
        self.settings.set("gemini.status", "valid" if mark_valid else "saved")

    def delete_key(self) -> None:
        self.settings.delete_secret(self.SECRET_NAME)
        self.settings.set("gemini.status", "not_configured")

    def validate_key(self, api_key: str | None = None) -> bool:
        key = (api_key or self.settings.get_secret(self.SECRET_NAME) or "").strip()
        if not key:
            raise ValidationError("Informe uma chave Gemini.")
        try:
            from google import genai
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-genai para validar a chave Gemini.") from exc
        client = genai.Client(api_key=key)
        # A short, low-cost request that confirms credentials without sending local task data.
        client.models.generate_content(model="gemini-2.0-flash", contents="Responda apenas: ok")
        if api_key:
            self.save_key(api_key, mark_valid=True)
        else:
            self.settings.set("gemini.status", "valid")
        return True

    def ask(self, prompt: str) -> str:
        key = self.settings.get_secret(self.SECRET_NAME)
        if not key:
            raise IntegrationUnavailableError("Configure a chave Gemini antes de usar IA.")
        try:
            from google import genai
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-genai para usar Gemini.") from exc
        client = genai.Client(api_key=key)
        response = client.models.generate_content(model="gemini-2.0-flash", contents=prompt)
        return getattr(response, "text", "") or ""
