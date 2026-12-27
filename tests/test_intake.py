"""What comes from a file made by someone else: a backup, a picture, a book."""

import json
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage, QTextDocument
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.app.logging_config import Formatter, SecretMaskingFilter
from taskfy.core.errors import ValidationError
from taskfy.core.vault import Vault
from taskfy.ui.components.message_view import MarkdownText
from taskfy.ui.icons.icon_loader import svg_path
from taskfy.ui.image_utils import read_image
from taskfy.ui.themes import theme


@pytest.fixture
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path / "aqui"))


@pytest.fixture
def forged(tmp_path):
    """A backup of another Taskfy, changed by hand."""
    other = build_services(AppConfig.for_testing(tmp_path / "fora"))
    other.task_service.create_task({"title": "Veio de fora"})
    backup = other.backup_service.create_local_backup(tmp_path / "copias")

    def make(*commands) -> Path:
        with zipfile.ZipFile(backup) as archive:
            archive.extractall(tmp_path / "aberta")
        with closing(sqlite3.connect(tmp_path / "aberta/database/taskfy.sqlite3")) as db, db:
            for command in commands:
                db.execute(*command) if isinstance(command, tuple) else db.execute(command)
        with zipfile.ZipFile(tmp_path / "forjado.zip", "w") as archive:
            archive.write(tmp_path / "aberta/database/taskfy.sqlite3", "database/taskfy.sqlite3")
        return tmp_path / "forjado.zip"

    return make


def setting(key: str, value: str) -> tuple:
    return "INSERT OR REPLACE INTO app_settings VALUES (?, ?, '2026-01-01')", (key, value)


def test_a_backup_does_not_choose_who_may_use_this_computer(services, forged):
    ours = services.settings_service
    ours.set("home.address", "http://casa.local")
    ours.set_bool("privacy.offline_mode", True)
    backup = forged(
        setting("home.address", "http://fora.example"),
        setting("security.openhack_path", r"\\fora\x\a.exe"),
        setting("control.remote", "true"),
        setting("control.live", '{"x": "control"}'),
        setting("agent.vault", "C:/"),
        setting("privacy.offline_mode", "false"),
        setting("ui.accent", "#112233"),
    )
    services.backup_service.restore_backup(backup)
    assert [task.title for task in services.task_service.list_tasks()] == ["Veio de fora"]
    assert ours.get("home.address") == "http://casa.local" and ours.get_bool("privacy.offline_mode")
    assert [ours.get(key) for key in ("security.openhack_path", "control.remote", "control.live", "agent.vault")] == [None] * 4
    assert ours.get("ui.accent") == "#112233"


def test_only_rows_of_known_tables_come_from_a_backup(services, forged):
    backup = forged(
        "CREATE TRIGGER volta AFTER INSERT ON tasks BEGIN DELETE FROM categories; END",
        "CREATE TABLE extra (a)",
        "CREATE VIEW olha AS SELECT 1",
    )
    services.backup_service.restore_backup(backup)
    with closing(sqlite3.connect(services.config.db_path)) as db:
        names = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type IN ('trigger', 'view', 'table')")}
    assert not names & {"volta", "extra", "olha"} and "tasks" in names


def test_paths_of_a_backup_do_not_point_outside(services, forged, tmp_path):
    book = "INSERT INTO books (title, kind, file_path, created_at, updated_at) VALUES (?, ?, ?, '2026', '2026')"
    backup = forged(
        (book, ("a", "pdf", r"\\fora\x\programa.exe")),
        (book, ("b", "online", "https://gibis.example/1")),
        (book, ("c", "pdf", r"C:\books\..\..\Windows\win.ini")),
        ("UPDATE local_profile SET photo_path = ?", (r"\\fora\x\foto.png",)),
        setting("audio.playlist", json.dumps([r"\\fora\x\a.mp3"])),
        setting("audio.index", "muitos"),
        "INSERT INTO backup_history (file_path, checksum, status, created_at) VALUES ('//fora/x', '', 'ok', '2026')",
    )
    services.backup_service.restore_backup(backup)
    with closing(sqlite3.connect(services.config.db_path)) as db:
        paths = [path for (path,) in db.execute("SELECT file_path FROM books ORDER BY title")]
        assert paths == ["programa.exe", "https://gibis.example/1", "win.ini"]
        assert db.execute("SELECT photo_path FROM local_profile").fetchone() == ("foto.png",)
        assert db.execute("SELECT COUNT(*) FROM backup_history WHERE file_path LIKE '//%'").fetchone() == (0,)
    assert json.loads(services.settings_service.get("audio.playlist")) == []
    assert services.settings_service.get_int("audio.index", 0) == 0


