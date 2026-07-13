from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from taskfy.core.database.schema import (
    DEFAULT_CATEGORIES,
    DEFAULT_PRIORITIES,
    DEFAULT_TEMPLATES,
    SCHEMA_SQL,
)
from taskfy.core.time_utils import utc_now_iso


def connect(db_path: Path) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


@contextmanager
def connection_scope(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(db_path: Path, *, seed_sample_data: bool = True) -> None:
    with connection_scope(db_path) as connection:
        connection.executescript(SCHEMA_SQL)
        _seed_defaults(connection, seed_sample_data=seed_sample_data)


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
                "Marcar uma subtarefa como concluida",
                "Experimentar o botao de foco",
            ],
        },
        {
            "title": "Organize uma tarefa real",
            "description": "Crie uma tarefa sua, escolha categoria/prioridade e teste as visoes Lista, Kanban e Tabela.",
            "category": "Projetos",
            "priority": "Sem prioridade",
            "icon_name": "kanban",
            "estimated_minutes": 25,
            "notes": "As tarefas de exemplo sao locais e apagaveis.",
            "subtasks": [
                "Criar uma nova tarefa",
                "Mover no Kanban",
                "Concluir ou arquivar quando terminar",
            ],
        },
        {
            "title": "Configure notificacoes e segundo plano",
            "description": "Abra Configuracoes > Segundo plano para decidir se o Taskfy continua na bandeja quando fechado.",
            "category": "Casa",
            "priority": "Baixa",
            "icon_name": "notification",
            "estimated_minutes": 5,
            "notes": "Por padrao o app fecha normalmente. Ative segundo plano apenas se quiser notificacoes mesmo com a janela fechada.",
            "subtasks": [
                "Abrir Configuracoes",
                "Revisar Segundo plano",
                "Ajustar antecedencia de notificacoes",
            ],
        },
        {
            "title": "Explore recursos opcionais",
            "description": "Gemini e Google Calendar sao opcionais. Cada usuario pode colocar a propria chave ou OAuth JSON dentro do app.",
            "category": "Estudos",
            "priority": "Sem prioridade",
            "icon_name": "ai",
            "estimated_minutes": 15,
            "notes": "Nada disso e necessario para usar tarefas, foco, livros, musicas, flashcards e backups locais.",
            "subtasks": [
                "Abrir IA Gemini para ver o tutorial de chave",
                "Abrir Calendario para ver o tutorial OAuth",
                "Usar Backup para criar uma copia local",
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
