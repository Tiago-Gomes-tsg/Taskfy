from __future__ import annotations

from collections.abc import Iterable

from taskfy.core.models.entities import (
    MoneyBill,
    MoneyEntry,
    MoneyGoal,
    MoneyMove,
    MoneyPlace,
    MoneySaving,
)
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

TABLES = {
    "money_entries": MoneyEntry, "money_bills": MoneyBill, "money_goals": MoneyGoal, "money_savings": MoneySaving,
    "money_places": MoneyPlace, "money_moves": MoneyMove,
}  # fmt: skip


class MoneyRepository(BaseRepository):
    """Entries, bills to pay, goals, what was put in each goal, and where the money is."""

    def _all(self, table: str, ending: str = "", *values) -> list:
        with self.scope() as connection:
            return [TABLES[table].from_row(row) for row in connection.execute(f"SELECT * FROM {table} {ending}", values)]

    def save(self, table: str, row_id: int | None, **values) -> int:
        [saved] = self.save_all(table, [(row_id, values)])
        return saved

    def save_all(self, table: str, rows: Iterable[tuple[int | None, dict]]) -> list[int]:
        """All or nothing: a statement is never left half imported."""
        assert table in TABLES
        now, saved = utc_now_iso(), []
        with self.scope() as connection:
            for row_id, values in rows:
                values = {**values, "updated_at": now}
                if row_id is None:
                    values.setdefault("created_at", now)
                    marks = ", ".join("?" * len(values))
                    sql = f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})"
                    saved.append(int(connection.execute(sql, tuple(values.values())).lastrowid))
                else:
                    names = ", ".join(f"{name} = ?" for name in values)
                    connection.execute(f"UPDATE {table} SET {names} WHERE id = ?", (*values.values(), row_id))
                    saved.append(row_id)
        return saved

    def delete(self, table: str, row_id: int) -> None:
        assert table in TABLES
        with self.scope() as connection:
            connection.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))

    def entries(self, first: str = "", last: str = "9999") -> list[MoneyEntry]:
        """The visible ones, from the newest to the oldest."""
        return self._all(
            "money_entries", "WHERE hidden_at IS NULL AND day BETWEEN ? AND ? ORDER BY day DESC, id DESC", first, last
        )

    def every_entry(self) -> list[MoneyEntry]:
        """With the hidden ones, from the oldest to the newest."""
        return self._all("money_entries", "ORDER BY day, id")

    def bills(self) -> list[MoneyBill]:
        return self._all("money_bills", "ORDER BY due, id")

    def goals(self) -> list[MoneyGoal]:
        return self._all("money_goals", "ORDER BY fold(name)")

    def savings(self) -> list[MoneySaving]:
        return self._all("money_savings", "ORDER BY day, id")

    def places(self) -> list[MoneyPlace]:
        return self._all("money_places", "ORDER BY fold(name), id")

    def moves(self) -> list[MoneyMove]:
        return self._all("money_moves", "ORDER BY day, id")

    def remove_goal(self, goal_id: int) -> None:
        """What the goal had in a place stays there: only the plan ends, not the money."""
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO money_moves (place_id, kind, cents, day, note, created_at, updated_at) "
                "SELECT place_id, 'move', cents, day, note, created_at, ? FROM money_savings "
                "WHERE goal_id = ? AND place_id IS NOT NULL",
                (utc_now_iso(), goal_id),
            )
            connection.execute("DELETE FROM money_goals WHERE id = ?", (goal_id,))
