from __future__ import annotations

from collections.abc import Iterable

from taskfy.core.enums import SyncStatus, TaskStatus
from taskfy.core.models.entities import Task
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.text import fold
from taskfy.core.time_utils import utc_now_iso

TASK_SELECT = """
SELECT
    t.*,
    c.name AS category_name,
    c.color AS category_color,
    p.name AS priority_name,
    p.color AS priority_color,
    p.weight AS priority_weight,
    (SELECT COUNT(*) FROM subtasks s WHERE s.task_id = t.id) AS subtask_count,
    (SELECT COUNT(*) FROM subtasks s WHERE s.task_id = t.id AND s.completed = 1) AS completed_subtask_count,
    tbl.book_id AS linked_book_id,
    b.title AS linked_book_title,
    b.kind AS linked_book_kind
FROM tasks t
LEFT JOIN categories c ON c.id = t.category_id
LEFT JOIN priorities p ON p.id = t.priority_id
LEFT JOIN task_book_links tbl ON tbl.task_id = t.id
LEFT JOIN books b ON b.id = tbl.book_id
"""


_DUE = "COALESCE(t.due_datetime, t.end_datetime)"
# When a task is to be done, the same rule as when_of in time_utils.py: a task for the whole day (23:59) that has a time to
# begin on that day is at that time.
WHEN = (
    f"datetime(CASE WHEN strftime('%H:%M', {_DUE}, 'localtime') = '23:59' "
    f"AND date(t.start_datetime, 'localtime') = date({_DUE}, 'localtime') THEN t.start_datetime ELSE {_DUE} END)"
)


