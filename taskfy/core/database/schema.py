from __future__ import annotations

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS local_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL DEFAULT 'Usuário Taskfy',
    email TEXT,
    photo_path TEXT,
    theme_preference TEXT NOT NULL DEFAULT 'dark',
    privacy_mode INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL,
    icon_name TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS priorities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL,
    weight INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    icon_name TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    priority_id INTEGER REFERENCES priorities(id) ON DELETE SET NULL,
    icon_name TEXT,
    image_path TEXT,
    due_type TEXT NOT NULL DEFAULT 'none',
    start_datetime TEXT,
    end_datetime TEXT,
    due_datetime TEXT,
    estimated_minutes INTEGER,
    actual_minutes INTEGER NOT NULL DEFAULT 0,
    timer_enabled INTEGER NOT NULL DEFAULT 0,
    recurrence_rule TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    archived_at TEXT,
    deleted_at TEXT,
    google_calendar_event_id TEXT,
    sync_enabled INTEGER NOT NULL DEFAULT 0,
    sync_status TEXT NOT NULL DEFAULT 'local_only'
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_deleted ON tasks(deleted_at);
CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(due_datetime, end_datetime);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#8F8B93'
);

CREATE TABLE IF NOT EXISTS task_tags (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, tag_id)
);

CREATE TABLE IF NOT EXISTS subtasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_subtasks_task ON subtasks(task_id);

