"""The notes between the devices and in the backup."""

from __future__ import annotations

import os
import zipfile

import pytest
from test_link import _query, group, pair, sync  # noqa: F401

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.shared_notes import APART, MISSING, copy_path, hash_of, is_good_path
from taskfy.core.vault import Vault
from taskfy.link.sync import make_uid


@pytest.fixture()
def device(group, tmp_path):  # noqa: F811
    def make(name: str, notes: dict[str, str] | None = None, *, folder: bool = True):
        services = group(name)
        if folder:
            services.agent_service.use_vault(tmp_path / f"notas {name}", create=True)
            for path, text in (notes or {}).items():
                services.agent_service.vault().write(path, text)
        return services

    return make


def vault(services) -> Vault:
    return services.agent_service.vault()


def texts(services) -> dict[str, str]:
    return {path[:-3]: vault(services).exact(path) for path in vault(services).files()}


def trash(services) -> list[str]:
    folder = vault(services).folder / ".trash"
    return [path.read_text(encoding="utf-8") for path in folder.glob("*.md")] if folder.is_dir() else []


def test_notes_travel_and_are_deleted_everywhere(device):
    pc, other = device("pc", {"Projetos/App": "# App\nação", "Ideias": "uma"}), device("outro", {"Só daqui": "x"})
    pair(other, pc)
    sync(other, pc)
    assert texts(pc) == texts(other) == {"Projetos/App": "# App\nação", "Ideias": "uma", "Só daqui": "x"}

    vault(other).write("Ideias", "duas", "substituir")
    vault(pc).rename("Projetos/App", "Projetos/Programa")
    sync(other, pc)
    assert texts(pc) == texts(other) == {"Projetos/Programa": "# App\nação", "Ideias": "duas", "Só daqui": "x"}
    position = pc.link.sync.collect()
    sync(other, pc)
    assert pc.link.sync.collect() == position, "nothing changed, so nothing is sent"

    vault(pc).remove("Só daqui")
    sync(pc, other)
    assert "Só daqui" not in texts(other) and "x" in trash(other)
    assert all(row[0] != "x" for row in _query(other, "SELECT text FROM notes")), "the text of a deleted note does not stay"
    vault(other).write("Só daqui", "de novo")
    sync(other, pc)
    assert texts(pc)["Só daqui"] == "de novo"


def test_the_same_note_changed_on_both_sides_keeps_the_two(device):
    pc, other = device("pc", {"Plano": "base"}), device("outro")
    pair(other, pc)
    sync(other, pc)
    vault(pc).write("Plano", "do pc", "substituir")
    vault(other).write("Plano", "do outro", "substituir")
    sync(other, pc)
    sync(pc, other)
    assert texts(pc) == texts(other) and sorted(texts(pc).values()) == ["do outro", "do pc"]
    assert [name for name in texts(pc) if "outra versão" in name]
    # Many versions of one side are one line of edits, and not a clash.
    for number in range(5):
        vault(pc).write("Plano", f"versão {number}", "substituir")
        pc.link.sync.collect()
    sync(pc, other)
    assert texts(other)["Plano"] == "versão 4" and len(texts(other)) == 2


@pytest.mark.parametrize("deleted_first", [True, False])
def test_writing_wins_over_deleting(device, deleted_first):
    pc, other = device("pc", {"Plano": "base"}), device("outro")
    pair(other, pc)
    sync(other, pc)
    steps = [lambda: vault(pc).remove("Plano"), lambda: vault(other).write("Plano", "mudou", "substituir")]
    for step, services in zip(steps, (pc, other), strict=True) if deleted_first else reversed(list(zip(steps, (pc, other), strict=True))):
        step()
        services.link.sync.collect()
    sync(other, pc)
    sync(pc, other)
    assert texts(pc) == texts(other) and list(texts(pc).values()) == ["mudou"]


def test_what_is_being_written_here_is_not_replaced(device):
    """The file changes after the folder was read and before the text of the other device is written."""
    pc, other = device("pc", {"Plano": "base"}), device("outro")
    pair(other, pc)
    sync(other, pc)
    vault(other).write("Plano", "do outro", "substituir")
    notes = pc.shared_notes
    place = notes.place
    notes.place = None
    original = type(notes).place
    type(notes).place = lambda self: None if self is notes else original(self)
    try:
        sync(other)
    finally:
        type(notes).place = original
        del notes.place
    vault(pc).write("Plano", "do pc", "substituir")
    place()
    assert texts(pc) == {"Plano": "do pc"}
    sync(pc, other)
    assert texts(pc) == texts(other) and sorted(texts(pc).values()) == ["do outro", "do pc"]


def test_two_folders_with_notes_are_joined_only_when_asked(device, tmp_path):
    pc, other = device("pc", {"Plano": "um", "Igual": "x"}), device("outro", folder=False)
    pair(other, pc)
    sync(other, pc)
    assert other.shared_notes.waiting() == 2
    mine = Vault.create(tmp_path / "minhas")
    for path, text in (("Plano", "outro texto"), ("Igual", "x"), ("Minha", "y")):
        mine.write(path, text)
    other.agent_service.use_vault(mine.folder)
    sync(other, pc)
    assert other.shared_notes.state() == APART and len(texts(other)) == 3 and len(texts(pc)) == 2
    other.shared_notes.join()
    assert other.shared_notes.state() == ""
    sync(other, pc)
    assert texts(pc) == texts(other) and sorted(texts(pc).values()) == ["outro texto", "um", "x", "y"]


