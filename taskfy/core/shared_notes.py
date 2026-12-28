"""The notes that go to the other devices and to the backup.

The notes of a computer are files, and other programs write in them. This keeps the table `notes`, which the devices
exchange, equal to the files. Each row has the hash of the text that was last equal on both sides (`disk`), which tells
who changed since then. When both did, the two texts are kept, and one of them becomes another note.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from taskfy.core.database.connection import connection_scope
from taskfy.core.errors import TaskfyError
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.time_utils import utc_now_iso
from taskfy.core.vault import BASE, IMAGES, RESERVED, Stamp, Vault

logger = logging.getLogger(__name__)

NOTE_BYTES = 1_000_000  # A larger note stays on its computer.
MOST_BEFORE = 200  # How many older texts of a note are remembered, by their hash.
LONGEST_PATH = 240
MANY = 5  # When this many notes disappear at once, and they are most of them, the person is asked.
WRITTEN = (".md", BASE)  # What the devices exchange.
ATTACHMENTS = IMAGES | {".svg", ".pdf", ".canvas"}
ATTACHMENT_BYTES = 20_000_000
LINKED = "notes.linked"  # The folder that is kept equal to the table.
HELD = "notes.held"  # The folder from which most of the notes disappeared.
APART, MISSING = "apart", "missing"
_BAD = re.compile(r'[<>:"|?*\\\x00-\x1f]')


def hash_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:12]


def key_of(path: str) -> str:
    """Windows does not tell capitals apart, so two devices must not either."""
    return path.lower()


def copy_path(path: str, mark: str) -> str:
    """Where the other version of a note goes. Every device gives it the same name, so that it is kept only once."""
    name, dot, kind = path.rpartition(".")
    return f"{name} (outra versão {mark[:6]}){dot}{kind}"


def is_good_path(path: object) -> bool:
    """Whether a path told by another device is only the place of a note, and one that Windows accepts."""
    if not isinstance(path, str) or not path.endswith(WRITTEN) or len(path) > LONGEST_PATH or _BAD.search(path):
        return False
    parts = path.split("/")
    return all(part and not part.startswith((".", " ")) and not part.endswith((".", " ")) and not RESERVED.fullmatch(part) for part in parts)


def older(before: list[str], *marks: str) -> list[str]:
    return [*(item for item in before if item not in marks), *(mark for mark in marks if mark)][-MOST_BEFORE:]


class SharedNotes:
    def __init__(
        self,
        db_path: Path,
        settings: SettingsService,
        vault: Callable[[], Vault | None],
        use_vault: Callable[..., None],
    ):
        self.db_path = db_path
        self.settings = settings
        self._vault = vault
        self._use_vault = use_vault
        self._lock = threading.RLock()

    # Which folder

    def state(self) -> str:
        """APART when the folder and the devices have different notes and the person was not asked yet, MISSING when most
        of the notes disappeared from the folder, or nothing when all is well."""
        vault = self._vault()
        if not vault or self.settings.get(LINKED) == str(vault.folder):
            return ""
        if self.settings.get(HELD) == str(vault.folder):
            return MISSING
        return APART if self._live() and any(vault.files(WRITTEN)) else ""

    def waiting(self) -> int:
        """How many notes other devices sent to a computer that has no folder for them."""
        return 0 if self._vault() else self._live()

    def _live(self) -> int:
        with connection_scope(self.db_path) as db:
            return db.execute("SELECT COUNT(*) FROM notes WHERE deleted_at IS NULL").fetchone()[0]

    def join(self) -> None:
        """Put the notes of the folder and of the devices together. Nothing is deleted on either side."""
        with self._lock:
            if vault := self._vault():
                self._link(vault, forget=True)
                self.collect()
                self.place()

    def accept_missing(self) -> None:
        """The person did delete them, so they leave the other devices too."""
        with self._lock:
            if vault := self._vault():
                self._link(vault, forget=False)
                self._read(vault, ask=False)

    def _link(self, vault: Vault, *, forget: bool) -> None:
        if forget:
            with connection_scope(self.db_path) as db:
                db.execute("UPDATE notes SET disk = NULL, stamp = ''")
        self.settings.set(HELD, "")
        self.settings.set(LINKED, str(vault.folder))

    # From the files to the table

    def collect(self) -> None:
        with self._lock:
            vault = self._vault()
            if not vault:
                return
            if self.settings.get(LINKED) != str(vault.folder):
                if self.state():
                    return
                self._link(vault, forget=True)
            self._read(vault, ask=True)

    def _read(self, vault: Vault, *, ask: bool) -> None:
        # A folder that cannot be read raises an error here. Its notes would look deleted.
        files = {key_of(path): (path, stamp) for path, stamp in vault.files(WRITTEN, strict=True).items()}
        with connection_scope(self.db_path) as db:
            rows = {row["key"]: dict(row) for row in db.execute("SELECT id, key, path, hash, before, disk, stamp, deleted_at FROM notes")}
        had = [row for row in rows.values() if row["disk"] is not None and not row["deleted_at"]]
        gone = [row for row in rows.values() if row["disk"] is not None and row["key"] not in files]
        lost = [row for row in gone if row["disk"] == row["hash"]]
        if ask and len(lost) >= MANY and len(lost) * 2 > len(had):
            logger.warning("%s de %s notas sumiram da pasta. Nada foi apagado nos outros aparelhos.", len(lost), len(had))
            self.settings.set(HELD, str(vault.folder))
            self.settings.set(LINKED, "")
            return
        fresh = [
            (key, path, stamp)
            for key, (path, stamp) in files.items()
            if stamp.size <= NOTE_BYTES and is_good_path(path) and (key not in rows or rows[key]["stamp"] != _mark(stamp))
        ]
        with ThreadPoolExecutor(8 if len(fresh) > 8 else 1) as readers:
            texts = list(readers.map(lambda item: _text(vault, item[1]), fresh))
        with connection_scope(self.db_path) as db:
            for (key, path, stamp), text in zip(fresh, texts, strict=True):
                if text is not None:
                    self._compare(db, rows, key, path, stamp, text)
            for row in gone:
                if row in lost:
                    values = {"text": "", "hash": "", "before": older(json.loads(row["before"]), row["hash"]), "deleted_at": utc_now_iso()}
                    self._update(db, row, **values, disk=None, stamp="", updated_at=utc_now_iso())
                else:  # Another device changed it in the meantime, so it comes back.
                    self._update(db, row, disk=None, stamp="")

    def _compare(self, db, rows: dict[str, dict], key: str, path: str, stamp: Stamp, text: str) -> None:
        now, row, seen = hash_of(text), rows.get(key), {"stamp": _mark(stamp)}
        moment = _moment(stamp)
        if row is None:
            self._add(db, path, text, moment, disk=now, stamp=seen["stamp"])
            return
        before = json.loads(row["before"])
        if now in (row["disk"], row["hash"]):
            self._update(db, row, disk=now, **seen)
        elif row["deleted_at"] or row["disk"] == row["hash"]:
            # Written here, and not on another device. Writing wins over deleting.
            self._update(
                db, row, path=path, text=text, hash=now, before=older(before, row["hash"]), deleted_at=None, disk=now, updated_at=moment, **seen
            )
        else:
            if now not in before:
                other = copy_path(path, now)
                if key_of(other) not in rows:
                    self._add(db, other, text, moment)
            self._update(db, row, disk=now, **seen)  # Now `place` may write the text of the other device here.

    @staticmethod
    def _add(db, path: str, text: str, moment: str, disk: str | None = None, stamp: str = "") -> None:
        db.execute(
            "INSERT OR IGNORE INTO notes (key, path, text, hash, disk, stamp, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (key_of(path), path, text, hash_of(text), disk, stamp, moment, moment),
        )

    @staticmethod
    def _update(db, row: dict, **values: object) -> None:
        if "before" in values:
            values["before"] = json.dumps(values["before"])
        # Not when the text of another device arrived after the row was read. The next round sees both.
        db.execute(
            f"UPDATE notes SET {', '.join(f'{name} = ?' for name in values)} WHERE id = ? AND hash = ?",
            (*values.values(), row["id"], row["hash"]),
        )

    # From the table to the files

    def place(self) -> None:
        """Write in the folder what came from the other devices."""
        with self._lock:
            vault = self._vault()
            if not vault or self.settings.get(LINKED) != str(vault.folder):
                return
            with connection_scope(self.db_path) as db:
                rows = [
                    dict(row)
                    for row in db.execute(
                        "SELECT id, path, text, hash, disk, deleted_at FROM notes "
                        "WHERE (disk IS NULL AND deleted_at IS NULL) OR (disk IS NOT NULL AND disk != hash)"
                    )
                ]
            for row in rows:
                try:
                    done = self._write(vault, row)
                except (OSError, TaskfyError) as exc:
                    logger.warning("Uma nota de outro aparelho não pôde ser gravada: %s", type(exc).__name__)
                    continue
                if done:
                    with connection_scope(self.db_path) as db:
                        self._update(db, row, **done)

    @staticmethod
    def _write(vault: Vault, row: dict) -> dict | None:
        """What changes in the row, or None when the file has something that was not collected yet."""
        path = row["path"]
        if not is_good_path(path):
            return None
        if (stamp := vault.stamp(path)) is None:
            if row["disk"] is not None:
                return None
        else:
            text = _text(vault, path)
            if text is None or hash_of(text) not in (row["disk"], row["hash"]):
                return None
        if row["deleted_at"]:
            if stamp:
                vault.remove(path)
            return {"disk": None, "stamp": ""}
        if stamp is None or hash_of(text) != row["hash"]:
            vault.put(path, row["text"])
        return {"disk": row["hash"], "stamp": _mark(vault.stamp(path))}

    # Backup

    def export(self) -> Iterator[tuple[str, Path | str]]:
        """Every note and picture, by its path: a file, or the text of a note that is only in the table."""
        vault, taken = self._vault(), set()
        if vault:
            for path in vault.files(WRITTEN, strict=True):
                taken.add(key_of(path))
                yield path, vault.folder / path
            for path, stamp in vault.files(ATTACHMENTS).items():
                if stamp.size <= ATTACHMENT_BYTES:
                    yield path, vault.folder / path
        with connection_scope(self.db_path) as db:
            rows = db.execute("SELECT key, path, text, hash, disk FROM notes WHERE deleted_at IS NULL").fetchall()
        linked = vault and self.settings.get(LINKED) == str(vault.folder)
        for row in rows:
            if not is_good_path(row["path"]) or (linked and row["disk"] is not None):
                continue
            path = copy_path(row["path"], row["hash"]) if row["key"] in taken else row["path"]
            if key_of(path) not in taken:
                yield path, row["text"]

    def bring_back(self, source: Path, home: Path) -> None:
        """Put the notes of a backup in the folder of the notes, or in `home` when there is none.

        A note that is different now goes to the trash of the folder. The ones that are not in the backup stay.
        """
        found = [Path(root, name) for root, _folders, names in os.walk(source) for name in names]
        if not found:
            return
        with self._lock:
            if not (vault := self._vault()):
                self._use_vault(home, create=True)
                vault = self._vault()
            for file in found:
                path = file.relative_to(source).as_posix()
                try:
                    if file.suffix.lower() in WRITTEN:
                        text = file.read_text(encoding="utf-8-sig")
                        if vault.stamp(path) is None or _text(vault, path) != text:
                            vault.write(path, text, "substituir")
                    elif file.suffix.lower() in ATTACHMENTS and (target := vault.attachment(path)) and not target.exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(file, target)
                except (OSError, UnicodeDecodeError, TaskfyError) as exc:
                    logger.warning("Uma nota do backup não pôde voltar: %s", type(exc).__name__)


def _mark(stamp: Stamp | None) -> str:
    return f"{stamp.changed}-{stamp.size}" if stamp else ""


def _moment(stamp: Stamp) -> str:
    """When the file changed, so that writing without a connection is dated correctly."""
    try:
        moment = datetime.fromtimestamp(stamp.changed / 1e9, UTC)
    except (ValueError, OSError, OverflowError):
        return utc_now_iso()
    return moment.isoformat(timespec="seconds") if moment <= datetime.now(UTC) else utc_now_iso()


def _text(vault: Vault, path: str) -> str | None:
    """The text of a note, or None when it cannot be read, or not without spoiling it."""
    try:
        return vault.exact(path)
    except (OSError, TaskfyError):
        return None
