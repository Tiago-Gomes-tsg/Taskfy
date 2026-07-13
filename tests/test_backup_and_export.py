from __future__ import annotations

import json
import zipfile

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig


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
    assert "Taskfy - relatorio simples" in report_path.read_text(encoding="utf-8")