def test_a_folder_that_lost_most_notes_does_not_empty_the_others(device):
    pc, other = device("pc", {f"Nota {number}": str(number) for number in range(8)}), device("outro")
    pair(other, pc)
    sync(other, pc)
    for path in list(vault(pc).files())[:6]:
        (vault(pc).folder / path).unlink()
    sync(pc, other)
    assert pc.shared_notes.state() == MISSING and len(texts(other)) == 8
    pc.shared_notes.join()
    assert len(texts(pc)) == 8 and pc.shared_notes.state() == ""
    for path in list(vault(pc).files())[:6]:
        (vault(pc).folder / path).unlink()
    sync(pc, other)
    pc.shared_notes.accept_missing()
    sync(pc, other)
    assert len(texts(pc)) == len(texts(other)) == 2


def test_a_folder_that_cannot_be_read_deletes_nothing(device, monkeypatch):
    pc, other = device("pc", {"Pasta/Nota": "a", "Outra": "b"}), device("outro")
    pair(other, pc)
    sync(other, pc)
    real = os.scandir

    def scandir(path):
        if str(path).endswith("Pasta"):
            raise PermissionError
        return real(path)

    monkeypatch.setattr("taskfy.core.vault.os.scandir", scandir)
    sync(pc, other)
    monkeypatch.undo()
    assert len(texts(other)) == 2


def test_another_device_cannot_choose_where_to_write(device, tmp_path):
    pc = device("pc")
    for bad in ("../fora.md", "C:/fora.md", ".obsidian/x.md", "a/../../b.md", "//casa/x.md", "nul.md", "a:b.md", "x.exe", "a\\b.md", "a./b.md", ""):
        assert not is_good_path(bad), bad
        record = {
            "uid": make_uid("note", "", bad), "kind": "note", "version": f"1767225600000-0000-{'a' * 32}", "deleted": False,
            "data": {"key": bad, "path": bad, "text": "mal", "hash": hash_of("mal"), "before": [], "deleted_at": None,
                     "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"},
        }  # fmt: skip
        pc.link.sync.apply([record])
    assert _query(pc, "SELECT COUNT(*) FROM notes") == [(0,)] and texts(pc) == {}
    assert not list(tmp_path.rglob("fora.md"))


def test_backup_has_the_notes_and_brings_them_back(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path / "um"))
    services.agent_service.use_vault(tmp_path / "notas", create=True)
    folder = vault(services)
    folder.write("Estudo/Célula", "primeira")
    folder.write("Apagada", "volta")
    (folder.folder / "Estudo" / "foto.png").write_bytes(b"png")
    (folder.folder / "programa.exe").write_bytes(b"MZ")
    saved = services.backup_service.create_local_backup(tmp_path)
    with zipfile.ZipFile(saved) as archive:
        inside = {name for name in archive.namelist() if name.startswith("notes/")}
    assert inside == {"notes/Estudo/Célula.md", "notes/Apagada.md", "notes/Estudo/foto.png"}

    folder.write("Estudo/Célula", "segunda", "substituir")
    folder.remove("Apagada")
    folder.write("Nova", "fica")
    services.backup_service.restore_backup(saved)
    assert texts(services) == {"Estudo/Célula": "primeira", "Apagada": "volta", "Nova": "fica"}
    assert "segunda" in trash(services)

    # On a new computer there is no folder yet.
    fresh = build_services(AppConfig.for_testing(tmp_path / "dois"))
    fresh.backup_service.restore_backup(saved)
    assert texts(fresh) == {"Estudo/Célula": "primeira", "Apagada": "volta"}
    assert (vault(fresh).folder / "Estudo" / "foto.png").read_bytes() == b"png"


def test_restoring_is_an_edit_for_the_other_devices(device, tmp_path):
    pc, other = device("pc", {"Plano": "antes"}), device("outro")
    pair(other, pc)
    sync(other, pc)
    saved = pc.backup_service.create_local_backup(tmp_path)
    vault(pc).write("Plano", "depois", "substituir")
    sync(pc, other)
    pc.backup_service.restore_backup(saved)
    sync(pc, other)
    assert texts(pc) == texts(other) == {"Plano": "antes"}


def test_notes_only_from_the_phone_are_in_the_backup(device, tmp_path):
    pc, other = device("pc", {"Plano": "um"}), device("outro", folder=False)
    pair(other, pc)
    sync(other, pc)
    saved = other.backup_service.create_local_backup(tmp_path)
    fresh = build_services(AppConfig.for_testing(tmp_path / "novo"))
    fresh.backup_service.restore_backup(saved)
    assert texts(fresh) == {"Plano": "um"}


def test_name_of_the_other_version():
    assert copy_path("Pasta/Plano.md", "abcdef123456") == "Pasta/Plano (outra versão abcdef).md"
