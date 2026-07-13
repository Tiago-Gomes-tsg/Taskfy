from __future__ import annotations

import base64
from email.message import EmailMessage

from taskfy.core.errors import IntegrationUnavailableError
from taskfy.integrations.google.auth_service import GoogleAuthService


class GmailService:
    def __init__(self, auth: GoogleAuthService):
        self.auth = auth

    def available(self) -> bool:
        return self.auth.is_connected() and self.auth.online_allowed()

    def build_preview(self, subject: str, body: str, to_email: str | None = None) -> dict:
        return {
            "to": to_email or self.auth.connected_email() or "",
            "subject": subject,
            "body": body,
        }

    def send_email(self, *, to_email: str, subject: str, body: str) -> dict:
        self.auth.ensure_online_allowed()
        if not self.auth.is_connected():
            raise IntegrationUnavailableError("Conecte o Google antes de enviar e-mail.")
        try:
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-api-python-client.") from exc

        message = EmailMessage()
        message["To"] = to_email
        message["From"] = "me"
        message["Subject"] = subject
        message.set_content(body)
        encoded = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        service = build("gmail", "v1", credentials=self.auth.credentials())
        return service.users().messages().send(userId="me", body={"raw": encoded}).execute()
