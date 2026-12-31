from __future__ import annotations

from taskfy.core.models.entities import (
    GymDay,
    GymEnd,
    GymExercise,
    GymItem,
    GymLoad,
    GymOption,
    GymSet,
    GymWorkout,
)
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

# With how each weight was told: its own way, when it has one, or the one of the exercise.
WEIGHTS = (
    "SELECT done.*, CASE done.counts WHEN '' THEN exercise.counts WHEN '-' THEN '' ELSE done.counts END AS counted "
    "FROM {} done JOIN gym_exercises exercise ON exercise.id = done.exercise_id"
)
SETS, LOADS = WEIGHTS.format("gym_sets"), WEIGHTS.format("gym_loads")


class GymRepository(BaseRepository):
    """Exercises, the workouts that use them, and each set that was done."""

    def _all(self, entity, sql: str, *values) -> list:
        with self.scope() as connection:
            return [entity.from_row(row) for row in connection.execute(sql, values)]

    def _insert(self, table: str, values: dict) -> int:
        now = utc_now_iso()
        values = {**values, "created_at": now, "updated_at": now}
        with self.scope() as connection:
            cursor = connection.execute(
                f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                tuple(values.values()),
            )
            return int(cursor.lastrowid)

    def _update(self, table: str, row_id: int, values: dict) -> None:
        values = {**values, "updated_at": utc_now_iso()}
        with self.scope() as connection:
            connection.execute(
                f"UPDATE {table} SET {', '.join(f'{name} = ?' for name in values)} WHERE id = ?",
                (*values.values(), row_id),
            )

    def _delete(self, table: str, row_id: int) -> None:
        with self.scope() as connection:
            connection.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))

    # Exercises

    def exercises(self) -> list[GymExercise]:
        return self._all(GymExercise, "SELECT * FROM gym_exercises ORDER BY fold(name)")

    def save_exercise(self, exercise_id: int | None, **values) -> int:
        if exercise_id is None:
            return self._insert("gym_exercises", values)
        self._update("gym_exercises", exercise_id, values)
        return exercise_id

    def delete_exercise(self, exercise_id: int) -> None:
        self._delete("gym_exercises", exercise_id)

    # Workouts

    def workouts(self) -> list[GymWorkout]:
        return self._all(GymWorkout, "SELECT * FROM gym_workouts ORDER BY fold(name)")

    def save_workout(self, workout_id: int | None, **values) -> int:
        if workout_id is None:
            return self._insert("gym_workouts", values)
        self._update("gym_workouts", workout_id, values)
        return workout_id

    def delete_workout(self, workout_id: int) -> None:
        self._delete("gym_workouts", workout_id)

    def items(self, workout_id: int) -> list[GymItem]:
        return self._all(
            GymItem, "SELECT * FROM gym_items WHERE workout_id = ? ORDER BY position, id", workout_id
        )

    def save_item(self, item_id: int | None, **values) -> int:
        if item_id is None:
            return self._insert("gym_items", values)
        self._update("gym_items", item_id, values)
        return item_id

    def delete_item(self, item_id: int) -> None:
        self._delete("gym_items", item_id)

    def options(self) -> list[GymOption]:
        return self._all(GymOption, "SELECT * FROM gym_options ORDER BY position, id")

    def save_option(self, option_id: int | None, **values) -> int:
        if option_id is None:
            return self._insert("gym_options", values)
        self._update("gym_options", option_id, values)
        return option_id

    def delete_option(self, option_id: int) -> None:
        self._delete("gym_options", option_id)

    # Sets

    def sets(self, exercise_id: int | None = None) -> list[GymSet]:
        """From the oldest to the newest."""
        if exercise_id is None:
            return self._all(GymSet, f"{SETS} ORDER BY done.done_at, done.id")
        return self._all(
            GymSet, f"{SETS} WHERE done.exercise_id = ? ORDER BY done.done_at, done.id", exercise_id
        )

    def sets_since(self, moment: str) -> list[GymSet]:
        return self._all(
            GymSet, f"{SETS} WHERE done.done_at >= ? ORDER BY done.done_at, done.id", moment
        )

    def save_set(self, set_id: int | None, **values) -> int:
        if set_id is None:
            return self._insert("gym_sets", values)
        self._update("gym_sets", set_id, values)
        return set_id

    def delete_set(self, set_id: int) -> None:
        self._delete("gym_sets", set_id)

    # Loads written by hand

    def loads(self, exercise_id: int | None = None) -> list[GymLoad]:
        if exercise_id is None:
            return self._all(GymLoad, f"{LOADS} ORDER BY done.day")
        return self._all(GymLoad, f"{LOADS} WHERE done.exercise_id = ? ORDER BY done.day", exercise_id)

    def save_load(self, load_id: int | None, **values) -> int:
        if load_id is None:
            return self._insert("gym_loads", values)
        self._update("gym_loads", load_id, values)
        return load_id

    def delete_load(self, load_id: int) -> None:
        self._delete("gym_loads", load_id)

    def mark_weights(self, exercise_id: int, counts: str, *, only_loose: bool) -> None:
        """How the weights already written were told. The loose ones are those that follow the exercise."""
        with self.scope() as connection:
            for table in ("gym_sets", "gym_loads"):
                connection.execute(
                    f"UPDATE {table} SET counts = ?, updated_at = ? WHERE exercise_id = ? AND counts <> ? AND (? = 0 OR counts = '')",
                    (counts, utc_now_iso(), exercise_id, counts, int(only_loose)),
                )

    # Dates that are different

    def days(self) -> list[GymDay]:
        return self._all(GymDay, "SELECT * FROM gym_days ORDER BY day")

    def save_day(self, day: str, **values) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute("INSERT OR IGNORE INTO gym_days (day, created_at, updated_at) VALUES (?, ?, ?)", (day, now, now))
            connection.execute(
                f"UPDATE gym_days SET {', '.join(f'{name} = ?' for name in values)}, updated_at = ? WHERE day = ?", (*values.values(), now, day)
            )

    def delete_day(self, day: str) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM gym_days WHERE day = ?", (day,))

    # Dates whose training is over

    def ends(self) -> list[GymEnd]:
        return self._all(GymEnd, "SELECT * FROM gym_ends ORDER BY day")

    def save_end(self, day: str, workout_id: int | None) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO gym_ends (day, workout_id, created_at, updated_at) VALUES (?, ?, ?, ?)", (day, workout_id, now, now)
            )

    def delete_end(self, day: str) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM gym_ends WHERE day = ?", (day,))

    # Photos

    def photos(self, exercise_id: int | None = None) -> dict[int, str]:
        """In base64, by exercise."""
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT exercise_id, image FROM gym_photos WHERE ? IN (0, exercise_id)", (exercise_id or 0,)
            )
            return {row["exercise_id"]: row["image"] for row in rows}

    def save_photo(self, exercise_id: int, image: str) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO gym_photos (exercise_id, image, created_at, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (exercise_id) DO UPDATE SET image = excluded.image, updated_at = excluded.updated_at",
                (exercise_id, image, now, now),
            )

    def delete_photo(self, exercise_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM gym_photos WHERE exercise_id = ?", (exercise_id,))
