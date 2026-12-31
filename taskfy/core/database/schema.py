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

-- Files of the folder of study materials. `key` is the path inside that folder, equal on every device.
CREATE TABLE IF NOT EXISTS study_materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    notebook_id INTEGER REFERENCES notebooks(id) ON DELETE SET NULL,
    for_ai INTEGER NOT NULL DEFAULT 1,
    position INTEGER,
    stopped_at INTEGER NOT NULL DEFAULT 0,
    seen_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_homework (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
    notebook_id INTEGER REFERENCES notebooks(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    material TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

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
    light INTEGER NOT NULL DEFAULT 0,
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

-- `rest_max` is the end of the range of rest, or 0. `drawing` is one of resources/exercicios.json: empty follows the
-- name of the exercise, and "-" is none. `counts` is how the weight is told: total, side, body or assist, and empty when
-- the person did not say. A set or a load follows its exercise, unless it keeps the way it was told when that changed: "-"
-- is one nobody said.
CREATE TABLE IF NOT EXISTS gym_exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    muscle TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'weight',
    rest_seconds INTEGER NOT NULL DEFAULT 90,
    rest_max INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    drawing TEXT NOT NULL DEFAULT '',
    counts TEXT NOT NULL DEFAULT '',
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- `weekdays` has the days of the workout, from 0 for Monday to 6: "0,3". What is planned may be a range, such as 10 to
-- 15 minutes of cardio: the column that ends in `_max` has its end, or 0 when there is only one number.
CREATE TABLE IF NOT EXISTS gym_workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    weekdays TEXT NOT NULL DEFAULT '',
    about TEXT NOT NULL DEFAULT '',
    cardio INTEGER NOT NULL DEFAULT 0,
    cardio_max INTEGER NOT NULL DEFAULT 0,
    minutes INTEGER NOT NULL DEFAULT 0,
    minutes_max INTEGER NOT NULL DEFAULT 0,
    calories INTEGER NOT NULL DEFAULT 0,
    calories_max INTEGER NOT NULL DEFAULT 0,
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
    reps_max INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gym_items_workout ON gym_items(workout_id, position);

-- What can be done in the place of an exercise of a workout, such as when the machine is taken.
CREATE TABLE IF NOT EXISTS gym_options (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES gym_items(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES gym_exercises(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gym_options_item ON gym_options(item_id, position);

-- One row per set done. In an exercise measured by time, `reps` has the seconds. When the weight was lowered in the middle
-- of the set, `drops` has what came after, such as "15x4 10x3": it is still one set.
CREATE TABLE IF NOT EXISTS gym_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id INTEGER NOT NULL REFERENCES gym_exercises(id) ON DELETE CASCADE,
    workout_id INTEGER REFERENCES gym_workouts(id) ON DELETE SET NULL,
    weight REAL NOT NULL DEFAULT 0,
    reps INTEGER NOT NULL,
    done_at TEXT NOT NULL,
    counts TEXT NOT NULL DEFAULT '',
    drops TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gym_sets_exercise ON gym_sets(exercise_id, done_at);
CREATE INDEX IF NOT EXISTS idx_gym_sets_done ON gym_sets(done_at);

-- The load written by hand, without doing a set. One for each exercise and day.
CREATE TABLE IF NOT EXISTS gym_loads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id INTEGER NOT NULL REFERENCES gym_exercises(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    weight REAL NOT NULL,
    counts TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (exercise_id, day)
);

-- What is different on one date only: another workout, a rest, or a missed workout that was let go.
CREATE TABLE IF NOT EXISTS gym_days (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL UNIQUE,
    workout_id INTEGER REFERENCES gym_workouts(id) ON DELETE SET NULL,
    rest INTEGER NOT NULL DEFAULT 0,
    makes_up TEXT, -- The date of the workout that this one is in the place of.
    dismissed INTEGER NOT NULL DEFAULT 0, -- The workout of this date will not be made up for.
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- The person said that the training of this date was over. The sets do not depend on it.
CREATE TABLE IF NOT EXISTS gym_ends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL UNIQUE,
    workout_id INTEGER REFERENCES gym_workouts(id) ON DELETE SET NULL, -- Empty when it was none of them.
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- A small JPEG in base64, apart from the exercise so that the lists do not carry it.
CREATE TABLE IF NOT EXISTS gym_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id INTEGER NOT NULL UNIQUE REFERENCES gym_exercises(id) ON DELETE CASCADE,
    image TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Height, weight and sizes of the body. `mark` is the measure and the day, so there is one of each a day.
CREATE TABLE IF NOT EXISTS body_measures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    measure TEXT NOT NULL,
    day TEXT NOT NULL,
    value REAL NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- What the person or who measured them wrote about the assessment of a day.
CREATE TABLE IF NOT EXISTS body_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL UNIQUE,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Achievements that a person or the AI made, with a goal. Those told by the data itself, such as a record of load, are
-- worked out each time and never kept. `measure` is what counts towards `target`, or empty when it is given by hand,
-- and `subject` narrows it, such as the name of an exercise. `start` is the value it counts from. `held` is the value
-- at which it was undone: it is only won again above it.
CREATE TABLE IF NOT EXISTS achievements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    area TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    measure TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    target REAL NOT NULL DEFAULT 1,
    start REAL NOT NULL DEFAULT 0,
    held REAL,
    earned_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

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

-- `kind` is save, for an amount to put together, or limit, for the most to spend in a month. `due` is the day to have
-- it all by, or empty.
CREATE TABLE IF NOT EXISTS money_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL DEFAULT 'save',
    cents INTEGER NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    due TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Where the money is, and the goods of the person. `kind` is one of resources/financas.json.
CREATE TABLE IF NOT EXISTS money_places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    bank TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- A `move` puts money in the place, or takes it out when negative. A `value` says how much there is on that day.
CREATE TABLE IF NOT EXISTS money_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL REFERENCES money_places(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'move',
    cents INTEGER NOT NULL,
    day TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- What was put in a goal, or taken from it. One row each, so that two devices add up. With `place_id` it also adds to
-- that place, and `counted` is for money that the person already included in the amount of some place.
CREATE TABLE IF NOT EXISTS money_savings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES money_goals(id) ON DELETE CASCADE,
    cents INTEGER NOT NULL,
    day TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    place_id INTEGER REFERENCES money_places(id) ON DELETE SET NULL,
    counted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- The optional password of Finanças: only hashes, with salt, of it and of the recovery code. Empty is without password.
CREATE TABLE IF NOT EXISTS money_lock (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    secret TEXT NOT NULL DEFAULT '',
    recovery TEXT NOT NULL DEFAULT '',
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

-- The notes that the devices exchange. On a computer the files of the vault are the ones that count, and
-- shared_notes.py keeps the two equal. `before` has the hashes of the older texts, to tell a newer version of a note
-- from one written apart. A deleted note keeps its row without the text. `disk` and `stamp` are of this computer.
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    path TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    hash TEXT NOT NULL DEFAULT '',
    before TEXT NOT NULL DEFAULT '[]',
    deleted_at TEXT,
    disk TEXT,
    stamp TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- The routine and the schedule of study. Times are minutes of the day, weekdays go from 0, Monday, to 6, and days are
-- local, as 2026-12-24. `mark` names the same thing on every device. One row, made when the person answers something.
CREATE TABLE IF NOT EXISTS study_routine (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    block_minutes INTEGER NOT NULL,
    break_minutes INTEGER NOT NULL,
    busy_max INTEGER NOT NULL,
    free_max INTEGER NOT NULL,
    leisure_minutes INTEGER NOT NULL,
    per_day INTEGER NOT NULL,
    light_minutes INTEGER NOT NULL,
    days_ahead INTEGER NOT NULL,
    best_time TEXT NOT NULL DEFAULT 'any',
    rest_days TEXT NOT NULL DEFAULT '',
    make_tasks INTEGER NOT NULL DEFAULT 1,
    answered TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- What takes time every week. With `day` it is only of that date, in the place of the one whose mark is in `replaces`.
CREATE TABLE IF NOT EXISTS routine_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    weekdays TEXT NOT NULL DEFAULT '',
    starts INTEGER NOT NULL,
    ends INTEGER NOT NULL,
    ready INTEGER NOT NULL DEFAULT 0,
    going INTEGER NOT NULL DEFAULT 0,
    coming INTEGER NOT NULL DEFAULT 0,
    light INTEGER NOT NULL DEFAULT 0,
    travel_light INTEGER NOT NULL DEFAULT 0,
    spare INTEGER NOT NULL DEFAULT 0, -- Minutes without study after it.
    loose INTEGER NOT NULL DEFAULT 0, -- At some time from starts to ends. A loose sleep has no time.
    closes INTEGER NOT NULL DEFAULT 0, -- No study after it on that day.
    usual INTEGER NOT NULL DEFAULT -1, -- It is on only one of the weekdays, and this is the most common one.
    every INTEGER NOT NULL DEFAULT 1, -- Once in so many weeks, counted from the week of `since`.
    since TEXT NOT NULL DEFAULT '',
    cancels TEXT NOT NULL DEFAULT '', -- The mark of what does not happen on its days. With starts = ends, a day off.
    day TEXT NOT NULL DEFAULT '',
    replaces TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    mark TEXT NOT NULL,
    color TEXT NOT NULL,
    focus INTEGER NOT NULL DEFAULT 2,
    weekly_minutes INTEGER NOT NULL DEFAULT 0,
    minutes INTEGER NOT NULL DEFAULT 0,
    weekdays TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6',
    notebook_id INTEGER REFERENCES notebooks(id) ON DELETE SET NULL,
    deck_id INTEGER REFERENCES flashcard_decks(id) ON DELETE SET NULL,
    position INTEGER NOT NULL DEFAULT 0,
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- The week. `fixed` was put or changed by hand, and a new week goes around it. One out of use is `gone` instead of
-- deleted, and its mark is used again. The kind is study, cards, or free for a time that the person left empty.
CREATE TABLE IF NOT EXISTS study_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    weekday INTEGER NOT NULL,
    start INTEGER NOT NULL,
    minutes INTEGER NOT NULL,
    subject_id INTEGER REFERENCES study_subjects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'study',
    fixed INTEGER NOT NULL DEFAULT 0,
    gone INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- A block on one date, made when it gets a task or when the person does something with it, and also what was studied or
-- trained out of the plan. The mark is the one of the block with the planned day.
CREATE TABLE IF NOT EXISTS study_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    subject_id INTEGER REFERENCES study_subjects(id) ON DELETE SET NULL,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    kind TEXT NOT NULL DEFAULT 'study',
    title TEXT NOT NULL DEFAULT '',
    planned_day TEXT NOT NULL,
    day TEXT NOT NULL,
    start INTEGER NOT NULL,
    minutes INTEGER NOT NULL,
    done_at TEXT,
    done_minutes INTEGER NOT NULL DEFAULT 0,
    skipped_at TEXT,
    tasked INTEGER NOT NULL DEFAULT 0,
    moved INTEGER NOT NULL DEFAULT 0,
    gone INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_study_sessions_day ON study_sessions(day);
CREATE INDEX IF NOT EXISTS idx_study_sessions_task ON study_sessions(task_id);

-- What a streak asks for, from a day on. The rule of the past stays, so a new schedule never breaks what was done.
CREATE TABLE IF NOT EXISTS streak_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    streak TEXT NOT NULL,
    since TEXT NOT NULL,
    weekdays TEXT NOT NULL DEFAULT '',
    follows INTEGER NOT NULL DEFAULT 1,
    grace INTEGER NOT NULL DEFAULT 1,
    minutes INTEGER NOT NULL DEFAULT 0,
    makeup INTEGER NOT NULL DEFAULT 1, -- Only the gym uses it: another day of the week covers a miss.
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Holidays, illness: no tasks and no streak lost.
CREATE TABLE IF NOT EXISTS study_pauses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mark TEXT NOT NULL UNIQUE,
    first_day TEXT NOT NULL,
    last_day TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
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
    ("routine_items", "spare", "INTEGER NOT NULL DEFAULT 0"),
    ("routine_items", "loose", "INTEGER NOT NULL DEFAULT 0"),
    ("routine_items", "closes", "INTEGER NOT NULL DEFAULT 0"),
    ("routine_items", "usual", "INTEGER NOT NULL DEFAULT -1"),
    ("routine_items", "every", "INTEGER NOT NULL DEFAULT 1"),
    ("routine_items", "since", "TEXT NOT NULL DEFAULT ''"),
    ("routine_items", "cancels", "TEXT NOT NULL DEFAULT ''"),
    ("streak_rules", "makeup", "INTEGER NOT NULL DEFAULT 1"),
    # A small JPEG in base64, for the other devices. NULL before this existed, and empty when the person has no photo.
    ("local_profile", "photo", "TEXT"),
    ("gym_exercises", "notes", "TEXT NOT NULL DEFAULT ''"),
    ("gym_exercises", "rest_max", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_exercises", "drawing", "TEXT NOT NULL DEFAULT ''"),
    ("gym_exercises", "counts", "TEXT NOT NULL DEFAULT ''"),
    ("gym_sets", "counts", "TEXT NOT NULL DEFAULT ''"),
    ("gym_sets", "drops", "TEXT NOT NULL DEFAULT ''"),
    ("gym_loads", "counts", "TEXT NOT NULL DEFAULT ''"),
    ("gym_items", "reps_max", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_workouts", "about", "TEXT NOT NULL DEFAULT ''"),
    ("gym_workouts", "cardio", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_workouts", "cardio_max", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_workouts", "minutes", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_workouts", "minutes_max", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_workouts", "calories", "INTEGER NOT NULL DEFAULT 0"),
    ("gym_workouts", "calories_max", "INTEGER NOT NULL DEFAULT 0"),
    ("agent_projects", "agent", "TEXT NOT NULL DEFAULT ''"),
    ("agent_threads", "agent", "TEXT NOT NULL DEFAULT ''"),
    ("agent_threads", "light", "INTEGER NOT NULL DEFAULT 0"),
    ("notebook_sources", "for_ai", "INTEGER NOT NULL DEFAULT 1"),
    ("notebook_sources", "material", "TEXT NOT NULL DEFAULT ''"),
    ("books", "category", "TEXT NOT NULL DEFAULT ''"),  # Empty while nobody chose: core/shelf.py tells it.
    ("books", "collection", "TEXT NOT NULL DEFAULT ''"),
    ("money_goals", "due", "TEXT NOT NULL DEFAULT ''"),
    ("money_savings", "note", "TEXT NOT NULL DEFAULT ''"),
    ("money_savings", "place_id", "INTEGER REFERENCES money_places(id) ON DELETE SET NULL"),
    ("money_savings", "counted", "INTEGER NOT NULL DEFAULT 0"),
)
