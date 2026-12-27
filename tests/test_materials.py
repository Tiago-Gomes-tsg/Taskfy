"""The folder of study materials, homework and what the person keeps from the AI."""

import json
import shutil
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.services import material_service
from taskfy.core.services.homework_service import is_late
from taskfy.core.services.material_service import (
    moment_of,
    moment_text,
    natural_order,
    spoken_passages,
)
from taskfy.core.time_utils import local_now
from taskfy.integrations.agents.claude_code import _rule_path
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.integrations.speech import lecture

SPEECH = "O protocolo secreto usa a palavra jabuticaba para começar."


@pytest.fixture
def services(tmp_path):
    built = build_services(AppConfig.for_testing(tmp_path / "dados"))
    yield built
    built.material_service.close()


@pytest.fixture
def folder(tmp_path, services):
    root = tmp_path / "Aulas"
    course = root / "Redes"
    course.mkdir(parents=True)
    for name in ("Aula 10.mp4", "Aula 2.mp4", "Aula 1.mp4"):
        (course / name).write_bytes(name.encode() * 9)
    (course / "Aula 1.srt").write_text(f"1\n00:01:05,000 --> 00:01:09,000\n{SPEECH}\n", encoding="utf-8")
    (course / "Notas.txt").write_text("O modem liga a casa ao provedor, e o roteador divide a conexão entre todos.", encoding="utf-8")
    services.material_service.choose(root)
    services.material_service.scan()
    return root


def by_title(services, title):
    return next(item for _name, items in services.material_service.courses() for item in items if item.title == title)


def finished(service, seconds=10):
    end = time.monotonic() + seconds
    while service._working and time.monotonic() < end:
        time.sleep(0.02)
    assert not service._working


# Folder


def test_classes_come_in_order_and_subtitles_are_not_listed(services, folder):
    (name, items), = services.material_service.courses()
    assert name == "Redes"
    assert [item.title for item in items] == ["Aula 1", "Aula 2", "Aula 10", "Notas"]
    assert sorted(["Aula 10", "aula 9", "Áula 1"], key=natural_order) == ["Áula 1", "aula 9", "Aula 10"]


def test_the_order_can_be_changed(services, folder):
    service = services.material_service
    service.move(by_title(services, "Aula 10"), -1)
    assert [item.title for item in service.courses()[0][1]][:3] == ["Aula 1", "Aula 10", "Aula 2"]
    service.move(by_title(services, "Aula 1"), -1)  # Already the first.
    assert service.next_of(by_title(services, "Aula 1")).title == "Aula 10"
    assert service.next_of(by_title(services, "Aula 2")) is None


def test_the_folder_is_shared_and_never_holds_the_data(services, folder, tmp_path):
    assert folder.resolve() in services.link.chosen_folders()
    with pytest.raises(ValidationError):
        services.material_service.choose(tmp_path)  # Has the data inside.
    assert services.material_service.folder() == folder.resolve()


def test_files_that_left_and_moved(services, folder):
    service = services.material_service
    services.link.scan_library()
    service.scan()
    moved = by_title(services, "Aula 2")
    service.mark_seen(moved, True)
    service.set_for_ai(moved, False)
    (folder / "Aula 2.mp4").parent.mkdir(exist_ok=True)
    shutil.move(folder / "Redes" / "Aula 2.mp4", folder / "Roteamento.mp4")
    (folder / "Redes" / "Aula 10.mp4").unlink()
    services.link.scan_library()
    service.scan()
    kept = by_title(services, "Roteamento")
    assert kept.id == moved.id and kept.seen_at and not kept.for_ai and kept.key == "Roteamento.mp4"
    assert "Aula 10" not in [item.title for _name, items in service.courses() for item in items]


def test_a_key_from_another_device_cannot_leave_the_folder(services, folder):
    services.material_service.materials.add([("../dados/taskfy.sqlite3", "other", 1, "")])
    item = services.material_service.by_key("../dados/taskfy.sqlite3")
    assert services.material_service.path(item) is None


def test_copying_keeps_the_original_and_never_replaces(services, folder, tmp_path):
    (tmp_path / "Aula 1.mp4").write_bytes(b"outra")
    assert services.material_service.add_files("Redes", [tmp_path / "Aula 1.mp4"]) == 1
    assert (tmp_path / "Aula 1.mp4").exists()
    assert (folder / "Redes" / "Aula 1 (2).mp4").read_bytes() == b"outra"
    with pytest.raises(ValidationError):
        services.material_service.add_files("../fora", [tmp_path / "Aula 1.mp4"])


