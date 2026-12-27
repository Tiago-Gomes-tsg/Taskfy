from __future__ import annotations

from taskfy.core.models.entities import AchievementGoal
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class AchievementRepository(BaseRepository):
    def goals(self) -> list[AchievementGoal]:
        with self.scope() as connection:
            rows = connection.execute("SELECT * FROM achievements ORDER BY created_at, id")
            return [AchievementGoal.from_row(row) for row in rows]

    def add(self, **values) -> int:
        now = utc_now_iso()
        values |= {"created_at": now, "updated_at": now}
        with self.scope() as connection:
            cursor = connection.execute(
                f"INSERT INTO achievements ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                tuple(values.values()),
            )
            return int(cursor.lastrowid)

    def change(self, goal_id: int, **values) -> None:
        values |= {"updated_at": utc_now_iso()}
        with self.scope() as connection:
            connection.execute(
                f"UPDATE achievements SET {', '.join(f'{name} = ?' for name in values)} WHERE id = ?",
                (*values.values(), goal_id),
            )

    def rename_subject(self, area: str, old: str, new: str) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE achievements SET subject = ?, updated_at = ? WHERE area = ? AND fold(subject) = fold(?)",
                (new, utc_now_iso(), area, old),
            )

    def remove(self, goal_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM achievements WHERE id = ?", (goal_id,))
