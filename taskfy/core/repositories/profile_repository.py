from __future__ import annotations

from taskfy.core.models.entities import LocalProfile
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class ProfileRepository(BaseRepository):
    def get(self) -> LocalProfile:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM local_profile WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("Local profile was not initialized")
        return LocalProfile.from_row(row)

    def update(self, **changes: object) -> LocalProfile:
        allowed = {"name", "email", "photo", "photo_path", "theme_preference", "privacy_mode"}
        data = {key: value for key, value in changes.items() if key in allowed}
        if "privacy_mode" in data:
            data["privacy_mode"] = int(bool(data["privacy_mode"]))
        if data.keys() & {"name", "photo"}:  # The rest is of this computer, and must not win over a name written on another.
            data["updated_at"] = utc_now_iso()
        if not data:
            return self.get()
        assignments = ", ".join(f"{key} = ?" for key in data)
        with self.scope() as connection:
            connection.execute(
                f"UPDATE local_profile SET {assignments} WHERE id = 1", tuple(data.values())
            )
        return self.get()