class TaskRepository(BaseRepository):
    def list_tasks(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        category_id: int | None = None,
        priority_id: int | None = None,
        include_deleted: bool = False,
        only_deleted: bool = False,
        sort_by: str = "priority",
        limit: int | None = None,
    ) -> list[Task]:
        clauses: list[str] = []
        params: list[object] = []

        if only_deleted:
            clauses.append("t.deleted_at IS NOT NULL")
        elif not include_deleted:
            clauses.append("t.deleted_at IS NULL")

        if search:
            clauses.append("(fold(t.title) LIKE ? OR fold(t.description) LIKE ? OR fold(t.notes) LIKE ?)")
            term = f"%{fold(search)}%"
            params.extend([term, term, term])
        if status:
            clauses.append("t.status = ?")
            params.append(status)
        if category_id:
            clauses.append("t.category_id = ?")
            params.append(category_id)
        if priority_id:
            clauses.append("t.priority_id = ?")
            params.append(priority_id)

        order_by = {
            "priority_smart": (
                "CASE t.status "
                "WHEN 'in_progress' THEN 0 "
                "WHEN 'todo' THEN 1 "
                "WHEN 'paused' THEN 2 "
                "WHEN 'done' THEN 3 "
                "ELSE 4 END ASC, "
                "COALESCE(p.weight, -1) DESC, "
                f"{WHEN} IS NULL ASC, "
                f"{WHEN} ASC, "
                "t.created_at ASC"
            ),
            "priority": (
                "COALESCE(p.weight, -1) DESC, "
                f"{WHEN} IS NULL ASC, "
                f"{WHEN} ASC, "
                "t.created_at ASC"
            ),
            "due": (
                f"{WHEN} IS NULL ASC, "
                f"{WHEN} ASC, "
                "COALESCE(p.weight, -1) DESC, t.created_at DESC"
            ),
            "created": "t.created_at DESC",
            "created_oldest": "t.created_at ASC",
            "updated": "t.updated_at DESC",
            "title": "fold(t.title) ASC",
        }.get(sort_by, "COALESCE(p.weight, -1) DESC, t.updated_at DESC")

        sql = TASK_SELECT
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += f" ORDER BY {order_by}"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)

        with self.scope() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [Task.from_row(row) for row in rows]

    def get(self, task_id: int, *, include_deleted: bool = True) -> Task | None:
        sql = TASK_SELECT + " WHERE t.id = ?"
        params: list[object] = [task_id]
        if not include_deleted:
            sql += " AND t.deleted_at IS NULL"
        with self.scope() as connection:
            row = connection.execute(sql, params).fetchone()
        return Task.from_row(row) if row else None

    def create(self, data: dict) -> Task:
        now = utc_now_iso()
        fields = {
            "title": data["title"],
            "description": data.get("description", ""),
            "status": data.get("status", TaskStatus.TODO.value),
            "category_id": data.get("category_id"),
            "priority_id": data.get("priority_id"),
            "icon_name": data.get("icon_name") or "tasks",
            "image_path": data.get("image_path"),
            "due_type": data.get("due_type", "none"),
            "start_datetime": data.get("start_datetime"),
            "end_datetime": data.get("end_datetime"),
            "due_datetime": data.get("due_datetime"),
            "estimated_minutes": data.get("estimated_minutes"),
            "actual_minutes": data.get("actual_minutes", 0),
            "timer_enabled": int(bool(data.get("timer_enabled", False))),
            "recurrence_rule": data.get("recurrence_rule"),
            "notes": data.get("notes", ""),
            "created_at": now,
            "updated_at": now,
            "completed_at": data.get("completed_at"),
            "archived_at": data.get("archived_at"),
            "deleted_at": data.get("deleted_at"),
            "google_calendar_event_id": data.get("google_calendar_event_id"),
            "sync_enabled": int(bool(data.get("sync_enabled", False))),
            "sync_status": data.get("sync_status", SyncStatus.LOCAL_ONLY.value),
        }
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        with self.scope() as connection:
            cursor = connection.execute(
                f"INSERT INTO tasks ({columns}) VALUES ({placeholders})", tuple(fields.values())
            )
            task_id = int(cursor.lastrowid)
        task = self.get(task_id)
        assert task is not None
        return task

    def update(self, task_id: int, data: dict) -> Task | None:
        allowed = {
            "title",
            "description",
            "status",
            "category_id",
            "priority_id",
            "icon_name",
            "image_path",
            "due_type",
            "start_datetime",
            "end_datetime",
            "due_datetime",
            "estimated_minutes",
            "actual_minutes",
            "timer_enabled",
            "recurrence_rule",
            "notes",
            "completed_at",
            "archived_at",
            "deleted_at",
            "google_calendar_event_id",
            "sync_enabled",
            "sync_status",
        }
        changes = {key: value for key, value in data.items() if key in allowed}
        if "timer_enabled" in changes:
            changes["timer_enabled"] = int(bool(changes["timer_enabled"]))
        if "sync_enabled" in changes:
            changes["sync_enabled"] = int(bool(changes["sync_enabled"]))
        changes["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{key} = ?" for key in changes)
        params = list(changes.values()) + [task_id]
        with self.scope() as connection:
            connection.execute(f"UPDATE tasks SET {assignments} WHERE id = ?", params)
        return self.get(task_id)

    def update_status(self, task_id: int, status: str) -> Task | None:
        now = utc_now_iso()
        data: dict[str, object] = {"status": status, "completed_at": None, "archived_at": None}
        if status == TaskStatus.DONE.value:
            data["completed_at"] = now
        if status == TaskStatus.ARCHIVED.value:
            data["archived_at"] = now
            # Archiving a finished task must not erase it from the history.
            data.pop("completed_at")
        return self.update(task_id, data)

    def soft_delete(self, task_id: int) -> Task | None:
        return self.update(task_id, {"deleted_at": utc_now_iso()})

    def restore(self, task_id: int) -> Task | None:
        task = self.get(task_id)
        if not task:
            return None
        changes: dict[str, object] = {"deleted_at": None}
        if task.status == TaskStatus.ARCHIVED.value:
            changes |= {"status": TaskStatus.TODO.value, "archived_at": None, "completed_at": None}
        return self.update(task_id, changes)

    def permanent_delete(self, task_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def add_actual_seconds(self, task_id: int, seconds: int) -> None:
        minutes = max(1, round(seconds / 60)) if seconds > 0 else 0
        with self.scope() as connection:
            connection.execute(
                """
                UPDATE tasks
                SET actual_minutes = actual_minutes + ?, updated_at = ?
                WHERE id = ?
                """,
                (minutes, utc_now_iso(), task_id),
            )

    def count_by_status(self) -> dict[str, int]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM tasks
                WHERE deleted_at IS NULL
                GROUP BY status
                """
            ).fetchall()
        return {row["status"]: row["count"] for row in rows}

    def upcoming(self, limit: int) -> list[Task]:
        """Open tasks, those with the nearest date first."""
        with self.scope() as connection:
            rows = connection.execute(
                TASK_SELECT
                + f"""
                WHERE t.deleted_at IS NULL AND t.status NOT IN ('done', 'archived')
                ORDER BY {WHEN} IS NULL ASC, {WHEN} ASC,
                    COALESCE(p.weight, -1) DESC, t.id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [Task.from_row(row) for row in rows]

    def overdue_tasks(self, now_iso: str) -> list[Task]:
        with self.scope() as connection:
            rows = connection.execute(
                TASK_SELECT
                + """
                WHERE t.deleted_at IS NULL
                  AND t.status NOT IN ('done', 'archived')
                  AND COALESCE(t.due_datetime, t.end_datetime) IS NOT NULL
                  AND datetime(COALESCE(t.due_datetime, t.end_datetime)) < datetime(?)
                ORDER BY datetime(COALESCE(t.due_datetime, t.end_datetime)) ASC
                """,
                (now_iso,),
            ).fetchall()
        return [Task.from_row(row) for row in rows]

    def export_rows(self, task_ids: Iterable[int] | None = None) -> list[dict]:
        params: list[object] = []
        sql = TASK_SELECT + " WHERE t.deleted_at IS NULL"
        if task_ids:
            ids = list(task_ids)
            sql += " AND t.id IN (" + ", ".join("?" for _ in ids) + ")"
            params.extend(ids)
        sql += " ORDER BY t.updated_at DESC"
        with self.scope() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
