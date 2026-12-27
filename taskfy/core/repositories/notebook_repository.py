from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict

from taskfy.core.models.entities import Citation, Notebook, NotebookEntry, NotebookSource
from taskfy.core.notebook_text import Passage
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

NOTEBOOKS = """
    SELECT n.*, (SELECT COUNT(*) FROM notebook_sources s WHERE s.notebook_id = n.id) AS source_count
    FROM notebooks n
"""
CITATION = "SELECT p.rowid AS id, p.text, p.place, s.title, s.id AS source_id"


class NotebookRepository(BaseRepository):
    """Notebooks, the text of their sources, and what was asked or written in them."""

    def create(self, name: str) -> Notebook:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                "INSERT INTO notebooks (name, created_at, updated_at) VALUES (?, ?, ?)", (name, now, now)
            )
            notebook_id = int(cursor.lastrowid)
        notebook = self.get(notebook_id)
        assert notebook is not None
        return notebook

    def get(self, notebook_id: int) -> Notebook | None:
        with self.scope() as connection:
            row = connection.execute(f"{NOTEBOOKS} WHERE n.id = ?", (notebook_id,)).fetchone()
        return Notebook.from_row(row) if row else None

    def list_all(self) -> list[Notebook]:
        with self.scope() as connection:
            rows = connection.execute(f"{NOTEBOOKS} ORDER BY n.updated_at DESC, n.id DESC").fetchall()
        return [Notebook.from_row(row) for row in rows]

    def rename(self, notebook_id: int, name: str) -> None:
        with self.scope() as connection:
            connection.execute("UPDATE notebooks SET name = ? WHERE id = ?", (name, notebook_id))

    def delete(self, notebook_id: int) -> None:
        with self.scope() as connection:
            # A search table takes no part in ON DELETE CASCADE.
            connection.execute(
                "DELETE FROM notebook_passages WHERE source_id IN"
                " (SELECT id FROM notebook_sources WHERE notebook_id = ?)",
                (notebook_id,),
            )
            connection.execute("DELETE FROM notebooks WHERE id = ?", (notebook_id,))

    # Sources

    def add_source(
        self, notebook_id: int, title: str, kind: str, passages: Iterable[Passage], *, for_ai: bool = True, material: str = ""
    ) -> NotebookSource:
        now = utc_now_iso()
        with self.scope() as connection:
            source_id = int(
                connection.execute(
                    "INSERT INTO notebook_sources (notebook_id, title, kind, created_at, for_ai, material)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (notebook_id, title, kind, now, int(for_ai), material),
                ).lastrowid
            )
            connection.executemany(
                "INSERT INTO notebook_passages (text, place, source_id) VALUES (?, ?, ?)",
                [(item.text, item.place, source_id) for item in passages],
            )
            connection.execute("UPDATE notebooks SET updated_at = ? WHERE id = ?", (now, notebook_id))
            row = connection.execute("SELECT * FROM notebook_sources WHERE id = ?", (source_id,)).fetchone()
        return NotebookSource.from_row(row)

    def sources(self, notebook_id: int) -> list[NotebookSource]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM notebook_sources WHERE notebook_id = ? ORDER BY id", (notebook_id,)
            ).fetchall()
        return [NotebookSource.from_row(row) for row in rows]

    def replace_passages(self, source_id: int, passages: list[Passage]) -> None:
        """Keep the source with a newer text, when it is not the one already here."""
        fresh = [(item.text, item.place) for item in passages]
        with self.scope() as connection:
            rows = connection.execute("SELECT text, place FROM notebook_passages WHERE source_id = ? ORDER BY rowid", (source_id,))
            if [(row["text"], row["place"]) for row in rows] == fresh:
                return
            connection.execute("DELETE FROM notebook_passages WHERE source_id = ?", (source_id,))
            connection.executemany(
                "INSERT INTO notebook_passages (text, place, source_id) VALUES (?, ?, ?)", [(*item, source_id) for item in fresh]
            )

    def delete_source(self, source_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM notebook_passages WHERE source_id = ?", (source_id,))
            connection.execute("DELETE FROM notebook_sources WHERE id = ?", (source_id,))

    def set_for_ai(self, source_id: int, allowed: bool) -> None:
        with self.scope() as connection:
            connection.execute("UPDATE notebook_sources SET for_ai = ? WHERE id = ?", (int(allowed), source_id))

    def set_material_for_ai(self, material: str, allowed: bool) -> None:
        with self.scope() as connection:
            connection.execute("UPDATE notebook_sources SET for_ai = ? WHERE material = ?", (int(allowed), material))

    def study_days(self, notebook_id: int) -> set[str]:
        """Local days with a class seen or a homework done."""
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT date(seen_at, 'localtime') AS day FROM study_materials WHERE notebook_id = ? AND seen_at IS NOT NULL"
                " UNION SELECT date(t.completed_at, 'localtime') FROM study_homework h JOIN tasks t ON t.id = h.task_id"
                " WHERE h.notebook_id = ? AND t.completed_at IS NOT NULL",
                (notebook_id, notebook_id),
            ).fetchall()
        return {row["day"] for row in rows if row["day"]}

    # Passages

    def search(self, notebook_id: int, terms: str, limit: int, *, for_ai: bool = False) -> list[Citation]:
        with self.scope() as connection:
            rows = connection.execute(
                f"{CITATION} FROM notebook_passages p JOIN notebook_sources s ON s.id = p.source_id"
                " WHERE notebook_passages MATCH ? AND s.notebook_id = ? AND s.for_ai >= ?"
                " ORDER BY bm25(notebook_passages) LIMIT ?",
                (terms, notebook_id, int(for_ai), limit),
            ).fetchall()
        return [Citation.from_row(row) for row in rows]

    def passages(self, notebook_id: int, *, for_ai: bool = False) -> list[Citation]:
        with self.scope() as connection:
            rows = connection.execute(
                f"{CITATION} FROM notebook_passages p JOIN notebook_sources s ON s.id = p.source_id"
                " WHERE s.notebook_id = ? AND s.for_ai >= ? ORDER BY p.rowid",
                (notebook_id, int(for_ai)),
            ).fetchall()
        return [Citation.from_row(row) for row in rows]

    def around(self, citation: Citation) -> list[str]:
        """The passage with the one before and the one after. Empty when the source is gone."""
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT rowid AS id, text FROM notebook_passages WHERE rowid BETWEEN ? AND ? AND source_id = ?"
                " ORDER BY rowid",
                (citation.id - 1, citation.id + 1, citation.source_id),
            ).fetchall()
        # The number may belong to another text after a source is removed and added again.
        if not any(row["id"] == citation.id and row["text"] == citation.text for row in rows):
            return []
        return [row["text"] for row in rows]

    # Entries

    def add_entry(
        self, notebook_id: int, kind: str, title: str, body: str, citations: Iterable[Citation] = ()
    ) -> NotebookEntry:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                "INSERT INTO notebook_entries (notebook_id, kind, title, body, citations, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (notebook_id, kind, title, body, json.dumps([asdict(item) for item in citations]), now),
            )
            connection.execute("UPDATE notebooks SET updated_at = ? WHERE id = ?", (now, notebook_id))
            row = connection.execute(
                "SELECT * FROM notebook_entries WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return NotebookEntry.from_row(row)

    def update_entry(self, entry_id: int, title: str, body: str) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE notebook_entries SET title = ?, body = ? WHERE id = ?", (title, body, entry_id)
            )

    def entries(self, notebook_id: int) -> list[NotebookEntry]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM notebook_entries WHERE notebook_id = ? ORDER BY id DESC", (notebook_id,)
            ).fetchall()
        return [NotebookEntry.from_row(row) for row in rows]

    def delete_entry(self, entry_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM notebook_entries WHERE id = ?", (entry_id,))