CREATE TABLE IF NOT EXISTS checklist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS focus_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    estimated_minutes INTEGER,
    elapsed_seconds INTEGER NOT NULL DEFAULT 0,
    pause_seconds INTEGER NOT NULL DEFAULT 0,
    last_paused_at TEXT,
    state TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    read_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS google_account (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    email TEXT,
    display_name TEXT,
    avatar_url TEXT,
    status TEXT NOT NULL DEFAULT 'disconnected',
    connected_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS google_sync_state (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    remote_id TEXT,
    status TEXT NOT NULL,
    last_error TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backup_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT 'local',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    checksum TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS task_attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    estimated_minutes INTEGER,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    priority_id INTEGER REFERENCES priorities(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    file_path TEXT NOT NULL,
    internal_copy INTEGER NOT NULL DEFAULT 1,
    favorite INTEGER NOT NULL DEFAULT 0,
    archived_at TEXT,
    progress_percent INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_books_kind ON books(kind);
CREATE INDEX IF NOT EXISTS idx_books_archived ON books(archived_at);

CREATE TABLE IF NOT EXISTS reading_repositories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

-- Only for books that came from a repository or that are read page by page.
CREATE TABLE IF NOT EXISTS book_sources (
    book_id INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
    repository_id INTEGER REFERENCES reading_repositories(id) ON DELETE SET NULL,
    entry_id TEXT NOT NULL DEFAULT '',
    page_index INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_book_sources_entry ON book_sources(repository_id, entry_id);

CREATE TABLE IF NOT EXISTS anime_series (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    cover_url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS anime_episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER NOT NULL REFERENCES anime_series(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    title TEXT NOT NULL,
    address TEXT NOT NULL,
    watched_at TEXT,
    position_ms INTEGER NOT NULL DEFAULT 0,
    UNIQUE (series_id, address)
);

-- What was scanned, when, and what the person declared about the target.
CREATE TABLE IF NOT EXISTS security_scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    basis TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- What was learned in the study path: "lesson:web" or "challenge:xss".
CREATE TABLE IF NOT EXISTS study_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    done INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS book_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_book_links (
    task_id INTEGER PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    location TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_task_book_links_book ON task_book_links(book_id);

CREATE TABLE IF NOT EXISTS flashcard_decks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flashcards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id INTEGER NOT NULL REFERENCES flashcard_decks(id) ON DELETE CASCADE,
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    interval_days INTEGER NOT NULL DEFAULT 0,
    due_at TEXT,
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_flashcards_deck ON flashcards(deck_id);
CREATE INDEX IF NOT EXISTS idx_flashcards_due ON flashcards(due_at, archived_at);

CREATE TABLE IF NOT EXISTS flashcard_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    flashcard_id INTEGER NOT NULL REFERENCES flashcards(id) ON DELETE CASCADE,
    rating TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notebooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notebook_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notebook_id INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notebook_sources_notebook ON notebook_sources(notebook_id);

CREATE VIRTUAL TABLE IF NOT EXISTS notebook_passages USING fts5(
    text, place UNINDEXED, source_id UNINDEXED, tokenize = "unicode61 remove_diacritics 2"
);

CREATE TABLE IF NOT EXISTS notebook_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notebook_id INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    citations TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notebook_entries_notebook ON notebook_entries(notebook_id);

CREATE TABLE IF NOT EXISTS agent_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    folder TEXT NOT NULL DEFAULT '',
    instructions TEXT NOT NULL DEFAULT '',
    agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES agent_projects(id) ON DELETE CASCADE,
    engine TEXT NOT NULL,
    title TEXT NOT NULL,
    session_id TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'ask',
    usage_total TEXT NOT NULL DEFAULT '',
    agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_threads_project ON agent_threads(project_id, updated_at);

CREATE TABLE IF NOT EXISTS agent_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER NOT NULL REFERENCES agent_threads(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_messages_thread ON agent_messages(thread_id, id);

CREATE TABLE IF NOT EXISTS agent_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER REFERENCES agent_threads(id) ON DELETE SET NULL,
    engine TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_usage_created ON agent_usage(created_at);

CREATE TABLE IF NOT EXISTS gym_exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    muscle TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'weight',
    rest_seconds INTEGER NOT NULL DEFAULT 90,
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- `weekdays` has the days of the workout, from 0 for Monday to 6: "0,3".
CREATE TABLE IF NOT EXISTS gym_workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    weekdays TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS gym_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id INTEGER NOT NULL REFERENCES gym_workouts(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES gym_exercises(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    sets INTEGER NOT NULL DEFAULT 3,
    reps INTEGER NOT NULL DEFAULT 10,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gym_items_workout ON gym_items(workout_id, position);

-- One row per set done. In an exercise measured by time, `reps` has the seconds.
CREATE TABLE IF NOT EXISTS gym_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id INTEGER NOT NULL REFERENCES gym_exercises(id) ON DELETE CASCADE,
    workout_id INTEGER REFERENCES gym_workouts(id) ON DELETE SET NULL,
    weight REAL NOT NULL DEFAULT 0,
    reps INTEGER NOT NULL,
    done_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gym_sets_exercise ON gym_sets(exercise_id, done_at);
CREATE INDEX IF NOT EXISTS idx_gym_sets_done ON gym_sets(done_at);

-- Money. Amounts are in cents, and an expense is negative. Days are local, as 2026-12-24.
-- `mark` names the same entry on every device. `bank` is the line of the statement it matches, and `bill` the bill
-- it paid. One taken from a statement is hidden instead of deleted, so that the next import does not bring it back.
CREATE TABLE IF NOT EXISTS money_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    cents INTEGER NOT NULL,
    day TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Outros',
    bank TEXT NOT NULL DEFAULT '',
    bill TEXT NOT NULL DEFAULT '',
    hidden_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_money_entries_day ON money_entries(day);

-- `due` is the next one to pay. `month_day` keeps the 31 while it goes through shorter months, and `times` is how many
-- are left, 0 for no end.
CREATE TABLE IF NOT EXISTS money_bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    cents INTEGER NOT NULL DEFAULT 0,
    due TEXT NOT NULL,
    repeats TEXT NOT NULL DEFAULT '',
    month_day INTEGER NOT NULL DEFAULT 1,
    times INTEGER NOT NULL DEFAULT 0,
    category TEXT NOT NULL DEFAULT 'Outros',
    closed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- `kind` is save, for an amount to put together, or limit, for the most to spend in a month.
CREATE TABLE IF NOT EXISTS money_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL DEFAULT 'save',
    cents INTEGER NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- What was put in a goal, or taken from it. One row each, so that two devices add up.
CREATE TABLE IF NOT EXISTS money_savings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES money_goals(id) ON DELETE CASCADE,
    cents INTEGER NOT NULL,
    day TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- How the voice of the AI is. One row, made when the person changes it, and equal on every device.
CREATE TABLE IF NOT EXISTS voice_tone (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    speed INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    robot INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


DEFAULT_CATEGORIES = [
    ("Trabalho", "#EFA1B5", "category"),
    ("Estudos", "#F7BE93", "book"),
    ("Pessoal", "#8DC7B2", "profile"),
    ("Saúde", "#F4A6A0", "heart"),
    ("Finanças", "#B8A7E8", "wallet"),
    ("Projetos", "#9EC5F8", "kanban"),
    ("Casa", "#D6B48F", "home"),
]

DEFAULT_PRIORITIES = [
    ("Crítica", "#D94E67", 100, "Requer atenção imediata.", "priority"),
    ("Alta", "#E5796B", 80, "Importante e sensível ao prazo.", "priority"),
    ("Média", "#E9A85D", 50, "Prioridade normal.", "priority"),
    ("Baixa", "#74A892", 20, "Pode aguardar.", "priority"),
    ("Sem prioridade", "#8F8B93", 0, "Sem peso de prioridade.", "priority"),
]

DEFAULT_TEMPLATES = [
    ("Estudar", "Estudar {tema}", "Sessão de estudo com anotações e revisão.", 50),
    ("Revisar código", "Revisar código", "Ler, testar e registrar pontos de melhoria.", 40),
    ("Fazer relatório", "Fazer relatório", "Organizar dados, escrever resumo e revisar.", 60),
    ("Reunião", "Reunião", "Preparar pauta, participar e registrar próximos passos.", 30),
    ("Treino", "Treino", "Sessão de exercício planejada.", 45),
    ("Leitura", "Leitura", "Ler e registrar aprendizados principais.", 25),
    ("Projeto pessoal", "Avançar projeto pessoal", "Executar uma entrega pequena e concreta.", 50),
]

# Added after the table first existed: (table, column, type).
NEW_COLUMNS = (
    ("agent_projects", "agent", "TEXT NOT NULL DEFAULT ''"),
    ("agent_threads", "agent", "TEXT NOT NULL DEFAULT ''"),
)
