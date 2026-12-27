from __future__ import annotations

import csv
import json
from pathlib import Path

from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import utc_now_iso


class ExportService:
    def __init__(self, tasks: TaskRepository):
        self.tasks = tasks

    def export_csv(self, output_path: Path, task_ids: list[int] | None = None) -> Path:
        rows = self.tasks.export_rows(task_ids)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", newline="", encoding="utf-8") as file:
            if not rows:
                file.write("")
                return output_path
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({key: _plain(value) for key, value in row.items()} for row in rows)
        return output_path

    def export_json(self, output_path: Path, task_ids: list[int] | None = None) -> Path:
        rows = self.tasks.export_rows(task_ids)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        return output_path

    def export_simple_report(self, output_path: Path) -> Path:
        rows = self.tasks.export_rows()
        pending = sum(1 for row in rows if row["status"] not in {"done", "archived"})
        done = sum(1 for row in rows if row["status"] == "done")
        lines = [
            "Taskfy - relatório simples",
            f"Gerado em: {utc_now_iso()}",
            f"Total de tarefas: {len(rows)}",
            f"Pendentes: {pending}",
            f"Concluídas: {done}",
            "",
            "Tarefas:",
        ]
        lines.extend(f"- [{row['status']}] {row['title']}" for row in rows)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n".join(lines), encoding="utf-8")
        return output_path


def _plain(value: object) -> object:
    """A spreadsheet runs a cell that begins like this as a formula."""
    return f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
