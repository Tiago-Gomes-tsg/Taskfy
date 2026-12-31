"""Keeps the same tasks, study cards and reading progress on every device.

The app writes to its database as always. Before each exchange, `SyncEngine` compares the rows
with how they looked after the previous one, and what is different becomes a new version of the
record. Between two versions of the same record, the newest wins on all devices.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from taskfy.core.database.connection import connect
from taskfy.core.shared_notes import (
    NOTE_BYTES,
    SharedNotes,
    copy_path,
    hash_of,
    is_good_path,
    key_of,
    older,
)
from taskfy.core.text import fold
from taskfy.core.time_utils import parse_iso, utc_now_iso
from taskfy.link.errors import LinkError
from taskfy.link.store import LinkStore, get_meta, set_meta

logger = logging.getLogger(__name__)

NAMESPACE = UUID("6f1f3a0e-6a5b-4d0f-9a43-0c5f6f0d7a11")
ANCHOR = "link.anchor"
BATCH = 1000
BATCH_SIZE = 4_000_000  # characters
VERSION = re.compile(r"[0-9]{13}-[0-9]{4}-[0-9a-f]{32}")
UID = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True)
class Kind:
    name: str
    table: str
    key: str = ""  # Column that identifies the row by itself, such as the name of a category.
    key_in: str = ""  # With `key`, the parent column inside which the key is unique.
    parents: dict[str, str] = field(default_factory=dict)
    # Columns that only make sense on one device.
    skip: tuple[str, ...] = ()
    only: tuple[str, ...] = ()
    where: str = "1"


VOICE = "voice"
LOCK = "money_lock"
STUDY = "study_routine"
SOURCE = "source"
ENTRY = "entry"
NOTE = "note"
MAX_SOURCE = 8_000_000  # characters: a record must fit in one request

# Parents come before their children.
KINDS = (
    Kind("profile", "local_profile", only=("name", "photo", "updated_at", "created_at")),
    Kind(VOICE, "voice_tone"),
    Kind(LOCK, "money_lock"),
    Kind("category", "categories", key="name"),
    Kind("priority", "priorities", key="name"),
    Kind(
        "template",
        "task_templates",
        key="name",
        parents={"category_id": "category", "priority_id": "priority"},
    ),
    Kind(
        "task",
        "tasks",
        parents={"category_id": "category", "priority_id": "priority"},
        skip=("image_path", "google_calendar_event_id", "sync_enabled", "sync_status"),
    ),
    Kind("focus", "focus_sessions", parents={"task_id": "task"}, where="ended_at IS NOT NULL"),
    Kind("deck", "flashcard_decks", key="name"),
    Kind("card", "flashcards", parents={"deck_id": "deck"}),
    Kind("review", "flashcard_reviews", parents={"flashcard_id": "card"}),
    Kind("repository", "reading_repositories", key="url"),
    # A series read from a folder has the path of one computer.
    Kind("anime", "anime_series", key="url", where="kind != 'folder'"),
    Kind(
        "episode",
        "anime_episodes",
        key="address",
        key_in="series_id",
        parents={"series_id": "anime"},
    ),
    Kind("step", "study_steps", key="key"),
    Kind("notebook", "notebooks", key="name"),
    # The text of a source never changes, so it goes in the record and is not compared again.
    Kind(SOURCE, "notebook_sources", parents={"notebook_id": "notebook"}),
    Kind(ENTRY, "notebook_entries", parents={"notebook_id": "notebook"}),
    Kind("material", "study_materials", key="key", parents={"notebook_id": "notebook"}),
    Kind("homework", "study_homework", parents={"task_id": "task", "notebook_id": "notebook"}),
    Kind("gym_exercise", "gym_exercises", key="name"),
    Kind("gym_workout", "gym_workouts", key="name"),
    Kind(
        "gym_item",
        "gym_items",
        parents={"workout_id": "gym_workout", "exercise_id": "gym_exercise"},
    ),
    Kind("gym_option", "gym_options", parents={"item_id": "gym_item", "exercise_id": "gym_exercise"}),
    Kind(
        "gym_set",
        "gym_sets",
        parents={"exercise_id": "gym_exercise", "workout_id": "gym_workout"},
    ),
    Kind("gym_load", "gym_loads", key="day", key_in="exercise_id", parents={"exercise_id": "gym_exercise"}),
    Kind("gym_day", "gym_days", key="day", parents={"workout_id": "gym_workout"}),
    Kind("gym_end", "gym_ends", key="day", parents={"workout_id": "gym_workout"}),
    Kind("gym_photo", "gym_photos", key="exercise_id", parents={"exercise_id": "gym_exercise"}),
    Kind("body_measure", "body_measures", key="mark"),
    Kind("body_note", "body_notes", key="day"),
    Kind("achievement", "achievements"),
    # The mark is the same for a line of a statement imported on two devices, so it is one entry.
    Kind("money_entry", "money_entries", key="mark"),
    Kind("money_bill", "money_bills", key="mark"),
    Kind("money_goal", "money_goals", key="name"),
    Kind("money_place", "money_places", key="mark"),
    Kind("money_move", "money_moves", parents={"place_id": "money_place"}),
    Kind("money_saving", "money_savings", parents={"goal_id": "money_goal", "place_id": "money_place"}),
    # The text of a note goes in the record, but only its hash is compared.
    Kind(NOTE, "notes", key="key", skip=("text", "disk", "stamp")),
    Kind(STUDY, "study_routine"),
    Kind("routine_item", "routine_items", key="mark"),
    Kind("study_subject", "study_subjects", key="name", parents={"notebook_id": "notebook", "deck_id": "deck"}),
    Kind("study_block", "study_blocks", key="mark", parents={"subject_id": "study_subject"}),
    Kind("study_session", "study_sessions", key="mark", parents={"subject_id": "study_subject", "task_id": "task"}),
    Kind("streak_rule", "streak_rules", key="mark"),
    Kind("study_pause", "study_pauses", key="mark"),
)
READING = "reading"
READING_COLUMNS = ("title", "author", "favorite", "progress_percent", "category", "collection")
# A title read straight from the site of a repository, without a file.
ONLINE = "online"
ONLINE_COLUMNS = ("repository", "entry_id", "page_index", "page_count", "created_at", "updated_at")
# Columns that Taskfy opens later, and how they may start. A path here would open a file of this computer, or show
# the Windows user to another one of the network.
ADDRESSES = {
    "repository": ("url", ("https://", "http://")),
    "anime": ("url", ("https://", "http://", "youtube:")),
    ONLINE: ("pages", ("https://", "http://")),
}
# The rows of a series from a folder stay on their computer, so an episode that arrives never has a path.
PATH = re.compile(r"\s*([a-z]:|[\\/]|file:)", re.IGNORECASE)
MOMENTS = ("due", "day", "planned_day", "since", "first_day", "last_day", "makes_up")  # And the columns that end in `_at` or `_datetime`.
YEARS = range(1970, 2201)  # Outside of it the calendar of some system fails.
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
PLAIN_COLOR = "#7a8594"
MOST_AHEAD = 24 * 60 * 60 * 1000  # How far the clocks of two devices of the same person may be apart.
CITATION = ("text", "place", "title")


def make_uid(*parts: object) -> str:
    return uuid5(NAMESPACE, "|".join(map(str, parts))).hex


class SyncEngine:
    def __init__(
        self,
        db_path: Path,
        store: LinkStore,
        device_id: str,
        book_hashes: Callable[[], dict[str, str]] = dict,
        notes: SharedNotes | None = None,
    ):
        """`book_hashes` gives the content hash of each book file, by path."""
        self.notes = notes
        self.db_path = db_path
        self.store = store
        self.device_id = device_id
        self.book_hashes = book_hashes

    # Exchange

    def epoch(self) -> str:
        with self.store.scope() as db:
            return get_meta(db, "epoch")

    def collect(self) -> int:
        """Register what changed on this device. Returns the current position."""
        return self._run([])[0]

    def apply(self, records: list[dict]) -> bool:
        """Take in records of another device. True when something here changed."""
        return self._run([_checked(record) for record in records])[1]

    def changes_since(self, position: int) -> tuple[list[dict], int, bool]:
        """A batch of records after `position`, the new position, and whether there is more."""
        rows, size, more = [], 0, False
        with self.store.scope() as db:
            for row in db.execute("SELECT * FROM records WHERE seq > ? ORDER BY seq", (position,)):
                size += len(row["data"])
                if more := len(rows) == BATCH or (bool(rows) and size > BATCH_SIZE):
                    break
                rows.append(row)
        records = [
            {
                "uid": row["uid"],
                "kind": row["kind"],
                "version": row["version"],
                "deleted": bool(row["deleted"]),
                "data": json.loads(row["data"]),
            }
            for row in rows
        ]
        return records, rows[-1]["seq"] if rows else position, more

    def _run(self, incoming: list[dict]) -> tuple[int, bool]:
        self._with_files(SharedNotes.collect)
        result = self._exchange(incoming)
        self._with_files(SharedNotes.place)
        return result

    def _with_files(self, work: Callable[[SharedNotes], None]) -> None:
        """A folder of notes that cannot be read must not stop the rest."""
        if self.notes:
            try:
                work(self.notes)
            except Exception:
                logger.exception("Falha ao ler ou gravar as notas")

    def _exchange(self, incoming: list[dict]) -> tuple[int, bool]:
        hashes = self.book_hashes()
        with self.store.scope() as link, closing(connect(self.db_path)) as main:
            main.execute("PRAGMA busy_timeout = 15000")
            # Nothing else writes between reading the rows and changing them.
            main.execute("BEGIN IMMEDIATE")
            try:
                session = _Session(link, main, self.device_id, hashes)
                session.check_anchor()
                session.scan()
                changed = session.receive(incoming)
                changed = session.project() or changed
                main.commit()
            except BaseException:
                main.rollback()
                raise
            return int(get_meta(link, "seq", "0")), changed


class _Session:
    def __init__(self, link, main, device_id: str, hashes: dict[str, str]):
        self.link = link
        self.main = main
        self.device_id = device_id
        self.hashes = hashes
        self.seq = int(get_meta(link, "seq", "0"))
        self.first_scan = not get_meta(link, "scanned")
        self.uids: dict[tuple[str, str], str] = {}
        self.ids: dict[str, tuple[str, str]] = {}
        self.known: dict[tuple[str, str], str] = {}
        for row in link.execute("SELECT * FROM local_rows"):
            self._remember(row["kind"], row["local_id"], row["uid"])
            self.known[row["kind"], row["local_id"]] = row["data"]

    def _remember(self, kind: str, local_id: str, uid: str) -> None:
        self.uids[kind, local_id] = uid
        self.ids[uid] = (kind, local_id)

    # Versions

    def _tick(self) -> str:
        now = int(time.time() * 1000)
        last = get_meta(self.link, "clock", "0000000000000-0000")
        moment, counter = (int(part) for part in last.split("-"))
        if moment > now + MOST_AHEAD:
            moment = 0  # Learned from a device with a wrong clock, by an older version.
        moment, counter = (now, 0) if now > moment else (moment, counter + 1)
        if counter > 9999:
            moment, counter = moment + 1, 0
        clock = f"{moment:013d}-{counter:04d}"
        set_meta(self.link, "clock", clock)
        return f"{clock}-{self.device_id}"

    def _version_for(self, row: dict, previous: str) -> str:
        """The time of the edit when the row tells it, so that editing offline is dated correctly."""
        if moment := _moment(row.get("updated_at")):
            version = f"{moment}-0000-{self.device_id}"
            if previous < version and int(moment) <= time.time() * 1000:
                return version
        return self._tick()

    def _save(
        self, uid: str, kind: str, data: dict, version: str, *, deleted=False, pending=False
    ) -> None:
        self.seq += 1
        if deleted:
            data = {}  # What was deleted for good does not go to the devices that enter later.
        self.link.execute(
            "INSERT OR REPLACE INTO records (uid, kind, data, version, deleted, seq, pending) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (uid, kind, _dump(data), version, int(deleted), self.seq, int(pending)),
        )
        set_meta(self.link, "seq", self.seq)

    def _record(self, uid: str) -> sqlite3.Row | None:
        return self.link.execute("SELECT * FROM records WHERE uid = ?", (uid,)).fetchone()

    # From the database of this device to the records

    def check_anchor(self) -> None:
        """Notice when the database was replaced by one that never took part in a sync.

        Without this, an empty database would look like everything had been deleted.
        """
        anchor = get_meta(self.link, "anchor")
        row = self.main.execute(
            "SELECT value FROM app_settings WHERE key = ?", (ANCHOR,)
        ).fetchone()
        if anchor and row and row["value"] == anchor:
            return
        if anchor:
            logger.warning(
                "O banco de dados foi trocado. Juntando com o que os aparelhos já tinham."
            )
            self.link.execute("DELETE FROM local_rows")
            self.link.execute("UPDATE records SET pending = 1 WHERE deleted = 0")
            self.uids, self.ids, self.known = {}, {}, {}
            self.first_scan = True
        anchor = uuid4().hex
        set_meta(self.link, "anchor", anchor)
        self.main.execute(
            "INSERT OR REPLACE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (ANCHOR, anchor, utc_now_iso()),
        )

    def rows(self, kind: Kind) -> dict[str, dict]:
        """Rows of a table as records: without ids, and with parents named by their uid."""
        found = {}
        subtasks: dict[int, list] = {}
        if kind.name == "task":
            for row in self.main.execute(
                "SELECT task_id, title, completed FROM subtasks ORDER BY task_id, position, id"
            ):
                subtasks.setdefault(row["task_id"], []).append([row["title"], row["completed"]])
        required = {
            row["name"]
            for row in self.main.execute(f"PRAGMA table_info({kind.table})")
            if row["notnull"]
        }
        for row in self.main.execute(f"SELECT * FROM {kind.table} WHERE {kind.where}"):
            data = {}
            for column in row.keys():  # noqa: SIM118
                if column == "id" or column in kind.skip or (kind.only and column not in kind.only):
                    continue
                value = row[column]
                if column in kind.parents and value is not None:
                    value = self.uids.get((kind.parents[column], str(value)))
                data[column] = value
            if any(column in required and data[column] is None for column in kind.parents):
                continue  # The parent stays on this device, so the row does too.
            if kind.name == "task":
                data["subtasks"] = subtasks.get(row["id"], [])
            if kind.name == ENTRY:
                # The ids of the passages belong to this device.
                data["citations"] = [
                    {name: item[name] for name in CITATION} for item in json.loads(row["citations"])
                ]
            if kind.name == NOTE:
                data["before"] = json.loads(row["before"])
            found[str(row["id"])] = data
        return found

    def reading_rows(self) -> dict[str, dict]:
        """Reading progress belongs to the content of the file, not to a row or a path."""
        found = {}
        for row in self.main.execute(
            "SELECT b.*, s.page_index, s.page_count FROM books b "
            "LEFT JOIN book_sources s ON s.book_id = b.id WHERE b.kind != 'online'"
        ):
            if not (sha256 := self.hashes.get(row["file_path"])):
                continue
            data = {column: row[column] for column in READING_COLUMNS}
            data |= {"sha256": sha256, "kind": row["kind"]}
            data |= {"created_at": row["created_at"], "updated_at": row["updated_at"]}
            data |= {"page_index": row["page_index"] or 0, "page_count": row["page_count"] or 0}
            found[str(row["id"])] = data
        return found

    def online_rows(self) -> dict[str, dict]:
        found = {}
        for row in self.main.execute(
            "SELECT b.*, s.page_index, s.page_count, s.entry_id, r.url AS repository FROM books b "
            "JOIN book_sources s ON s.book_id = b.id "
            "LEFT JOIN reading_repositories r ON r.id = s.repository_id "
            "WHERE b.kind = 'online' AND s.entry_id != ''"
        ):
            data = {column: row[column] for column in (*READING_COLUMNS, *ONLINE_COLUMNS)}
            data["pages"] = row["file_path"]
            if not data["repository"]:
                # The title outlives its repository, but its address is part of the identity.
                before = self.known.get((ONLINE, str(row["id"])))
                if not before:
                    continue
                data["repository"] = json.loads(before)["repository"]
            found[str(row["id"])] = data
        return found

    def _all_rows(self):
        for kind in KINDS:
            yield kind, self.rows(kind)
        yield Kind(READING, "books"), self.reading_rows()
        yield Kind(ONLINE, "books"), self.online_rows()

    def scan(self) -> None:
        for kind, rows in self._all_rows():
            for local_id, data in rows.items():
                before = self.known.get((kind.name, local_id))
                if before is None:
                    self._found_new(kind, local_id, data)
                elif (text := _dump(data)) != before:
                    self._found_changed(kind, local_id, data, json.loads(before), text)
            if kind.name == READING:
                # A deleted file keeps its progress, for when it is downloaded again.
                gone = [i for k, i in self.known if k == READING and i not in rows]
                for local_id in gone:
                    self._forget(READING, local_id)
                continue
            for name, local_id in list(self.known):
                if name == kind.name and local_id not in rows:
                    uid = self.uids[name, local_id]
                    record = self._record(uid)
                    if record and not record["deleted"]:
                        self._save(
                            uid, name, json.loads(record["data"]), self._tick(), deleted=True
                        )
                    self._forget(name, local_id)
        set_meta(self.link, "scanned", "1")

    def _uid_for(self, kind: Kind, local_id: str, data: dict) -> str:
        """The same thing gets the same uid on devices that never met, whenever that can be told."""
        if kind.name in ("profile", VOICE, STUDY, LOCK):  # Only one of each.
            return make_uid(kind.name)
        if kind.name == "task" and (row := self.main.execute(
            "SELECT mark FROM study_sessions WHERE task_id = ?", (local_id,)
        ).fetchone()):
            return make_uid("task", row["mark"])  # Both devices make the task of the same study.
        if kind.name == READING:
            return make_uid(READING, data["sha256"])
        if kind.name == ONLINE:
            return make_uid(ONLINE, data["repository"], data["entry_id"])
        if kind.key:
            value = str(data[kind.key])
            return make_uid(
                kind.name, data.get(kind.key_in, ""), fold(value) if kind.key == "name" else value
            )
        if self.first_scan:
            # Two computers that started from the same backup have equal ids and dates, and the
            # date of the database tells them from two computers that were used separately.
            origin = self.main.execute("SELECT created_at FROM local_profile").fetchone()[0]
            stamp = data.get("created_at") or data.get("started_at") or data.get("reviewed_at")
            return make_uid(kind.name, origin, stamp, local_id)
        return uuid4().hex

    def _found_new(self, kind: Kind, local_id: str, data: dict) -> None:
        if kind.name == NOTE:
            self._found_note(kind, local_id, data)
            return
        if kind.name == SOURCE:
            passages = self._passages(local_id)
            if sum(len(text) for text, _place in passages) > MAX_SOURCE:
                return  # Too big to travel. It stays on this device.
        uid = self._uid_for(kind, local_id, data)
        if uid in self.ids:
            if kind.name == READING:
                return  # A second copy of the same file.
            uid = uuid4().hex
        self._remember(kind.name, local_id, uid)
        self._set_known(kind.name, local_id, _dump(data))
        if kind.name == SOURCE:
            data = data | {"passages": passages}
        record = self._record(uid)
        if record is None:
            untouched = data.get("created_at") == data.get("updated_at") and (
                kind.key or kind.name in ("profile", READING)
            )
            if kind.name == "episode":
                untouched = not data["watched_at"] and not data["position_ms"]
            # Defaults must not replace what was customized on another device.
            version = (
                f"{0:013d}-0000-{self.device_id}" if untouched else self._version_for(data, "")
            )
            self._save(uid, kind.name, data, version)
        elif record["deleted"] and not self.first_scan:
            self._save(uid, kind.name, data, self._tick())
        else:
            touched = data.get("created_at") != data.get("updated_at")
            version = self._version_for(data, record["version"]) if touched else ""
            if version[:13] == _moment(data.get("updated_at")) and version > record["version"]:
                self._save(uid, kind.name, json.loads(record["data"]) | data, version)
            else:
                self.link.execute("UPDATE records SET pending = 1 WHERE uid = ?", (uid,))

    def _found_note(self, kind: Kind, local_id: str, data: dict) -> None:
        uid = self._uid_for(kind, local_id, data)
        self._remember(NOTE, local_id, uid)
        self._set_known(NOTE, local_id, _dump(data))
        data = data | {"text": self._note_text(local_id)}
        record = self._record(uid)
        theirs = json.loads(record["data"]) if record and not record["deleted"] else None
        if theirs is None or (theirs.get("hash") != data["hash"] and theirs.get("hash") in data["before"]):
            self._save(uid, NOTE, data, self._version_for(data, record["version"] if record else ""))
            return
        self._keep_other(data, theirs)
        self.link.execute("UPDATE records SET pending = 1 WHERE uid = ?", (uid,))

    def _note_text(self, local_id: str) -> str:
        return self.main.execute("SELECT text FROM notes WHERE id = ?", (int(local_id),)).fetchone()["text"]

    def _keep_other(self, old: dict, new: dict) -> bool:
        """When a note written apart is about to be replaced, its text becomes another note. Nothing that was written is lost."""
        text, before = old.get("text"), new.get("before")
        if not isinstance(text, str) or not text.strip() or not is_good_path(old.get("path")):
            return False
        mark = hash_of(text)
        if new.get("text") == text or (isinstance(before, list) and mark in before):
            return False
        path = copy_path(old["path"], mark)
        uid = make_uid(NOTE, "", key_of(path))
        if self._record(uid):
            return False  # Another device kept it, or the person has already deleted it.
        moments = {name: old.get(name) or utc_now_iso() for name in ("created_at", "updated_at")}
        data = {"key": key_of(path), "path": path, "text": text, "hash": mark, "before": [], "deleted_at": None}
        self._save(uid, NOTE, data | moments, self._tick(), pending=True)
        return True

    def _found_changed(
        self, kind: Kind, local_id: str, data: dict, before: dict, text: str
    ) -> None:
        uid = self.uids[kind.name, local_id]
        if kind.name == READING and data["sha256"] != before["sha256"]:
            self._forget(kind.name, local_id)
            self._found_new(kind, local_id, data)
            return
        record = self._record(uid)
        merged = json.loads(record["data"]) if record else {}
        # A column that this version of the app has just created is empty, and that is not an edit. When another
        # device already filled it, the record is written here again.
        empty = {key for key, value in data.items() if key not in before and not value}
        if kind.name == "profile" and "photo" not in before and merged.get("photo"):
            empty.add("photo")  # The file that was here became text now. The one that arrived was chosen after it.
        waits = any(merged.get(key) for key in empty)
        # Only what changed, so that details unknown to this version of the app survive.
        changes = {
            key: value for key, value in data.items() if key not in empty and before.get(key, _MISSING) != value
        }
        if record and not changes:
            if waits:
                self.link.execute("UPDATE records SET pending = 1 WHERE uid = ?", (uid,))
            self._set_known(kind.name, local_id, text)
            return
        merged |= changes
        if kind.name == NOTE:
            merged["text"] = self._note_text(local_id)
        self._save(
            uid, kind.name, merged, self._version_for(data, record["version"] if record else ""), pending=waits
        )
        self._set_known(kind.name, local_id, text)

    def _set_known(self, kind: str, local_id: str, text: str) -> None:
        self.known[kind, local_id] = text
        self.link.execute(
            "INSERT OR REPLACE INTO local_rows (kind, local_id, uid, data) VALUES (?, ?, ?, ?)",
            (kind, local_id, self.uids[kind, local_id], text),
        )

    def _forget(self, kind: str, local_id: str) -> None:
        self.known.pop((kind, local_id), None)
        self.ids.pop(self.uids.pop((kind, local_id), ""), None)
        self.link.execute(
            "DELETE FROM local_rows WHERE kind = ? AND local_id = ?", (kind, local_id)
        )

    # From the records to the database of this device

    def receive(self, incoming: list[dict]) -> bool:
        changed = False
        for item in incoming:
            if _ahead(item["version"]):
                # It would win over every edit made from now on.
                logger.warning("Registro %s com data futura recusado", item["uid"])
                continue
            record = self._record(item["uid"])
            if record and record["version"] >= item["version"] and not _ahead(record["version"]):
                continue
            kinds = {record["kind"] if record else "", self.ids.get(item["uid"], ("",))[0]} - {""}
            if kinds - {item["kind"]}:
                logger.warning("Registro %s mudou de tipo e foi recusado", item["uid"])
                continue
            if record and item["kind"] == NOTE and not record["deleted"]:
                self._keep_other(json.loads(record["data"]), item["data"])
            clock = item["version"][:18]
            if clock > get_meta(self.link, "clock", ""):
                set_meta(self.link, "clock", clock)
            self._save(
                item["uid"],
                item["kind"],
                item["data"],
                item["version"],
                deleted=item["deleted"],
                pending=True,
            )
            changed = True
        return changed

    def project(self) -> bool:
        """Write the pending records to the tables of the app."""
        order = {kind.name: (index, kind) for index, kind in enumerate(KINDS)}
        order[READING] = (len(KINDS), Kind(READING, "books"))
        order[ONLINE] = (len(KINDS), Kind(ONLINE, "books"))
        pending = [
            row
            for row in self.link.execute("SELECT * FROM records WHERE pending = 1").fetchall()
            if row["kind"] in order
        ]
        if not pending:
            return False
        written = False
        for row in sorted(pending, key=lambda row: order[row["kind"]][0]):
            kind = order[row["kind"]][1]
            is_new = row["uid"] not in self.ids
            self.main.execute("SAVEPOINT item")
            try:
                done = self._write(kind, row["uid"], json.loads(row["data"]), bool(row["deleted"]))
            except (sqlite3.Error, TypeError, ValueError, LookupError, ArithmeticError, AttributeError) as exc:
                # It stays pending: a newer version of the app may know what to do with it.
                self.main.execute("ROLLBACK TO item")
                if is_new and row["uid"] in self.ids:
                    self._forget(*self.ids[row["uid"]])
                logger.warning(
                    "Registro %s (%s) não pôde ser gravado: %s", row["uid"], kind.name, exc
                )
                done = False
            self.main.execute("RELEASE item")
            if done:
                written = True
                self.link.execute("UPDATE records SET pending = 0 WHERE uid = ?", (row["uid"],))
        self._take_picture()
        return written

    def _take_picture(self) -> None:
        """Side effects, such as a task losing its deleted category, are not edits of the user."""
        for kind, rows in self._all_rows():
            for local_id, data in rows.items():
                if (kind.name, local_id) in self.uids:
                    text = _dump(data)
                    if self.known.get((kind.name, local_id)) != text:
                        self._set_known(kind.name, local_id, text)
            for name, local_id in list(self.uids):
                if name == kind.name and local_id not in rows:
                    self._forget(name, local_id)

    def _write(self, kind: Kind, uid: str, data: dict, deleted: bool) -> bool:
        if kind.name == READING:
            return True if deleted else self._write_reading(uid, data)
        local_id = self.ids[uid][1] if uid in self.ids else None
        if deleted:
            if local_id and kind.name in ("notebook", SOURCE):
                # A search table takes no part in ON DELETE CASCADE.
                column = "notebook_id" if kind.name == "notebook" else "id"
                self.main.execute(
                    "DELETE FROM notebook_passages WHERE source_id IN "
                    f"(SELECT id FROM notebook_sources WHERE {column} = ?)",
                    (local_id,),
                )
            if local_id and kind.name != "profile":
                self.main.execute(f"DELETE FROM {kind.table} WHERE id = ?", (local_id,))
            return True

        if not _opens_only_sites(kind.name, data):
            return True  # Kept to pass on, but never shown here: it would open something of this computer.
        if kind.name == ONLINE:
            return self._write_online(uid, data)
        if kind.name == NOTE:
            return self._write_note(uid, data)
        info = {row["name"]: row for row in self.main.execute(f"PRAGMA table_info({kind.table})")}
        values = {}
        for column, value in data.items():
            if column not in info or column == "id" or column in kind.skip:
                continue
            if kind.only and column not in kind.only:
                continue
            if column in kind.parents and value is not None:
                parent = self.ids.get(value)
                if parent is None and info[column]["notnull"]:
                    return False
                value = int(parent[1]) if parent and parent[0] == kind.parents[column] else None
            # The citations are a list here, and become text below.
            values[column] = value if column == "citations" else _sane(column, info[column]["type"], value)
        if kind.name == ENTRY:
            values["citations"] = self._local_citations(values["notebook_id"], data["citations"])
        if kind.key == "name" and kind.key in values:
            values[kind.key] = self._free_name(kind, str(values[kind.key]), local_id)

        if local_id:
            sets = ", ".join(f"{column} = ?" for column in values)
            self.main.execute(
                f"UPDATE {kind.table} SET {sets} WHERE id = ?", (*values.values(), local_id)
            )
        else:
            names, marks = ", ".join(values), ", ".join("?" * len(values))
            cursor = self.main.execute(
                f"INSERT INTO {kind.table} ({names}) VALUES ({marks})", tuple(values.values())
            )
            local_id = str(cursor.lastrowid)
            self._remember(kind.name, local_id, uid)
            if kind.name == SOURCE:
                self.main.executemany(
                    "INSERT INTO notebook_passages (text, place, source_id) VALUES (?, ?, ?)",
                    [(str(text), str(place), int(local_id)) for text, place in data["passages"]],
                )
        if kind.name == "task":
            self._write_subtasks(int(local_id), data.get("subtasks"))
        return True

    def _write_note(self, uid: str, data: dict) -> bool:
        path, text, before = data["path"], data["text"], data["before"]
        if not is_good_path(path) or data["key"] != key_of(path) or uid != make_uid(NOTE, "", key_of(path)):
            raise ValueError("lugar de nota inválido")
        if not isinstance(text, str) or len(text.encode()) > NOTE_BYTES or "\0" in text or not isinstance(before, list):
            raise ValueError("nota inválida")
        gone = _sane("deleted_at", "TEXT", data.get("deleted_at")) or None
        values = {
            "key": data["key"], "path": path, "text": "" if gone else text, "hash": "" if gone else hash_of(text),
            "before": json.dumps(older([str(mark)[:12] for mark in before])), "deleted_at": gone,
            "created_at": _sane("created_at", "TEXT", data["created_at"]), "updated_at": _sane("updated_at", "TEXT", data["updated_at"]),
        }  # fmt: skip
        if uid in self.ids:
            sets = ", ".join(f"{name} = ?" for name in values)
            self.main.execute(f"UPDATE notes SET {sets} WHERE id = ?", (*values.values(), int(self.ids[uid][1])))
        else:
            names, marks = ", ".join(values), ", ".join("?" * len(values))
            cursor = self.main.execute(f"INSERT INTO notes ({names}) VALUES ({marks})", tuple(values.values()))
            self._remember(NOTE, str(cursor.lastrowid), uid)
        return True

    def _passages(self, source_id: str) -> list[list[str]]:
        rows = self.main.execute(
            "SELECT text, place FROM notebook_passages WHERE source_id = ? ORDER BY rowid",
            (int(source_id),),
        )
        return [[row["text"], row["place"]] for row in rows]

    def _local_citations(self, notebook_id: int, citations: list[dict]) -> str:
        """Point the citations to the same passages here. Without them, the copied text remains."""
        texts = [str(item["text"]) for item in citations]
        rows = self.main.execute(
            "SELECT rowid AS id, text, source_id FROM notebook_passages WHERE source_id IN "
            "(SELECT id FROM notebook_sources WHERE notebook_id = ?) "
            f"AND text IN ({', '.join('?' * len(texts))})",
            (notebook_id, *texts),
        )
        here = {row["text"]: {"id": row["id"], "source_id": row["source_id"]} for row in rows}
        return json.dumps(
            [
                {name: str(item[name]) for name in CITATION}
                | here.get(str(item["text"]), {"id": 0, "source_id": 0})
                for item in citations
            ]
        )

    def _write_subtasks(self, task_id: int, subtasks: object) -> None:
        current = [
            [row["title"], row["completed"]]
            for row in self.main.execute(
                "SELECT title, completed FROM subtasks WHERE task_id = ? ORDER BY position, id",
                (task_id,),
            )
        ]
        if not isinstance(subtasks, list) or subtasks == current:
            return
        self.main.execute("DELETE FROM subtasks WHERE task_id = ?", (task_id,))
        for position, item in enumerate(subtasks):
            title, completed = item
            self.main.execute(
                "INSERT INTO subtasks (task_id, title, completed, position) VALUES (?, ?, ?, ?)",
                (task_id, str(title), int(bool(completed)), position),
            )

    def _write_reading(self, uid: str, data: dict) -> bool:
        if uid not in self.ids:
            return False  # The file is on another device. The progress waits for it.
        book_id = int(self.ids[uid][1])
        values = {name: _book_value(name, data[name]) for name in (*READING_COLUMNS, "updated_at") if name in data}
        sets = ", ".join(f"{name} = ?" for name in values)
        self.main.execute(f"UPDATE books SET {sets} WHERE id = ?", (*values.values(), book_id))
        if data.get("page_count"):
            self.main.execute(
                "INSERT INTO book_sources (book_id, page_index, page_count) VALUES (?, ?, ?) "
                "ON CONFLICT(book_id) DO UPDATE SET page_index = excluded.page_index, "
                "page_count = excluded.page_count",
                (book_id, int(data.get("page_index") or 0), int(data["page_count"])),
            )
        return True

    def _write_online(self, uid: str, data: dict) -> bool:
        repository = self.main.execute(
            "SELECT id FROM reading_repositories WHERE url = ?", (str(data["repository"]),)
        ).fetchone()
        book_id = int(self.ids[uid][1]) if uid in self.ids else None
        if book_id is None and (repository is None or not data["entry_id"]):
            return False  # It waits for its repository.
        # An older version of the app sends no folders.
        values = {name: _book_value(name, data[name]) for name in (*READING_COLUMNS, "updated_at") if name in data}
        values["file_path"] = str(data["pages"])
        if book_id is None:
            values |= {"kind": ONLINE, "internal_copy": 0, "created_at": _book_value("created_at", data["created_at"])}
            names, marks = ", ".join(values), ", ".join("?" * len(values))
            cursor = self.main.execute(
                f"INSERT INTO books ({names}) VALUES ({marks})", tuple(values.values())
            )
            book_id = int(cursor.lastrowid)
            self.main.execute(
                "INSERT INTO book_sources (book_id, repository_id, entry_id) VALUES (?, ?, ?)",
                (book_id, repository["id"], str(data["entry_id"])),
            )
            self._remember(ONLINE, str(book_id), uid)
        else:
            sets = ", ".join(f"{name} = ?" for name in values)
            self.main.execute(f"UPDATE books SET {sets} WHERE id = ?", (*values.values(), book_id))
        self.main.execute(
            "UPDATE book_sources SET page_index = ?, page_count = ? WHERE book_id = ?",
            (int(data["page_index"]), int(data["page_count"]), book_id),
        )
        return True

    def _free_name(self, kind: Kind, wanted: str, local_id: str | None) -> str:
        name, number = wanted, 2
        while self.main.execute(
            f"SELECT 1 FROM {kind.table} WHERE {kind.key} = ? AND id != ?", (name, local_id or 0)
        ).fetchone():
            name = f"{wanted} ({number})"
            number += 1
        return name


_MISSING = object()


def _moment(value: str | None) -> str:
    try:
        parsed = parse_iso(value)
        return f"{max(0, int(parsed.timestamp() * 1000)):013d}" if parsed else ""
    except (ValueError, OverflowError, OSError):
        return ""


def _ahead(version: str) -> bool:
    return not VERSION.fullmatch(version) or int(version[:13]) > time.time() * 1000 + MOST_AHEAD


def _sane(column: str, declared: str, value: object) -> object:
    """A value that the pages can show. The database accepts anything in any column."""
    if value is None:
        return None
    if declared == "INTEGER":
        if not isinstance(value, int) or abs(value) >= 2**53:
            raise ValueError(f"{column} não é um número")
        return int(value)
    if declared == "REAL":
        if not isinstance(value, int | float) or not math.isfinite(value):
            raise ValueError(f"{column} não é um número")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{column} não é um texto")
    is_moment = column in MOMENTS or column.endswith(("_at", "_datetime"))
    if value and is_moment and datetime.fromisoformat(value).year not in YEARS:
        raise ValueError(f"{column} fora do calendário")
    if column == "color" and not COLOR.fullmatch(value):
        return PLAIN_COLOR
    return value


def _book_value(column: str, value: object) -> object:
    return _sane(column, "INTEGER" if column in ("favorite", "progress_percent") else "TEXT", value)


def _opens_only_sites(kind: str, data: dict) -> bool:
    if kind == "focus":  # Only what already ended is shared. One going on would be of this computer.
        return bool(data.get("started_at") and data.get("ended_at")) and data.get("state") in ("stopped", "completed")
    if kind == "episode":
        return not PATH.match(str(data.get("address") or ""))
    if kind == "anime" and not str(data.get("cover_url") or "https://").lower().startswith(("https://", "http://")):
        return False
    if kind not in ADDRESSES:
        return True
    column, starts = ADDRESSES[kind]
    return str(data.get(column) or "").lower().startswith(starts) and data.get("kind") != "folder"


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def _checked(record: object) -> dict:
    """Refuse malformed records instead of storing them and passing them on."""
    try:
        uid, kind, version = record["uid"], record["kind"], record["version"]
        data, deleted = record["data"], record["deleted"]
        valid = (
            UID.fullmatch(uid)
            and VERSION.fullmatch(version)
            and re.fullmatch(r"[a-z_]{1,40}", kind)
            and isinstance(data, dict)
            and isinstance(deleted, bool)
        )
    except (LookupError, TypeError):
        valid = False
    if not valid:
        raise LinkError("O outro aparelho enviou dados que o Taskfy não reconhece.")
    return {"uid": uid, "kind": kind, "version": version, "data": data, "deleted": deleted}
