from __future__ import annotations

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.services.settings_service import SettingsService


class GeminiService:
    SECRET_NAME = "gemini.api_key"
    MODEL_SETTING = "gemini.model"
    DEFAULT_MODEL = "gemini-flash-latest"
    MODEL_CHOICES = [
        "gemini-flash-latest",
        "gemini-3.5-flash",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "gemini-2.0-flash",
    ]

    def __init__(self, settings: SettingsService):
        self.settings = settings

    def has_key(self) -> bool:
        return bool(self.settings.get_secret(self.SECRET_NAME))

    def status(self) -> str:
        if not self.has_key():
            return "not_configured"
        return self.settings.get("gemini.status", "saved") or "saved"

    def model(self) -> str:
        return self.settings.get(self.MODEL_SETTING, self.DEFAULT_MODEL) or self.DEFAULT_MODEL

    def set_model(self, model: str) -> None:
        model = model.strip()
        if not model:
            raise ValidationError("Informe um modelo Gemini.")
        self.settings.set(self.MODEL_SETTING, model)

    def ensure_online_allowed(self) -> None:
        if self.settings.get_bool("privacy.offline_mode", False):
            raise IntegrationUnavailableError("Modo totalmente offline ativado.")
        if self.settings.get_bool("privacy.block_external", False):
            raise IntegrationUnavailableError("Conexoes externas opcionais estao bloqueadas.")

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
        self.ensure_online_allowed()
        key = (api_key or self.settings.get_secret(self.SECRET_NAME) or "").strip()
        if not key:
            raise ValidationError("Informe uma chave Gemini.")
        try:
            from google import genai
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-genai para validar a chave Gemini.") from exc
        client = genai.Client(api_key=key)
        try:
            # A short, low-cost request that confirms credentials without sending local task data.
            self._generate_with_fallback(client, "Responda apenas: ok")
        except Exception as exc:
            raise self._friendly_api_error(exc) from exc
        if api_key:
            self.save_key(api_key, mark_valid=True)
        else:
            self.settings.set("gemini.status", "valid")
        return True

    def ask(self, prompt: str) -> str:
        self.ensure_online_allowed()
        key = self.settings.get_secret(self.SECRET_NAME)
        if not key:
            raise IntegrationUnavailableError("Configure a chave Gemini antes de usar IA.")
        try:
            from google import genai
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-genai para usar Gemini.") from exc
        client = genai.Client(api_key=key)
        try:
            response = self._generate_with_fallback(client, prompt)
        except Exception as exc:
            raise self._friendly_api_error(exc) from exc
        return getattr(response, "text", "") or ""

    def _generate_with_fallback(self, client, prompt: str):
        last_error: Exception | None = None
        for model in self._model_candidates():
            try:
                response = client.models.generate_content(model=model, contents=prompt)
                if model != self.model():
                    self.settings.set(self.MODEL_SETTING, model)
                return response
            except Exception as exc:
                last_error = exc
                if not self._is_model_error(exc):
                    raise
        assert last_error is not None
        raise last_error

    def _model_candidates(self) -> list[str]:
        selected = self.model()
        candidates = [selected, *self.MODEL_CHOICES]
        result = []
        for item in candidates:
            if item and item not in result:
                result.append(item)
        return result

    def _is_model_error(self, exc: Exception) -> bool:
        text = self._error_text(exc).lower()
        status_code = self._status_code(exc)
        if status_code in {404}:
            return True
        if status_code != 400:
            return False
        if "api key" in text or "quota" in text or "permission" in text:
            return False
        return any(
            marker in text
            for marker in (
                "model",
                "not found",
                "not supported",
                "invalid argument",
                "bad request",
            )
        )

    def _friendly_api_error(self, exc: Exception) -> Exception:
        text = self._error_text(exc)
        status_code = self._status_code(exc)
        lowered = text.lower()
        if status_code == 400 and ("api key" in lowered or "api_key" in lowered):
            self.settings.set("gemini.status", "invalid")
            return ValidationError(
                "Chave Gemini invalida. Cole uma API key do Google AI Studio, sem aspas ou espacos."
            )
        if status_code == 401 or "UNAUTHENTICATED" in text or "invalid authentication" in text.lower():
            self.settings.set("gemini.status", "invalid")
            return ValidationError(
                "Chave Gemini invalida ou sem permissao para a Gemini API. "
                "Crie uma API key no Google AI Studio e cole apenas a chave, sem aspas ou espacos."
            )
        if status_code == 403 or "PERMISSION_DENIED" in text:
            self.settings.set("gemini.status", "blocked")
            return IntegrationUnavailableError(
                "A chave Gemini foi recusada. Verifique se a Gemini API esta habilitada e se a chave nao esta restrita demais."
            )
        if self._is_model_error(exc):
            self.settings.set("gemini.status", "model_error")
            return IntegrationUnavailableError(
                f"Modelo Gemini recusado pelo Google. Modelo atual: {self.model()}. Detalhe: {text}"
            )
        if status_code == 429 or "RESOURCE_EXHAUSTED" in text or "Too Many Requests" in text:
            self.settings.set("gemini.status", "quota")
            return IntegrationUnavailableError(
                "Limite ou cota do Gemini atingido agora. Tente novamente mais tarde ou use outra chave/projeto."
            )
        self.settings.set("gemini.status", "error")
        return IntegrationUnavailableError(f"Falha ao chamar Gemini: {text}")

    def _status_code(self, exc: Exception) -> int | None:
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        if code:
            return int(code)
        text = str(exc)
        if "400" in text or "Bad Request" in text or "INVALID_ARGUMENT" in text:
            return 400
        if "401" in text or "UNAUTHENTICATED" in text:
            return 401
        if "403" in text or "PERMISSION_DENIED" in text:
            return 403
        if "404" in text or "NOT_FOUND" in text:
            return 404
        if "429" in text or "RESOURCE_EXHAUSTED" in text or "Too Many Requests" in text:
            return 429
        return None

    def _error_text(self, exc: Exception) -> str:
        payload = getattr(exc, "response_json", None) or getattr(exc, "details", None)
        if payload:
            return str(payload)
        return str(exc)