# Reading


def test_a_video_with_subtitles_becomes_a_source_with_times(services, folder):
    service, notebook = services.material_service, services.notebook_service.create("Redes")
    service.use(by_title(services, "Aula 1"), notebook.id)
    finished(service)
    (passage,) = services.notebook_service.passages(notebook.id)
    assert passage.text == SPEECH and passage.place == "1:05" and moment_of(passage.place) == 65
    with pytest.raises(ValidationError):
        service.use(by_title(services, "Aula 1"), notebook.id)
    with pytest.raises(IntegrationUnavailableError):
        service.use(by_title(services, "Aula 2"), notebook.id)  # No subtitles and no speech recognition.


def test_what_was_heard_is_kept_and_goes_on(services, folder, monkeypatch):
    service, notebook = services.material_service, services.notebook_service.create("Redes")
    monkeypatch.setattr(material_service.whisper, "ready", lambda _folder: True)
    tries = []

    def hear(_folder, _path, _stop, said, start, keep):
        tries.append(start)
        said = [*said, (start, f"Trecho falado a partir do segundo {start}, sobre redes de computadores.")]
        keep(said, start + 300, 600)
        if len(tries) == 1:
            raise ValidationError("Parou.")
        return said

    monkeypatch.setattr(lecture, "transcribe", hear)
    service.use(by_title(services, "Aula 2"), notebook.id)
    finished(service)
    assert [job.error for job in service.jobs()] == ["Parou."]
    service.use(by_title(services, "Aula 2"), notebook.id)
    finished(service)
    assert tries == [0, 300] and not service.jobs()
    # In another notebook nothing is heard again.
    service.use(by_title(services, "Aula 2"), services.notebook_service.create("Prova").id)
    finished(service)
    assert tries == [0, 300]


def test_places_of_a_class():
    said = [(0, "a" * 500), (59, "b" * 500), (3700, "c")]
    assert [item.place for item in spoken_passages(said)] == ["0:00", "0:59"]
    assert moment_text(3700) == "1:01:40" and moment_of("1:01:40") == 3700
    assert moment_of("p. 12") is None and moment_of("Capítulo 1") is None


def test_subtitles_in_two_formats(tmp_path):
    file = tmp_path / "a.vtt"
    file.write_text("WEBVTT\n\n00:05.000 --> 00:07.000\n<c>Olá</c>\n\n01:00:06.000 --> 01:00:09.000\nOlá\nmundo\n", encoding="utf-8")
    assert lecture.read_subtitles(file) == [(5, "Olá"), (3606, "mundo")]


# Only of the person


def test_what_is_only_of_the_person_never_reaches_the_ai(services, folder, monkeypatch):
    service, notebooks = services.material_service, services.notebook_service
    notebook = notebooks.create("Redes")
    lesson = by_title(services, "Aula 1")
    service.use(lesson, notebook.id, for_ai=False)
    finished(service)
    box = ToolBox(services)
    services.link.scan_library()
    answers = [
        box.call("listar_cadernos", {}),
        box.call("ler_caderno", {"id": notebook.id}),
        box.call("buscar_no_caderno", {"id": notebook.id, "pergunta": "jabuticaba"}),
        box.call("resumo_do_caderno", {"id": notebook.id}),
        box.call("ver_materiais", {}),
        box.call("buscar_arquivos", {"busca": "Aula"}),
        box.call("ver_estudos", {}),
    ]
    assert not any("jabuticaba" in text or "Aula 1," in text or "Aula 1 " in text or "Aula 1.mp4" in text for text in answers)
    with pytest.raises(NotFoundError):
        box.call("marcar_aula", {"id": lesson.id, "vista": True})
    with pytest.raises(NotFoundError):
        box.call("adicionar_ao_caderno", {"caderno": "Cópia", "arquivo": "Aula 1.mp4"})
    # The search of the person finds it, and an entry that quotes it stays out of the tools.
    entry = notebooks.ask(notebook.id, "jabuticaba", threading.Event(), only_search=True)
    assert entry.citations and "jabuticaba" not in box.call("ler_caderno", {"id": notebook.id})
    sent = []
    monkeypatch.setattr(notebooks, "assistant", SimpleNamespace(can_ask=lambda: True, ask=lambda *a, **k: sent.append(a) or "Sim [1]"))
    for ask in (lambda: notebooks.ask(notebook.id, "jabuticaba", threading.Event()), lambda: notebooks.summarize(notebook.id, threading.Event())):
        with pytest.raises(ValidationError):
            ask()
    assert not sent
    kept = [str(path) for path in service.kept_from_ai()]
    assert any(path.endswith("Aula 1.mp4") for path in kept) and any(path.endswith("Aula 1.srt") for path in kept)
    service.set_for_ai(lesson, True)
    assert "jabuticaba" in box.call("buscar_no_caderno", {"id": notebook.id, "pergunta": "jabuticaba"})


