"""The important unread mail: who wrote and the subject. It cannot read the text, send, change or delete."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parseaddr

from taskfy.core.errors import NotFoundError
from taskfy.core.time_utils import local_now
from taskfy.integrations.google.auth_service import GoogleAuthService
from taskfy.integrations.google.text import plain

MESSAGES = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
LABELS = ["INBOX", "UNREAD", "IMPORTANT"]
MOST = 20
DAYS = 3  # Older mail that is still unread was already seen in the summaries before.


@dataclass(frozen=True, slots=True)
class Mail:
    id: str
    sender: str
    subject: str
    when: datetime
    link: str


class GmailService:
    def __init__(self, auth: GoogleAuthService):
        self.auth = auth

    def available(self) -> bool:
        return self.auth.can("mail") and self.auth.online_allowed()

    def important(self, now: datetime | None = None) -> list[Mail]:
        """Newest first. "Important" is what Gmail itself marked."""
        since = (now or local_now()) - timedelta(days=DAYS)
        query = {"labelIds": LABELS, "maxResults": MOST, "fields": "messages/id"}
        rows = self.auth.call("mail", "GET", MESSAGES, query).get("messages") or []
        with ThreadPoolExecutor(5) as pool:
            found = [mail for mail in pool.map(self._read, [str(row["id"]) for row in rows]) if mail]
        return sorted((mail for mail in found if mail.when >= since), key=lambda mail: mail.when, reverse=True)

    def _read(self, message: str) -> Mail | None:
        query = {
            "format": "metadata",
            "metadataHeaders": ["From", "Subject"],
            "fields": "id,threadId,internalDate,payload/headers",
        }
        try:
            data = self.auth.call("mail", "GET", f"{MESSAGES}/{message}", query)
        except NotFoundError:
            return None  # Deleted in the meantime.
        headers = {str(item.get("name")).lower(): item.get("value") for item in (data.get("payload") or {}).get("headers") or []}
        name, address = parseaddr(str(headers.get("from") or ""))
        return Mail(
            message,
            plain(name or address, 60) or "Remetente desconhecido",
            plain(headers.get("subject"), 150) or "(sem assunto)",
            datetime.fromtimestamp(int(data.get("internalDate") or 0) / 1000).astimezone(),
            f"https://mail.google.com/mail/#all/{data.get('threadId') or message}",
        )