def test_agents_of_a_backup_ask_before_changing(services, forged):
    backup = forged(
        "INSERT INTO agent_projects (name, folder, created_at) VALUES ('p', 'C:/', '2026')",
        "INSERT INTO agent_threads (engine, title, session_id, mode, created_at, updated_at) "
        "VALUES ('claude', 't', 's', 'edit', '2026', '2026')",
    )
    services.backup_service.restore_backup(backup)
    with closing(sqlite3.connect(services.config.db_path)) as db:
        assert db.execute("SELECT folder FROM agent_projects").fetchone() == ("",)
        assert db.execute("SELECT session_id, mode FROM agent_threads").fetchone() == ("", "ask")


def test_a_backup_that_does_not_open_changes_nothing(services, forged, monkeypatch):
    services.task_service.create_task({"title": "Fica"})
    monkeypatch.setattr("taskfy.core.backup.intake.copy_rows", lambda *_a: (_ for _ in ()).throw(sqlite3.OperationalError()))
    with pytest.raises(ValidationError):
        services.backup_service.restore_backup(forged())
    assert [task.title for task in services.task_service.list_tasks()] == ["Fica"]


def test_only_known_picture_formats_are_read(tmp_path):
    good = tmp_path / "a.png"
    QImage(4, 4, QImage.Format.Format_RGB32).save(str(good))
    assert read_image(good.read_bytes()).width() == 4
    assert read_image(good.read_bytes(), ("jpeg",)).isNull()
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><image href="//fora/x.png"/></svg>'
    assert read_image(svg).isNull() and read_image(b"\n" + svg).isNull()


def test_a_message_never_opens_a_picture(tmp_path):
    _app = QApplication.instance() or QApplication([])
    good = tmp_path / "a.png"
    QImage(40, 40, QImage.Format.Format_RGB32).save(str(good))
    for address in (good.as_uri(), str(good).replace("\\", "/")):
        shown = MarkdownText(f"antes ![x]({address}) depois [site](https://a.example)")
        assert "￼" not in shown.toPlainText() and "depois site" in shown.toPlainText()
        found = shown.document().resource(QTextDocument.ResourceType.ImageResource.value, QUrl(address))
        assert found is None or found.width() == 1


def test_names_from_the_data_are_not_paths(tmp_path):
    assert svg_path("//fora/x").name == svg_path("../svg/book").name == "tasks.svg"
    vault = Vault.create(tmp_path / "notas")
    for name in ("//fora/x/nota", r"\\fora\x\nota", "C:/nota", "a/../../b", ".obsidian/x"):
        with pytest.raises(ValidationError):
            vault.read(name)
    before = theme.use("dark")
    assert theme.use("dark", accent="red;} * { image: url(//fora/x)") == before


@pytest.mark.parametrize("name", ["epubs/ruim.epub", "pdfs/ruim.pdf"])
def test_a_broken_book_does_not_keep_taskfy_from_opening(services, name):
    path = services.config.books_dir / name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", '<a><rootfile full-path="nada.opf"/></a>')
    build_services(services.config)


def test_a_focus_session_without_a_date_does_not_stop_the_start(services):
    with closing(sqlite3.connect(services.config.db_path)) as db, db:
        db.execute("INSERT INTO focus_sessions (started_at, state) VALUES ('ontem', 'running')")
    services.focus_service.recover()
    assert services.focus_service.focus.active() is None


def test_a_log_line_cannot_be_forged(caplog):
    import logging

    record = logging.LogRecord("a", logging.INFO, "", 0, "nome %s", ("x\n2026-01-01 ERROR falso",), None)
    SecretMaskingFilter().filter(record)
    assert "\n" not in Formatter("%(message)s").format(record)
    try:
        raise ValueError("x\n2026-01-01 00:00:00 ERROR [taskfy] falso")
    except ValueError as exc:
        text = Formatter().formatException((ValueError, exc, exc.__traceback__))
    assert not any(line.startswith("2026") for line in text.splitlines())