def test_the_file_rules_of_the_agent():
    assert _rule_path(r"D:\Aulas\Aula [1] (a).mp4") == r"//d/Aulas/Aula \[1\] \(a\).mp4"


# Homework


def test_homework_is_a_task_that_can_wait(services, folder):
    service, notebook = services.homework_service, services.notebook_service.create("Redes")
    start = local_now().replace(microsecond=0) + timedelta(hours=2)
    made = service.give(notebook.id, "exercises", start, 0, "exercícios 1 a 5")
    task = services.task_service.get(made.task_id)
    assert task.title == "Exercícios: Redes, exercícios 1 a 5"
    assert datetime.fromisoformat(task.start_datetime) == start
    assert datetime.fromisoformat(task.due_datetime) - start == timedelta(minutes=40)
    late = service.change_time(made.id, local_now() - timedelta(days=2))
    assert is_late(late)
    service.set_done(made.id, True)
    assert not service.open_items() and services.notebook_service.study_days(notebook.id) == {local_now().date()}
    with pytest.raises(ValidationError):
        service.give(notebook.id, "lesson", start)
    services.task_service.delete_task(made.task_id)
    assert not service.items()


def test_free_times_and_short_breaks(services):
    service = services.homework_service
    tomorrow = (local_now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    lunch = SimpleNamespace(start=tomorrow.replace(hour=12), end=tomorrow.replace(hour=12, minute=30), label="almoço", light=True)
    evening = SimpleNamespace(start=tomorrow.replace(hour=19), end=tomorrow.replace(hour=21), label="noite", light=False)
    service.free_slots = lambda day: [lunch, evening] if day == tomorrow.date() else []
    assert [slot.label for slot in service.suggest("exercises")] == ["noite"]
    assert [slot.label for slot in service.suggest("cards")] == ["almoço", "noite"]
    assert not service.suggest("exercises", 180)


def test_homework_uses_the_free_times_of_the_schedule(services):
    assert services.homework_service.suggest("cards") == []  # Nothing is free before the person tells the routine.
    services.schedule_service.save_item({"kind": "sleep"})
    found = services.homework_service.suggest("exercises")
    free = [slot for ahead in range(7) for slot in services.schedule_service.free_slots((local_now() + timedelta(days=ahead)).date())]
    assert found and all(any(slot.start <= item.start < slot.end for slot in free) for item in found)


def test_the_agent_gives_homework_and_makes_achievements(services, folder):
    box, notebook = ToolBox(services), services.notebook_service.create("Redes")
    lesson = by_title(services, "Aula 2")
    day = (local_now() + timedelta(days=1)).strftime("%Y-%m-%dT19:00")
    assert "marcado para amanhã, 19:00" in box.call("passar_dever", {"caderno": "redes", "tipo": "videoaula", "inicio": day, "aula": lesson.id})
    with pytest.raises(ValidationError):
        box.call("passar_dever", {"caderno": "redes", "tipo": "cartoes", "inicio": "amanhã"})
    (item,) = services.homework_service.items(notebook.id)
    assert item.material == "Redes/Aula 2.mp4" and str(item.id) in box.call("ver_deveres", {})
    box.call("criar_conquista", {"area": "estudo", "titulo": "Primeira aula", "medida": "study.lessons", "meta": 1, "assunto": "Redes"})
    services.material_service.tie(lesson, notebook.id)
    box.call("marcar_aula", {"id": lesson.id, "vista": True})
    box.call("mudar_dever", {"id": item.id, "feito": True})
    assert [won.title for won in services.achievement_service.earned("study")] == ["Primeira aula"]
    assert "1 de 3 aulas vistas" in box.call("ver_estudos", {})


def test_the_list_of_what_was_here_survives_nonsense(services, folder):
    services.settings_service.set(material_service.SEEN_HERE, "{")
    assert services.material_service.scan() in (True, False)
    assert len(json.loads(services.settings_service.get(material_service.SEEN_HERE))) == 4
