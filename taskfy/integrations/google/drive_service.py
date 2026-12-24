from __future__ import annotations

from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError
from taskfy.integrations.google.auth_service import GoogleAuthService


class GoogleDriveService:
    FOLDER_NAME = "Taskfy Backups"

    def __init__(self, auth: GoogleAuthService):
        self.auth = auth

    def available(self) -> bool:
        return self.auth.can("drive") and self.auth.online_allowed()

    def upload_backup(self, backup_path: Path) -> dict:
        self.auth.ensure_online_allowed()
        if not self.auth.can("drive"):
            raise IntegrationUnavailableError("Conecte o Google Drive em Agenda e e-mails.")
        if not backup_path.exists():
            raise FileNotFoundError(backup_path)
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
            from googleapiclient.http import MediaFileUpload
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-api-python-client.") from exc

        service = build("drive", "v3", credentials=Credentials(self.auth.access("drive")))
        folder_id = self._ensure_folder(service)
        media = MediaFileUpload(str(backup_path), mimetype="application/zip", resumable=True)
        metadata = {"name": backup_path.name, "parents": [folder_id]}
        return service.files().create(body=metadata, media_body=media, fields="id, webViewLink").execute()

    def _ensure_folder(self, service) -> str:
        query = (
            "mimeType='application/vnd.google-apps.folder' "
            f"and name='{self.FOLDER_NAME}' and trashed=false"
        )
        response = service.files().list(q=query, spaces="drive", fields="files(id, name)").execute()
        files = response.get("files", [])
        if files:
            return files[0]["id"]
        metadata = {"name": self.FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"}
        folder = service.files().create(body=metadata, fields="id").execute()
        return folder["id"]