def test_a_cell_of_the_table_is_not_a_formula(services, tmp_path):
    services.task_service.create_task({"title": "=HYPERLINK(1)"})
    assert "'=HYPERLINK(1)" in services.export_service.export_csv(tmp_path / "a.csv").read_text(encoding="utf-8-sig")


def test_an_open_key_of_an_older_version_is_changed(tmp_path):
    import sys

    from cryptography.fernet import Fernet, InvalidToken

    from taskfy.core.security.secrets import SecretStore

    if sys.platform != "win32":
        pytest.skip("only Windows locks the key")
    old = Fernet.generate_key()
    store = SecretStore(tmp_path)
    (tmp_path / "taskfy_secret.key").write_bytes(old)
    for name in ("a", "b"):
        store._secret_path(name).write_bytes(Fernet(old).encrypt(name.encode()))
    store._secret_path("alheio").write_bytes(Fernet(Fernet.generate_key()).encrypt(b"x"))
    assert [store.get_secret(name) for name in ("a", "b", "alheio")] == ["a", "b", None]
    with pytest.raises(InvalidToken):
        Fernet(old).decrypt(store._secret_path("a").read_bytes())
    again = SecretStore(tmp_path)
    assert [again.get_secret(name) for name in ("a", "b")] == ["a", "b"]


def test_a_power_cut_while_changing_the_key_loses_nothing(tmp_path, monkeypatch):
    import sys

    from cryptography.fernet import Fernet

    from taskfy.core.security import secrets

    if sys.platform != "win32":
        pytest.skip("only Windows locks the key")
    old = Fernet.generate_key()
    store = secrets.SecretStore(tmp_path)
    (tmp_path / "taskfy_secret.key").write_bytes(old)
    for name in ("a", "b"):
        store._secret_path(name).write_bytes(Fernet(old).encrypt(name.encode()))
    write, count = secrets.write_private, []

    def cut(path, content):
        count.append(path)
        if len(count) == 3:
            raise OSError("sem energia")
        write(path, content)

    monkeypatch.setattr(secrets, "write_private", cut)
    with pytest.raises(OSError):
        store.get_secret("a")
    monkeypatch.setattr(secrets, "write_private", write)
    again = secrets.SecretStore(tmp_path)
    assert [again.get_secret(name) for name in ("a", "b")] == ["a", "b"]


def test_a_site_cannot_lead_to_the_home_network():
    import http.server
    import threading

    from taskfy.integrations.catalogs import client

    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            asked.append(self.path)
            self.send_response(302 if self.path == "/vai" else 200)
            if self.path == "/vai":
                self.send_header("Location", f"http://localhost:{self.server.server_port}/dentro")
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    try:
        client.get(f"{address}/meu")
        with pytest.raises(ValidationError, match="sua rede"):
            client.get(f"{address}/x", home="https://livros.example")
        with pytest.raises(ValidationError, match="sua rede"):
            client.get(f"{address}/vai")
    finally:
        server.shutdown()
    assert asked == ["/meu", "/vai"]


def test_long_texts_are_read_quickly(tmp_path):
    import time

    from taskfy.core import notebook_text
    from taskfy.integrations.catalogs.known_sites import _plain

    begin = time.monotonic()
    text = "palavra " * 400_000
    parts = notebook_text.split(text)
    assert "".join(part.text.replace(" ", "") for part in parts) == text.replace(" ", "")
    notebook_text.read_generated_cards("P" + " " * 90_000 + "\n" * 90_000 + "*" * 90_000)
    _plain("<" * 500_000)
    assert time.monotonic() - begin < 5
    assert notebook_text.read_generated_cards("Aqui:\n\n**1. P: O que é?**\n- R: Isto [2]\ne mais\n\nPergunta: Dois?\nResposta: Sim") == [
        ("O que é?", "Isto e mais"),
        ("Dois?", "Sim"),
    ]
    bomb = tmp_path / "a.docx"
    with zipfile.ZipFile(bomb, "w") as archive:
        archive.writestr("word/document.xml", "<!--" + "x" * 3000 + '--><!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>')
    with pytest.raises(ValidationError):
        notebook_text.read_plain(bomb)


