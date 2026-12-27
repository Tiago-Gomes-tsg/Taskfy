from __future__ import annotations

import atexit
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from taskfy.core.database.schema import (
    DEFAULT_CATEGORIES,
    DEFAULT_PRIORITIES,
    DEFAULT_TEMPLATES,
    NEW_COLUMNS,
    SCHEMA_SQL,
)
from taskfy.core.text import fold
from taskfy.core.time_utils import utc_now_iso


def connect(db_path: Path) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix" and not db_path.exists():
            os.close(os.open(db_path, os.O_CREAT | os.O_WRONLY, 0o600))
    # Only one thread uses it at a time, but not always the same one.
    connection = sqlite3.connect(db_path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.create_function("fold", 1, fold, deterministic=True)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


class _Idle:
    """Open connections waiting for the next use.

    Opening the file takes longer than most queries, and closing the last connection writes the whole log back
    to the disk. One screen makes dozens of queries, so doing both every time stopped the interface.
    """

    KEEP = 4

    def __init__(self):
        self._lock = threading.Lock()
        self._found: dict[Path, list[sqlite3.Connection]] = {}

    def take(self, db_path: Path) -> sqlite3.Connection | None:
        with self._lock:
            waiting = self._found.get(db_path)
            return waiting.pop() if waiting else None

    def give(self, db_path: Path, connection: sqlite3.Connection) -> None:
        with self._lock:
            waiting = self._found.setdefault(db_path, [])
            if len(waiting) < self.KEEP:
                waiting.append(connection)
                return
        connection.close()

    def close(self, db_path: Path | None = None) -> None:
        with self._lock:
            paths = [db_path] if db_path else list(self._found)
            closing = [connection for path in paths for connection in self._found.pop(path, [])]
        for connection in closing:
            connection.close()


_idle = _Idle()
close_connections = _idle.close  # For when the file itself will be replaced or removed.
atexit.register(close_connections)


@contextmanager
def connection_scope(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = _idle.take(db_path) or connect(db_path)
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        connection.close()
        raise
    _idle.give(db_path, connection)


def initialize_database(db_path: Path, *, seed_sample_data: bool = True) -> None:
    with connection_scope(db_path) as connection:
        connection.executescript(SCHEMA_SQL)
        _add_new_columns(connection)
        _seed_defaults(connection, seed_sample_data=seed_sample_data)


def _add_new_columns(connection: sqlite3.Connection) -> None:
    """Columns that a file from an older version, or an older backup, does not have yet."""
    for table, column, kind in NEW_COLUMNS:
        if column not in {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def _seed_defaults(connection: sqlite3.Connection, *, seed_sample_data: bool) -> None:
    now = utc_now_iso()
    profile_exists = connection.execute("SELECT 1 FROM local_profile WHERE id = 1").fetchone()
    if not profile_exists:
        connection.execute(
            """
            INSERT INTO local_profile (id, name, theme_preference, created_at, updated_at)
            VALUES (1, 'Usuário Taskfy', 'dark', ?, ?)
            """,
            (now, now),
        )

    category_count = connection.execute("SELECT COUNT(*) AS count FROM categories").fetchone()["count"]
    if category_count == 0:
        for position, (name, color, icon_name) in enumerate(DEFAULT_CATEGORIES):
            connection.execute(
                """
                INSERT INTO categories (name, color, icon_name, position, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, color, icon_name, position, now, now),
            )

    priority_count = connection.execute("SELECT COUNT(*) AS count FROM priorities").fetchone()["count"]
    if priority_count == 0:
        for position, (name, color, weight, description, icon_name) in enumerate(DEFAULT_PRIORITIES):
            connection.execute(
                """
                INSERT INTO priorities
                    (name, color, weight, description, icon_name, position, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, color, weight, description, icon_name, position, now, now),
            )

    template_count = connection.execute("SELECT COUNT(*) AS count FROM task_templates").fetchone()["count"]
    if template_count == 0:
        for name, title, description, estimated_minutes in DEFAULT_TEMPLATES:
            connection.execute(
                """
                INSERT INTO task_templates
                    (name, title, description, estimated_minutes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, title, description, estimated_minutes, now, now),
            )

    if seed_sample_data:
        _seed_sample_tasks(connection, now)


def _seed_sample_tasks(connection: sqlite3.Connection, now: str) -> None:
    already_seeded = connection.execute(
        "SELECT 1 FROM app_settings WHERE key = 'onboarding.sample_tasks.seeded'"
    ).fetchone()
    if already_seeded:
        return
    task_count = connection.execute("SELECT COUNT(*) AS count FROM tasks").fetchone()["count"]
    if task_count:
        connection.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES ('onboarding.sample_tasks.seeded', 'skipped_existing_tasks', ?)
            """,
            (now,),
        )
        return

    category_ids = {
        row["name"]: row["id"] for row in connection.execute("SELECT id, name FROM categories")
    }
    priority_ids = {
        row["name"]: row["id"] for row in connection.execute("SELECT id, name FROM priorities")
    }
    samples = [
        {
            "title": "Bem-vindo ao Taskfy",
            "description": "Clique nesta tarefa para ver detalhes, subtarefas e notas. Depois que entender o fluxo, pode apagar este tutorial.",
            "category": "Pessoal",
            "priority": "Alta",
            "icon_name": "tasks",
            "estimated_minutes": 10,
            "notes": "Dica: use Ctrl+K para abrir a paleta de comandos.",
            "subtasks": [
                "Abrir esta tarefa",
                "Marcar uma subtarefa como concluída",
                "Experimentar o botão de foco",
            ],
        },
        {
            "title": "Organize uma tarefa real",
            "description": "Crie uma tarefa sua, escolha categoria e prioridade e teste as visões Lista, Kanban e Tabela.",
            "category": "Projetos",
            "priority": "Sem prioridade",
            "icon_name": "kanban",
            "estimated_minutes": 25,
            "notes": "Atalho: na página Hoje, escreva \"Pagar luz amanhã 18h #casa\" e tecle Enter.",
            "subtasks": [
                "Criar uma nova tarefa",
                "Mover no Kanban",
                "Concluir ou arquivar quando terminar",
            ],
        },
        {
            "title": "Configure notificações e segundo plano",
            "description": "Abra Configurações > Avisos e segundo plano para decidir se o Taskfy continua ligado quando a janela é fechada.",
            "category": "Casa",
            "priority": "Baixa",
            "icon_name": "notification",
            "estimated_minutes": 5,
            "notes": "Por padrão ele continua no ícone ao lado do relógio, para o celular não perder a conexão. Lá também dá para sair de verdade.",
            "subtasks": [
                "Abrir Configurações",
                "Revisar Segundo plano",
                "Ajustar antecedência das notificações",
            ],
        },
        {
            "title": "Explore recursos opcionais",
            "description": "A Google Agenda, o Gmail e o Drive são opcionais. A conexão fica em Agenda e e-mails.",
            "category": "Estudos",
            "priority": "Sem prioridade",
            "icon_name": "calendar",
            "estimated_minutes": 15,
            "notes": "Nada disso é necessário para usar tarefas, foco, livros, músicas, flashcards e backups locais.",
            "subtasks": [
                "Conhecer a Estante e a página Estudar",
                "Abrir Conta para ver como conectar o Google",
                "Usar Backup para criar uma cópia local",
            ],
        },
    ]
    for position, sample in enumerate(samples):
        cursor = connection.execute(
            """
            INSERT INTO tasks
                (title, description, status, category_id, priority_id, icon_name,
                 due_type, estimated_minutes, timer_enabled, notes, created_at, updated_at)
            VALUES (?, ?, 'todo', ?, ?, ?, 'none', ?, 1, ?, ?, ?)
            """,
            (
                sample["title"],
                sample["description"],
                category_ids.get(sample["category"]),
                priority_ids.get(sample["priority"]),
                sample["icon_name"],
                sample["estimated_minutes"],
                sample["notes"],
                now,
                now,
            ),
        )
        task_id = int(cursor.lastrowid)
        for sub_position, title in enumerate(sample["subtasks"]):
            connection.execute(
                """
                INSERT INTO subtasks (task_id, title, completed, position)
                VALUES (?, ?, 0, ?)
                """,
                (task_id, title, sub_position),
            )
        connection.execute(
            """
            INSERT INTO activity_log (action, entity_type, entity_id, details, created_at)
            VALUES ('created', 'task', ?, ?, ?)
            """,
            (task_id, f"Tutorial inicial #{position + 1}", now),
        )

    connection.execute(
        """
        INSERT INTO app_settings (key, value, updated_at)
        VALUES ('onboarding.sample_tasks.seeded', 'true', ?)
        """,
        (now,),
    )
