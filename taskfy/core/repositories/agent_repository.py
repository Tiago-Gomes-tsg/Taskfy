from __future__ import annotations

from taskfy.core.models.entities import AgentMessage, AgentProject, AgentThread
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class AgentRepository(BaseRepository):
    # Projects

    def list_projects(self) -> list[AgentProject]:
        with self.scope() as connection:
            rows = connection.execute("SELECT * FROM agent_projects ORDER BY name COLLATE NOCASE").fetchall()
        return [AgentProject.from_row(row) for row in rows]

    def get_project(self, project_id: int) -> AgentProject | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM agent_projects WHERE id = ?", (project_id,)).fetchone()
        return AgentProject.from_row(row) if row else None

    def save_project(self, project_id: int | None, name: str, folder: str, instructions: str, agent: str = "") -> int:
        with self.scope() as connection:
            if project_id is None:
                cursor = connection.execute(
                    "INSERT INTO agent_projects (name, folder, instructions, agent, created_at) VALUES (?, ?, ?, ?, ?)",
                    (name, folder, instructions, agent, utc_now_iso()),
                )
                return int(cursor.lastrowid)
            connection.execute(
                "UPDATE agent_projects SET name = ?, folder = ?, instructions = ?, agent = ? WHERE id = ?",
                (name, folder, instructions, agent, project_id),
            )
        return project_id

    def delete_project(self, project_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM agent_projects WHERE id = ?", (project_id,))

    # Threads

    def list_threads(self) -> list[AgentThread]:
        with self.scope() as connection:
            rows = connection.execute("SELECT * FROM agent_threads ORDER BY updated_at DESC, id DESC").fetchall()
        return [AgentThread.from_row(row) for row in rows]

    def get_thread(self, thread_id: int) -> AgentThread | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM agent_threads WHERE id = ?", (thread_id,)).fetchone()
        return AgentThread.from_row(row) if row else None

    def create_thread(self, project_id: int | None, engine: str, title: str, model: str, mode: str, agent: str = "", light: bool = False) -> int:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                """
                INSERT INTO agent_threads (project_id, engine, title, model, mode, agent, light, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, engine, title, model, mode, agent, int(light), now, now),
            )
        return int(cursor.lastrowid)

    def update_thread(self, thread_id: int, **changes: str | int | None) -> None:
        allowed = {"project_id", "agent", "title", "session_id", "model", "mode", "light", "usage_total", "updated_at"}
        columns = [name for name in changes if name in allowed]
        with self.scope() as connection:
            connection.execute(
                f"UPDATE agent_threads SET {', '.join(f'{name} = ?' for name in columns)} WHERE id = ?",
                (*(changes[name] for name in columns), thread_id),
            )

    def delete_thread(self, thread_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM agent_threads WHERE id = ?", (thread_id,))

    # Messages

    def list_messages(self, thread_id: int) -> list[AgentMessage]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM agent_messages WHERE thread_id = ? ORDER BY id", (thread_id,)
            ).fetchall()
        return [AgentMessage.from_row(row) for row in rows]

    def add_message(self, thread_id: int, role: str, text: str, detail: str = "") -> int:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                "INSERT INTO agent_messages (thread_id, role, text, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                (thread_id, role, text, detail, now),
            )
            connection.execute("UPDATE agent_threads SET updated_at = ? WHERE id = ?", (now, thread_id))
        return int(cursor.lastrowid)

    def add_messages(self, thread_id: int, messages: list[tuple[str, str, str]]) -> None:
        """Role, text and detail of the messages of a conversation that began somewhere else."""
        now = utc_now_iso()
        with self.scope() as connection:
            connection.executemany(
                "INSERT INTO agent_messages (thread_id, role, text, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                [(thread_id, *message, now) for message in messages],
            )

    def update_message(self, message_id: int, text: str, detail: str) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE agent_messages SET text = ?, detail = ? WHERE id = ?", (text, detail, message_id)
            )

    # Usage

    def add_usage(
        self,
        thread_id: int | None,
        engine: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        cost_usd: float | None,
    ) -> None:
        with self.scope() as connection:
            connection.execute(
                """
                INSERT INTO agent_usage
                    (thread_id, engine, model, input_tokens, output_tokens, cached_tokens, cost_usd, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (thread_id, engine, model, input_tokens, output_tokens, cached_tokens, cost_usd, utc_now_iso()),
            )

    def usage_since(self, moment: str) -> list[dict]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT usage.*, threads.title AS thread_title, projects.name AS project_name
                FROM agent_usage AS usage
                LEFT JOIN agent_threads AS threads ON threads.id = usage.thread_id
                LEFT JOIN agent_projects AS projects ON projects.id = threads.project_id
                WHERE usage.created_at >= ?
                ORDER BY usage.id
                """,
                (moment,),
            ).fetchall()
        return [dict(row) for row in rows]