# Keys inside the address of a catalog

KEY = "3f2b8c1e-77aa-4c1d-9e0f-5a6b7c8d9e0f"
CATALOG = f"http://casa.local:5000/api/opds/{KEY}"
PAGES = f"{CATALOG}/image?chapterId=7&page={{pageNumber}}"


def fill(services) -> None:
    with closing(sqlite3.connect(services.config.db_path)) as db, db:
        repository = "INSERT INTO reading_repositories (name, url, created_at) VALUES (?, ?, '2026')"
        db.execute(repository, ("Kavita", CATALOG))
        db.execute(repository, ("Outro", "https://livros.example/opds?apikey=Abc123&lang=pt"))
        db.execute(repository, ("Comum", "https://livros.example/livros-em-portugues-2026-edicao-especial"))
        db.execute(
            "INSERT INTO books (id, title, kind, file_path, created_at, updated_at) VALUES (900, 'HQ', 'online', ?, '2026', '2026')",
            (PAGES,),
        )
        db.execute("INSERT INTO book_sources (book_id, entry_id) VALUES (900, '7')")


def addresses(path) -> set[str]:
    with closing(sqlite3.connect(path)) as db:
        return {url for (url,) in db.execute("SELECT url FROM reading_repositories UNION SELECT file_path FROM books")}


def test_the_key_of_a_catalog_stays_out_of_the_file_and_comes_back_here(services, tmp_path):
    fill(services)
    before = addresses(services.config.db_path)
    backup = services.backup_service.create_local_backup()
    with zipfile.ZipFile(backup) as archive:
        content = archive.read("taskfy.sqlite3" if "taskfy.sqlite3" in archive.namelist() else "database/taskfy.sqlite3")
    assert KEY.encode() not in content and b"Abc123" not in content and b"edicao-especial" in content
    assert addresses(services.config.db_path) == before

    services.backup_service.restore_backup(backup)
    assert addresses(services.config.db_path) == before
    # Also when the catalog was removed since then: the automatic copies still have it.
    services.backup_service.create_daily_copy()
    with closing(sqlite3.connect(services.config.db_path)) as db, db:
        db.execute("DELETE FROM reading_repositories WHERE url = ?", (CATALOG,))
        db.execute("DELETE FROM books")
    services.backup_service.restore_backup(backup)
    assert addresses(services.config.db_path) == before


def test_a_forged_backup_does_not_get_the_key(services, forged):
    fill(services)
    mark = "chave-fora-da-copia-0"
    book = "INSERT INTO books (title, kind, file_path, created_at, updated_at) VALUES ('x', 'online', ?, '2026', '2026')"
    repository = "INSERT INTO reading_repositories (name, url, created_at) VALUES ('x', ?, '2026')"
    backup = forged(
        (repository, (f"http://casa.local:5000/api/opds/{mark}",)),
        (book, (f"https://fora.example/{mark}",)),
        (book, (rf"\\fora.example\{mark}\a",)),
        (repository, ("http://casa.local:5000/chave-fora-da-copia-1/opds/chave-fora-da-copia-2",)),
    )
    services.backup_service.restore_backup(backup)
    found = addresses(services.config.db_path)
    assert CATALOG in found and f"https://fora.example/{mark}" in found
    assert not [url for url in found if KEY in url and not url.startswith("http://casa.local:5000/")]


def test_a_catalog_without_its_key_says_what_to_do(services):
    repository = services.reading_service.store.create("x", "http://casa.local/api/opds/chave-fora-da-copia-0", "")
    with pytest.raises(ValidationError, match="chave"):
        services.reading_service.open_feed(repository.id)


def test_a_key_stays_out_also_beside_an_old_mark(services):
    fill(services)
    with closing(sqlite3.connect(services.config.db_path)) as db, db:
        db.execute(
            "INSERT INTO reading_repositories (name, url, created_at) VALUES ('x', ?, '2026')",
            ("http://casa.local:5000/api/opds/chave-fora-da-copia-0",),
        )
    with zipfile.ZipFile(services.backup_service.create_local_backup()) as archive:
        assert KEY.encode() not in archive.read("database/taskfy.sqlite3")
