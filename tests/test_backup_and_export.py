from __future__ import annotations

import json
import shutil
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError


def test_backup_contains_database_and_manifest(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    services.task_service.create_task({"title": "Backup test"})
    book = services.config.books_dir / "epubs" / "backup.epub"
    book.write_bytes(b"local book")

    backup_path = services.backup_service.create_local_backup(tmp_path / "out")

    assert backup_path.exists()
    with zipfile.ZipFile(backup_path) as archive:
        names = set(archive.namelist())
    assert "database/taskfy.sqlite3" in names
    assert "manifest.json" in names
    assert "books/epubs/backup.epub" in names
    assert not any("secret" in name.lower() for name in names)


def test_exports_csv_and_json(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    services.task_service.create_task({"title": "Export test", "description": "ok"})

    csv_path = services.export_service.export_csv(tmp_path / "tasks.csv")
    json_path = services.export_service.export_json(tmp_path / "tasks.json")
    report_path = services.export_service.export_simple_report(tmp_path / "report.txt")

    assert "Export test" in csv_path.read_text(encoding="utf-8")
    assert json.loads(json_path.read_text(encoding="utf-8"))[0]["title"] == "Export test"
    assert "Taskfy - relatório simples" in report_path.read_text(encoding="utf-8")


def test_backup_includes_changes_still_in_the_write_ahead_log(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    with closing(sqlite3.connect(services.config.db_path)) as other:
        other.execute("SELECT COUNT(*) FROM tasks").fetchone()
        services.task_service.create_task({"title": "recente"})
        backup = services.backup_service.create_local_backup(tmp_path / "out")
    with zipfile.ZipFile(backup) as archive:
        archive.extract("database/taskfy.sqlite3", tmp_path)
    with closing(sqlite3.connect(tmp_path / "database" / "taskfy.sqlite3")) as copy:
        assert copy.execute("SELECT title FROM tasks").fetchall() == [("recente",)]


def test_restore_on_another_computer(tmp_path):
    first = build_services(AppConfig.for_testing(tmp_path / "a"))
    image = tmp_path / "foto.png"
    image.write_bytes(b"png")
    first.task_service.create_task({"title": "com imagem", "image_path": str(image)})
    backup = first.backup_service.create_local_backup(tmp_path / "out")
    # The second computer cannot reach the files of the first one.
    shutil.rmtree(first.config.attachments_dir)

    second = build_services(AppConfig.for_testing(tmp_path / "b"))
    second.task_service.create_task({"title": "outra"})
    safety_copy = second.backup_service.restore_backup(backup)

    [task] = second.task_service.list_tasks()
    assert task.title == "com imagem"
    assert Path(task.image_path).is_relative_to(second.config.attachments_dir.resolve())
    assert Path(task.image_path).read_bytes() == b"png"

    second.backup_service.restore_backup(safety_copy)
    assert [task.title for task in second.task_service.list_tasks()] == ["outra"]


@pytest.mark.parametrize("content", [b"nada", None])
def test_restore_rejects_other_files_and_changes_nothing(tmp_path, content):
    services = build_services(AppConfig.for_testing(tmp_path))
    services.task_service.create_task({"title": "fica"})
    bad = tmp_path / "ruim.zip"
    if content:
        bad.write_bytes(content)
    else:
        with zipfile.ZipFile(bad, "w") as archive:
            archive.writestr("database/taskfy.sqlite3", b"lixo" * 500)
    with pytest.raises(ValidationError):
        services.backup_service.restore_backup(bad)
    assert [task.title for task in services.task_service.list_tasks()] == ["fica"]


def test_daily_copy_runs_once_a_day_and_keeps_seven(tmp_path):
    backups = build_services(AppConfig.for_testing(tmp_path)).backup_service
    backups.automatic_dir.mkdir(parents=True)
    for day in range(1, 10):
        (backups.automatic_dir / f"diario-2020-01-0{day}.sqlite3").write_bytes(b"")
    assert backups.create_daily_copy() is not None
    assert backups.create_daily_copy() is None
    names = sorted(path.name for path in backups.list_automatic_copies())
    assert len(names) == 7 and names[0] == "diario-2020-01-04.sqlite3"
