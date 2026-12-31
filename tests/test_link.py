from __future__ import annotations

import hashlib
import json
import re
import socket
import ssl
import sys
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs.model import Entry
from taskfy.integrations.speech.tone import Tone
from taskfy.link import discovery, pairing
from taskfy.link import http as http_module
from taskfy.link import knock as knock_module
from taskfy.link import sync as sync_module
from taskfy.link.errors import LinkError, UnreachableError
from taskfy.link.http import open_request, parse_range, see_certificate
from taskfy.link.knock import commitment, is_near
from taskfy.link.library import SharedFolder, safe_name
from taskfy.link.service import LinkService
from taskfy.link.store import get_meta


@pytest.fixture()
def group(tmp_path, monkeypatch):
    """Makes devices that talk through 127.0.0.1, each with its own data."""
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    # The rounds run only when a test asks for them.
    monkeypatch.setattr(LinkService, "_work", lambda self: None)
    made = []

    def make(name: str, config: AppConfig | None = None):
        config = config or AppConfig.for_testing(tmp_path / name)
        is_new = not config.db_path.exists()
        services = build_services(config)
        if is_new:
            # Real devices are not set up in the same second.
            created = f"2026-01-01T00:{len(made):02}:00+00:00"
            _query(
                services,
                "UPDATE local_profile SET created_at = ?, updated_at = ?",
                created,
                created,
            )
        link = services.link
        link._preferred_port, link._host, link._discovery_port = 0, "127.0.0.1", 0
        link.settings.set("link.name", name)
        link.start()
        made.append(link)
        return services

    yield make
    for link in made:
        link.stop()


def pair(new, member) -> None:
    code = member.link.open_code()
    new.link.join("127.0.0.1", member.link.port, code)


def sync(*all_services) -> None:
    for _round in range(2):
        for services in all_services:
            services.link.sync_all()


def titles(services) -> list[str]:
    return sorted(task.title for task in services.task_service.list_tasks())


def add_task(services, title: str, **values):
    return services.task_service.create_task({"title": title, **values})


# Who gets in


def test_strangers_are_refused(group):
    pc = group("pc")
    seen = see_certificate("127.0.0.1", pc.link.port)
    assert seen == pc.link.identity.fingerprint
    for path in ("/", "/library", "/files/" + "0" * 32, "/qualquer"):
        for headers in ({}, {"X-Taskfy-Device": "a" * 32, "Authorization": "Bearer x"}):
            with pytest.raises(LinkError) as error:
                open_request("127.0.0.1", pc.link.port, seen, "GET", path, headers=headers)
            assert error.value.status == 401


def test_code_works_once_and_wrong_codes_run_out(group, monkeypatch):
    pc, notebook, other = group("pc"), group("notebook"), group("outro")
    with pytest.raises(LinkError, match="Não há um código aberto"):
        notebook.link.join("127.0.0.1", pc.link.port, "2" * 12)
    code = pc.link.open_code()
    notebook.link.join("127.0.0.1", pc.link.port, "-".join((code[:4], code[4:8], code[8:])).lower())
    assert [peer.name for peer in pc.link.devices()] == ["notebook"]
    assert [peer.name for peer in notebook.link.devices()] == ["pc"]
    with pytest.raises(LinkError):
        other.link.join("127.0.0.1", pc.link.port, code)

    code = pc.link.open_code()
    wrong = ("3" if code[0] != "3" else "4") + code[1:]
    monkeypatch.setattr(pairing, "MAX_FAILURES", 5)
    for _attempt in range(5):
        with pytest.raises(LinkError, match="incorreto"):
            other.link.join("127.0.0.1", pc.link.port, wrong)
    with pytest.raises(LinkError, match="Não há um código aberto"):
        other.link.join("127.0.0.1", pc.link.port, code)
    with pytest.raises(ValidationError):
        other.link.join("127.0.0.1", pc.link.port, "curto")


def said_yes() -> threading.Event:
    agreed = threading.Event()
    agreed.set()
    return agreed


def enter(new, member, *, allowed=True, seen=None):
    """Ask to enter and answer on the other side, as its owner would."""

    def answer(subject):
        if subject == "knock" and (knock := member.link.door.waiting()):
            numbers.append(knock.number)
            member.link.answer_knock(knock.ticket, allowed)

    numbers = seen if seen is not None else []
    member.link.listen(answer)
    return new.link.ask_to_join("127.0.0.1", member.link.port, numbers.append, threading.Event(), said_yes())


def test_entering_with_permission_instead_of_a_code(group):
    pc, notebook = group("pc"), group("notebook")
    numbers = []
    assert enter(notebook, pc, seen=numbers).name == "pc"
    assert len(numbers) == 2 and numbers[0] == numbers[1] and len(numbers[0]) == 6
    add_task(notebook, "Do notebook")
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) and "Do notebook" in titles(pc)


def test_a_refusal_keeps_it_out_and_stops_the_insistence(group):
    pc, notebook = group("pc"), group("notebook")
    with pytest.raises(LinkError, match="recusado"):
        enter(notebook, pc, allowed=False)
    with pytest.raises(LinkError, match="recusou há pouco"):
        enter(notebook, pc)
    assert pc.link.devices() == [] and notebook.link.devices() == []


def test_nobody_enters_before_the_click(group):
    pc = group("pc")
    door, about = pc.link.door, {"name": "Celular", "kind": "phone"}

    def send(path, **data):
        body = json.dumps(data).encode()
        with open_request("127.0.0.1", pc.link.port, pc.link.identity.fingerprint, "POST", path, body=body) as reply:
            return json.loads(reply.read())

    ask = {"id": "a" * 32, "fingerprint": "b" * 64, "me": about, "commitment": commitment("n")}
    ticket = send("/pair/ask", **ask)["ticket"]
    # Without showing its value, there is no number and nothing to allow.
    assert door.waiting() is None and not pc.link.answer_knock(ticket, True)
    with pytest.raises(LinkError):
        send("/pair/show", ticket=ticket, nonce="outro")
    with pytest.raises(LinkError):
        send("/pair/show", ticket=ticket, nonce="n")

    ticket = send("/pair/ask", **ask)["ticket"]
    send("/pair/show", ticket=ticket, nonce="n")
    assert send("/pair/wait", ticket=ticket) == {"waiting": True}
    with pytest.raises(LinkError, match="não vale mais"):
        send("/pair/wait", ticket="x")
    with pytest.raises(LinkError, match="Outro aparelho"):
        send("/pair/ask", **ask | {"id": "c" * 32})
    door._knock.heard -= 11  # It gave up.
    assert door.waiting() is None and not pc.link.answer_knock(ticket, True)
    assert pc.link.devices() == []
    assert is_near("192.168.0.4") and not is_near("8.8.8.8") and not is_near("100.101.2.3")


def test_someone_in_the_middle_shows_another_number(group):
    pc, notebook, attacker = group("pc"), group("notebook"), group("intruso")
    numbers = []

    def pass_on(request):
        data = request.json()
        if "fingerprint" in data:
            data["fingerprint"] = attacker.link.identity.fingerprint
        with open_request(
            "127.0.0.1", pc.link.port, pc.link.identity.fingerprint, "POST", request.path, body=json.dumps(data).encode()
        ) as reply:
            return json.loads(reply.read())

    attacker.link.routes._routes.insert(0, ("POST", re.compile("/pair/.*"), pass_on, True))

    def compare(subject):
        if subject == "knock":
            knock = pc.link.door.waiting()
            numbers.append(knock.number)
            pc.link.answer_knock(knock.ticket, False)

    pc.link.listen(compare)
    with pytest.raises(LinkError, match="recusado"):
        notebook.link.ask_to_join("127.0.0.1", attacker.link.port, numbers.append, threading.Event(), said_yes())
    assert len(numbers) == 2 and numbers[0] != numbers[1]


def test_someone_in_the_middle_cannot_pair(group, monkeypatch):
    """The attacker shows its own certificate and passes the messages on to the real device."""
    pc, notebook, attacker = group("pc"), group("notebook"), group("intruso")
    code = pc.link.open_code()

    def pass_on(request):
        fingerprint = pc.link.identity.fingerprint
        with open_request(
            "127.0.0.1", pc.link.port, fingerprint, "POST", "/pair", body=request.body
        ) as reply:
            return json.loads(reply.read())

    attacker.link.routes._routes.insert(0, ("POST", re.compile("/pair"), pass_on, True))
    with pytest.raises(LinkError):
        notebook.link.join("127.0.0.1", attacker.link.port, code)
    assert pc.link.devices() == [] and notebook.link.devices() == []


def test_another_certificate_never_receives_the_password(group):
    pc, notebook, intruder = group("pc"), group("notebook"), group("intruso")
    pair(notebook, pc)
    received = []
    intruder.link._server._server.RequestHandlerClass.authorize = staticmethod(
        lambda device, token: received.append(token)
    )
    notebook.link.store.save_peer(pc.link.device_id, port=intruder.link.port)
    with pytest.raises(UnreachableError):
        notebook.link.ask(pc.link.device_id, "GET", "/library")
    assert received == []


def test_devices_of_a_group_meet_and_a_removed_one_is_refused_by_all(group):
    pc, notebook, phone = group("pc"), group("notebook"), group("celular")
    pair(notebook, pc)
    pair(phone, pc)
    sync(pc, notebook, phone)
    assert {peer.name for peer in phone.link.devices()} == {"pc", "notebook"}
    assert phone.link.ask(notebook.link.device_id, "GET", "/library")["files"] == []

    pc.link.remove_device(phone.link.device_id)
    with pytest.raises(LinkError) as error:
        phone.link.ask(pc.link.device_id, "GET", "/library")
    assert error.value.status == 401
    sync(pc, notebook)
    assert [peer.name for peer in notebook.link.devices()] == ["pc"]
    with pytest.raises(LinkError) as error:
        phone.link.ask(notebook.link.device_id, "GET", "/library")
    assert error.value.status == 401

    pair(phone, pc)
    sync(pc, notebook, phone)
    assert {peer.name for peer in notebook.link.devices()} == {"pc", "celular"}


def test_plain_and_silent_connections_do_not_block_the_server(group):
    pc, notebook = group("pc"), group("notebook")
    silent = [socket.create_connection(("127.0.0.1", pc.link.port)) for _ in range(5)]
    silent[0].sendall(b"GET / HTTP/1.1\r\n\r\n")
    pair(notebook, pc)
    assert notebook.link.ask(pc.link.device_id, "GET", "/library") == {"files": []}
    for connection in silent:
        connection.close()


def test_oversized_and_malformed_requests(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    ask = notebook.link.ask
    for records in (
        None,
        [1],
        [{"uid": "x"}],
        [{"uid": "a" * 32, "kind": "task; DROP", "version": "9"}],
    ):
        with pytest.raises(LinkError):
            ask(
                pc.link.device_id,
                "POST",
                "/sync",
                {"me": {"name": "n", "kind": "phone"}, "records": records},
            )
    with pytest.raises(LinkError):
        ask(pc.link.device_id, "POST", "/library", {"files": [{"file_id": "../../x"}]})
    context = ssl._create_unverified_context()
    with pytest.raises(HTTPError) as error:
        big = UrlRequest(f"https://127.0.0.1:{pc.link.port}/pair", data=b"x" * 20_000)
        urlopen(big, context=context, timeout=5)
    assert error.value.code == 413


def test_other_parts_can_add_addresses(group):
    from taskfy.link.http import StreamReply

    pc, notebook = group("pc"), group("notebook")
    pc.link.routes.add(
        "GET", "/eco/<texto>", lambda r: {"texto": r.params["texto"], "de": r.device_id}
    )
    pc.link.routes.add("POST", "/conta", lambda r: StreamReply(f"{i}\n".encode() for i in range(3)))
    pair(notebook, pc)
    assert notebook.link.ask(pc.link.device_id, "GET", "/eco/ol%C3%A1") == {
        "texto": "olá",
        "de": notebook.link.device_id,
    }
    with notebook.link.request(pc.link.device_id, "POST", "/conta", {}) as reply:
        assert list(reply.lines()) == [b"0\n", b"1\n", b"2\n"]


# The same data everywhere


def test_first_sync_joins_both_sides(group):
    pc, notebook = group("pc"), group("notebook")
    add_task(pc, "Do PC", subtasks=["um", "dois"])
    add_task(notebook, "Do notebook")
    categories = len(pc.category_service.list_categories())
    pair(notebook, pc)
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) == ["Do PC", "Do notebook"]
    assert len(notebook.category_service.list_categories()) == categories
    copy = next(task for task in notebook.task_service.list_tasks() if task.title == "Do PC")
    assert [item.title for item in notebook.task_service.list_subtasks(copy.id)] == ["um", "dois"]


def test_edits_and_deletions_travel_and_the_last_one_wins(group):
    pc, notebook = group("pc"), group("notebook")
    task = add_task(pc, "Original")
    pair(notebook, pc)
    sync(notebook, pc)
    copy = notebook.task_service.list_tasks()[0]

    pc.task_service.update_task(task.id, {"title": "Mudou no PC"})
    pc.link.sync.collect()
    time.sleep(1.1)
    notebook.task_service.update_task(copy.id, {"title": "Mudou no notebook"})
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) == ["Mudou no notebook"]

    _delete(notebook, "tasks", copy.id)
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) == []


def test_notebooks_travel_with_the_text_and_the_citations(group):
    pc, other = group("pc"), group("outro")
    # The numbers of the rows differ between the devices.
    old = other.notebook_service.create("Só daqui")
    other.notebook_service.add_text(old.id, "Outra coisa", "O gato dorme no telhado da casa.")
    book = pc.notebook_service.create("Biologia")
    pc.notebook_service.add_text(book.id, "Célula", "A mitocôndria produz energia para a célula.")
    pc.notebook_service.ask(book.id, "mitocôndria", Event())
    pair(other, pc)
    sync(other, pc)

    service = other.notebook_service
    copy = next(item for item in service.list_notebooks() if item.name == "Biologia")
    (entry,) = service.entries(copy.id)
    assert entry.citations[0].source_id == service.sources(copy.id)[0].id
    assert "mitocôndria" in service.context(entry.citations[0])
    assert service.ask(copy.id, "energia", Event()).citations[0].title == "Célula"
    service.save_note(copy.id, "Lembrar", "Cai na prova")
    before = pc.link.sync.collect()
    sync(other, pc)
    assert [item.title for item in pc.notebook_service.entries(book.id)][0] == "Lembrar"
    after = pc.link.sync.collect()
    sync(other, pc)
    assert before < after == pc.link.sync.collect(), "nothing changed, so nothing is sent"

    service.remove_source(service.sources(copy.id)[0].id)
    sync(other, pc)
    assert pc.notebook_service.sources(book.id) == []
    pc.notebook_service.delete(book.id)
    sync(pc, other)
    assert [item.name for item in service.list_notebooks()] == ["Só daqui"]
    for services in (pc, other):
        assert _query(services, "SELECT COUNT(*) FROM notebook_passages") == [(1,)]


def test_the_schedule_travels_and_makes_each_task_only_once(group):
    pc, other = group("pc"), group("outro")
    add_task(other, "Só para os números das linhas serem outros")
    mine, theirs = pc.schedule_service, other.schedule_service
    mine.save_items([{"kind": "sleep"}, {"kind": "work", "spare": 30}, {"kind": "lunch", "loose": 1}])
    mine.save_subjects([{"name": "História", "focus": 4}, {"name": "Física"}])
    pair(other, pc)
    sync(other, pc)
    theirs.refresh()
    mine.refresh()
    sync(other, pc)
    sync(pc, other)

    def seen(schedule):
        names = {item.id: item.name for item in schedule.subjects()}
        return [(block.weekday, block.start, block.minutes, names.get(block.subject_id)) for block in schedule.blocks()]

    assert seen(mine) == seen(theirs) != []
    assert {(item.kind, item.spare, item.loose) for item in theirs.items()} == {("sleep", 0, 0), ("work", 30, 0), ("lunch", 0, 1)}
    assert titles(pc) == titles(other)
    today = datetime.now().astimezone().date()
    for days in range(7):
        study = next((item for item in theirs.agenda(today + timedelta(days=days)) if item.kind == "study"), None)
        if study:
            break
    theirs.finish(study.mark)
    sync(other, pc)
    mine.refresh()
    assert mine.find(study.mark).done_at
    assert [item.count for item in mine.streaks()] == [item.count for item in theirs.streaks()]
    sent = pc.link.sync.collect()
    mine.refresh()
    assert sent == pc.link.sync.collect(), "nothing changed, so nothing is sent"


def test_long_sources_go_in_more_than_one_batch(group, monkeypatch):
    monkeypatch.setattr("taskfy.link.sync.BATCH_SIZE", 3000)
    pc, other = group("pc"), group("outro")
    book = pc.notebook_service.create("Leituras")
    for number in range(4):
        pc.notebook_service.add_text(book.id, f"Texto {number}", f"Frase número {number}. " * 100)
    records, position, more = pc.link.sync.changes_since(pc.link.sync.collect() - 2)
    assert len(records) == 1 and more
    pair(other, pc)
    sync(other, pc)
    copy = other.notebook_service.list_notebooks()[0]
    assert len(other.notebook_service.sources(copy.id)) == 4


def _delete(services, table, row_id):
    from taskfy.core.database.connection import connection_scope

    with connection_scope(services.config.db_path) as db:
        db.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))


def _query(services, sql, *values):
    from taskfy.core.database.connection import connection_scope

    with connection_scope(services.config.db_path) as db:
        return [tuple(row) for row in db.execute(sql, values)]


def test_customized_category_is_not_undone_by_a_new_device(group):
    pc = group("pc")
    house = next(c for c in pc.category_service.list_categories() if c.name == "Casa")
    time.sleep(1.1)
    _query(
        pc,
        "UPDATE categories SET color = '#123456', updated_at = ? WHERE id = ?",
        _later(),
        house.id,
    )
    notebook = group("notebook")
    pair(notebook, pc)
    sync(notebook, pc)
    for services in (pc, notebook):
        assert _query(services, "SELECT color FROM categories WHERE name = 'Casa'") == [
            ("#123456",)
        ]


def _later():
    from taskfy.core.time_utils import utc_now_iso

    return utc_now_iso()


def test_deleted_category_can_be_created_again(group):
    pc, notebook = group("pc"), group("notebook")
    house = next(c for c in pc.category_service.list_categories() if c.name == "Casa")
    task = add_task(pc, "Varrer", category_id=house.id)
    pair(notebook, pc)
    sync(notebook, pc)
    _delete(pc, "categories", house.id)
    sync(notebook, pc)
    count = "SELECT COUNT(*) FROM categories WHERE name = 'Casa'"
    assert _query(notebook, count) == [(0,)]
    assert _query(notebook, "SELECT title, category_id FROM tasks") == [("Varrer", None)]
    again = pc.category_service.create_category("Casa", "#111111")
    pc.task_service.update_task(task.id, {"category_id": again.id})
    sync(notebook, pc)
    assert _query(notebook, count) == [(1,)]
    joined = "SELECT c.color FROM tasks t JOIN categories c ON c.id = t.category_id"
    assert _query(notebook, joined) == [("#111111",)]


def test_study_cards_travel_with_their_deck(group):
    pc, notebook = group("pc"), group("notebook")
    deck = pc.flashcard_service.create_deck("Inglês")
    pc.flashcard_service.create_card(deck.id, "dog", "cachorro")
    pair(notebook, pc)
    sync(notebook, pc)
    rows = _query(
        notebook,
        "SELECT d.name, f.front, f.back FROM flashcards f JOIN flashcard_decks d ON d.id = f.deck_id",
    )
    assert rows == [("Inglês", "dog", "cachorro")]


def test_watched_episodes_travel_but_folders_stay(group):
    pc, notebook = group("pc"), group("notebook")
    episodes = [(1, "Um", "a"), (2, "Dois", "b")]
    for services in (pc, notebook):
        anime = services.anime_service.anime
        series = anime.create("Série", "youtube", "youtube:playlist:X", "")
        anime.save_episodes(series.id, episodes, remove_missing=True)
        local = anime.create("Pasta", "folder", f"C:/{services.link.name}", "")
        anime.save_episodes(local.id, [(1, "x", "x.mkv")], remove_missing=True)
    pc.anime_service.anime.set_watched(1, True)
    notebook.anime_service.anime.set_position(2, 5000)
    pair(notebook, pc)
    sync(notebook, pc)
    for services in (pc, notebook):
        anime = services.anime_service.anime
        assert sorted(item.title for item in anime.list_all()) == ["Pasta", "Série"]
        first, second = anime.episodes(anime.by_url("youtube:playlist:X").id)
        assert first.watched_at and second.position_ms == 5000


def test_gym_travels_and_joins_by_name(group):
    pc, phone = group("PC"), group("Celular")
    ids = [services.gym_service.save_exercise("Supino reto", "Peito") for services in (pc, phone)]
    workout = pc.gym_service.save_workout("Treino A", [1, 4])
    pc.gym_service.add_item(workout, ids[0], 4, 8)
    pc.gym_service.log(ids[0], 10, 40, workout)
    phone.gym_service.log(ids[1], 8, 42.5)
    pair(phone, pc)
    sync(phone, pc, phone)
    for services in (pc, phone):
        gym = services.gym_service
        [exercise] = gym.exercises()
        assert sorted((item.reps, item.weight) for item in gym.today()[exercise.id]) == [(8, 42.5), (10, 40)]
        [found] = gym.workouts()
        assert found.days == [1, 4]
        assert [(item.sets, item.reps) for item, _exercise in gym.items(found.id)] == [(4, 8)]

    [there] = phone.gym_service.exercises()
    phone.gym_service.set_photo(there.id, b"\xff\xd8\xffphoto")
    for services, value in ((pc, 50), (phone, 55)):  # The same day on both: the newest stays.
        services.gym_service.set_load(services.gym_service.exercises()[0].id, value)
        services.body_service.save({"weight": value + 30})
    pc.achievement_service.create("gym", "Meta", measure="gym.load", target=100, subject="Supino reto")
    sync(phone, pc, phone)
    for services in (pc, phone):
        [exercise] = services.gym_service.exercises()
        assert services.gym_service.photos() == {exercise.id: b"\xff\xd8\xffphoto"}
        assert len(services.gym_service.gym.loads()) == 1
        assert len(services.body_service.history()["weight"]) == 1
        assert [item.title for item in services.achievement_service.waiting()] == ["Meta"]
    phone.gym_service.set_photo(there.id, None)
    phone.gym_service.remove_workout(phone.gym_service.workouts()[0].id)
    sync(phone, pc, phone)
    assert pc.gym_service.photos() == {}
    assert pc.gym_service.workouts() == []
    assert len(pc.gym_service.today()[ids[0]]) == 2


def test_a_workout_on_another_date_travels(group):
    pc, phone = group("PC"), group("Celular")
    today = datetime.now().astimezone().date()
    lost = today - timedelta(days=2)
    strength = pc.gym_service.save_workout("Força", [lost.weekday()])
    pc.gym_service.save_workout("Mobilidade", [today.weekday()])
    with pc.gym_service.gym.scope() as connection:
        connection.execute("UPDATE gym_workouts SET created_at = '2026-01-01T12:00:00+00:00'")
    pc.schedule_service.sync_rules(lost)
    pair(phone, pc)
    sync(phone, pc, phone)
    pc.workout_days.make_up(strength, lost, today)
    sync(phone, pc, phone)
    assert phone.gym_service.workout_for(today).name == "Força"
    assert phone.workout_days.mark().startswith("Reposição do Treino Força")
    phone.workout_days.undo(today)
    phone.workout_days.dismiss(lost)
    sync(phone, pc, phone)
    assert pc.gym_service.workout_for(today).name == "Mobilidade"
    assert (pc.workout_days.mark(), pc.workout_days.missing()) == ("", [])


def test_her_voice_is_the_same_on_every_device(group):
    pc, phone = group("PC"), group("Celular")
    phone.voice_service.set_tone(Tone(120, 30, 90))  # Before they met.
    pair(phone, pc)
    sync(pc, phone)
    assert pc.voice_service.tone() == Tone(120, 30, 90)
    pc.voice_service.set_tone(Tone(80, 60, 40))
    sync(pc, phone)
    assert phone.voice_service.tone() == pc.voice_service.tone() == Tone(80, 60, 40)


def test_gym_logged_before_the_update_appears_after_it(group, monkeypatch):
    """2.21 knew nothing about the gym. It kept what came from the phone, and the next version shows it."""
    pc, phone = group("PC"), group("Celular")
    exercise = phone.gym_service.save_exercise("Supino reto", "Peito")
    phone.gym_service.log(exercise, 8, 42.5)
    phone.link.sync.collect()
    records, _position, _more = phone.link.sync.changes_since(0)
    with monkeypatch.context() as before:
        before.setattr(sync_module, "KINDS", tuple(kind for kind in sync_module.KINDS if not kind.name.startswith("gym")))
        pc.link.sync.apply(records)
        assert pc.gym_service.exercises() == []

    pc.link.sync.collect()
    [found] = pc.gym_service.exercises()
    assert [(item.reps, item.weight) for item in pc.gym_service.today()[found.id]] == [(8, 42.5)]


def test_nothing_moves_when_nothing_changed(group):
    pc, notebook = group("pc"), group("notebook")
    add_task(pc, "Uma", subtasks=["a"])
    pair(notebook, pc)
    sync(notebook, pc)

    def positions():
        found = []
        for services in (pc, notebook):
            with services.link.store.scope() as db:
                found.append(get_meta(db, "seq"))
        return found

    before = positions()
    sync(notebook, pc)
    sync(pc, notebook)
    assert positions() == before


def test_a_device_passes_on_what_it_got(group):
    pc, phone, office = group("pc"), group("celular"), group("trabalho")
    pair(phone, pc)
    pair(office, phone)
    add_task(pc, "Do PC")
    pc.link.stop()
    pc.link.start()
    phone.link.store.save_peer(pc.link.device_id, port=pc.link.port)
    phone.link.sync_all()
    pc.link.stop()
    office.link.sync_all()
    assert titles(office) == ["Do PC"]


def test_an_empty_database_does_not_erase_the_others(group, tmp_path):
    pc, notebook = group("pc"), group("notebook")
    add_task(pc, "Importante")
    pair(notebook, pc)
    sync(notebook, pc)
    notebook.link.stop()
    close_connections(notebook.config.db_path)
    for path in notebook.config.data_dir.glob("taskfy.sqlite3*"):
        path.unlink()
    notebook = group("notebook")
    sync(notebook, pc)
    pc_after, notebook_after = titles(pc), titles(notebook)
    assert pc_after == notebook_after == ["Importante"]


def test_restoring_a_backup_wins_over_newer_data(group):
    pc, notebook = group("pc"), group("notebook")
    task = add_task(pc, "Antes")
    pair(notebook, pc)
    sync(notebook, pc)
    backup = pc.backup_service.create_local_backup()
    time.sleep(1.1)
    pc.task_service.update_task(task.id, {"title": "Depois"})
    sync(notebook, pc)
    assert titles(notebook) == ["Depois"]
    pc.backup_service.restore_backup(backup)
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) == ["Antes"]


def test_two_computers_from_the_same_backup_do_not_duplicate(group):
    pc = group("pc")
    add_task(pc, "Uma", subtasks=["a"])
    backup = pc.backup_service.create_local_backup()
    notebook = group("notebook")
    notebook.backup_service.restore_backup(backup)
    assert notebook.link.device_id != pc.link.device_id
    pair(notebook, pc)
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) == ["Uma"]


def test_more_records_than_one_batch(group, monkeypatch):
    monkeypatch.setattr("taskfy.link.sync.BATCH", 7)
    pc, notebook = group("pc"), group("notebook")
    for number in range(20):
        add_task(pc, f"PC {number:02}")
        add_task(notebook, f"NB {number:02}")
    pair(notebook, pc)
    sync(notebook, pc)
    assert titles(pc) == titles(notebook) and len(titles(pc)) == 40


# Files


def write_pdf(path: Path, text: bytes = b"conteudo") -> Path:
    path.write_bytes(b"%PDF-1.4\n" + text)
    return path


def test_library_shows_where_each_file_is_and_downloads(group, tmp_path):
    pc, notebook = group("pc"), group("notebook")
    shared = tmp_path / "Meus arquivos"
    (shared / "dentro").mkdir(parents=True)
    song = shared / "dentro" / "música.mp3"
    song.write_bytes(bytes(range(256)) * 4000)
    (shared / "baixando.part").write_bytes(b"x")
    pc.link.share_folder(shared)
    pair(notebook, pc)
    pc.link.scan_library()
    sync(notebook, pc)

    (item,) = notebook.link.library.items(kind="music")
    assert item.title == "música" and item.copy_on(pc.link.device_id)
    assert not item.copy_on(notebook.link.device_id)
    assert all(copy.path == "" for copy in item.copies)

    steps = []
    path = notebook.link.download(item.sha256, lambda done, size: steps.append((done, size)))
    assert path.read_bytes() == song.read_bytes() and steps[-1] == (item.size, item.size)
    notebook.link.scan_library()
    sync(pc, notebook)
    (item,) = pc.link.library.items(search="MÚSICA")
    assert {copy.device_id for copy in item.copies} == {pc.link.device_id, notebook.link.device_id}

    pc.link.unshare_folder(shared.resolve())
    file_id = item.copy_on(pc.link.device_id).file_id
    with pytest.raises(LinkError) as error:
        notebook.link.ask(pc.link.device_id, "GET", f"/files/{file_id}")
    assert error.value.status == 404


def test_interrupted_download_continues_and_bad_content_is_refused(group, tmp_path):
    pc, notebook = group("pc"), group("notebook")
    shared = tmp_path / "arquivos"
    shared.mkdir()
    source = shared / "video.mkv"
    source.write_bytes(b"abcdefghij" * 1000)
    pc.link.share_folder(shared)
    pc.link.scan_library()
    pair(notebook, pc)
    sync(notebook, pc)
    (item,) = notebook.link.library.items()
    partial = notebook.link.downloads_dir / f"{item.sha256}.part"
    partial.parent.mkdir(exist_ok=True)
    partial.write_bytes(source.read_bytes()[:4321])
    first = []
    path = notebook.link.download(item.sha256, lambda done, _size: first.append(done))
    assert first[0] > 4321 and path.read_bytes() == source.read_bytes()
    path.unlink()

    source.write_bytes(b"0123456789" * 1000)
    with pytest.raises(LinkError, match="mudou"):
        notebook.link.download(item.sha256)
    assert list(notebook.link.downloads_dir.iterdir()) == []


def test_a_device_sends_a_file_in_pieces(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    data = b"foto" * 500
    sha256 = hashlib.sha256(data).hexdigest()

    def send(position: int, body: bytes, sha256: str = sha256, size: int = len(data)) -> int:
        path = f"/files/{sha256}?position={position}&size={size}&name=..%2FF%C3%A9rias.jpg"
        (peer,) = notebook.link.devices()
        reply = notebook.link._try_tokens(peer, "127.0.0.1", peer.port, "POST", path, body, {}, 10)
        with reply:
            return json.loads(reply.read())["position"]

    assert send(0, b"") == 0
    assert send(0, data[:900]) == 900
    assert send(0, data[:900]) == 900 and send(0, b"") == 900
    with pytest.raises(LinkError, match="inválido"):
        send(900, data)
    assert send(900, data[900:]) == len(data)
    pc.link.scan_library()
    (item,) = pc.link.library.items()
    copy = Path(item.copy_on(pc.link.device_id).path)
    assert copy.parent == pc.link.downloads_dir and copy.read_bytes() == data
    assert item.title == "_Férias" and item.kind == "image"
    assert send(0, b"") == len(data)

    with pytest.raises(LinkError, match="diferente"):
        send(0, data, "0" * 64)
    with pytest.raises(LinkError, match="inválido"):
        send(0, b"x", "..")
    assert list(pc.link.downloads_dir.iterdir()) == [copy]


def test_using_a_file_from_the_other_device(group, tmp_path):
    pc, notebook = group("pc"), group("notebook")
    shared = tmp_path / "arquivos"
    shared.mkdir()
    (shared / "aula 1.mp3").write_bytes(b"0123456789")
    (shared / "pagina.html").write_bytes(b"<script>1</script>")
    pc.link.share_folder(shared)
    pc.link.scan_library()
    pair(notebook, pc)
    sync(notebook, pc)
    found = {item.title: item for item in notebook.link.library.items()}
    url = notebook.link.stream_url(found["aula 1"].sha256)
    assert url.startswith("http://127.0.0.1:")
    with urlopen(UrlRequest(url, headers={"Range": "bytes=2-4"}), timeout=5) as reply:
        assert reply.status == 206 and reply.read() == b"234"
        assert reply.headers["Content-Range"] == "bytes 2-4/10"
    with urlopen(notebook.link.stream_url(found["pagina"].sha256), timeout=5) as reply:
        assert reply.headers["Content-Type"].startswith("text/plain")
    secret = url.split("/")[3]
    with pytest.raises(HTTPError) as error:
        urlopen(url.replace(secret, "x" * len(secret)), timeout=5)
    assert error.value.code == 404


def test_reading_progress_follows_the_book(group, tmp_path):
    pc, notebook = group("pc"), group("notebook")
    source = write_pdf(tmp_path / "Livro.pdf")
    book = pc.book_service.import_book(source)
    pc.book_service.update_progress(book.id, 40)
    pc.link.scan_library()
    pair(notebook, pc)
    sync(notebook, pc)
    assert notebook.book_service.list_books() == []

    # The progress was waiting for the file to arrive.
    copy = notebook.book_service.import_book(source)
    notebook.link.scan_library()
    sync(notebook, pc)
    assert notebook.book_service.get(copy.id).progress_percent == 40
    time.sleep(1.1)
    notebook.book_service.update_progress(copy.id, 75)
    sync(notebook, pc)
    assert pc.book_service.get(book.id).progress_percent == 75


def test_titles_read_online_follow_with_the_page(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    repository = pc.reading_service.store.create("Gibis", "https://gibis.example/opds", "")
    entry = Entry("ep-1", "Episódio 1", author="Autora", pages_url="https://gibis.example/{pageNumber}.jpg", page_count=10)
    book = pc.reading_service.read_online(repository.id, entry)
    pc.reading_service.save_page(book, 3, 10)
    sync(notebook, pc)
    [copy] = notebook.book_service.list_books()
    assert (copy.kind, copy.title, copy.progress_percent) == ("online", "Episódio 1", 40)
    assert notebook.reading_service.pages(copy).page_index == 3

    # The same title opened there is the same title, and the last page read wins.
    there = next(item for item in notebook.reading_service.list_repositories() if item.url == repository.url)
    assert notebook.reading_service.read_online(there.id, entry).id == copy.id
    time.sleep(1.1)
    notebook.reading_service.save_page(copy, 6, 10)
    sync(notebook, pc)
    assert pc.reading_service.pages(pc.book_service.get(book.id)).page_index == 6

    # Without the repository the title stays, and taking it off the shelf takes it off all of them.
    pc.reading_service.remove_repository(repository.id)
    sync(notebook, pc)
    assert len(pc.book_service.list_books()) == len(notebook.book_service.list_books()) == 1
    _delete(notebook, "books", copy.id)
    sync(notebook, pc)
    assert pc.book_service.list_books() == []


def test_the_study_path_is_the_same_everywhere(group):
    pc, notebook = group("pc"), group("notebook")
    # As versions until 2.19.0 kept it.
    pc.settings_service.set("security.lessons", '["web", "scan"]')
    pc.link.stop()
    pc = group("pc", pc.config)
    notebook.security_service.set_learned("network", True)
    notebook.security_service.practice.solved.add("xss")
    assert notebook.security_service.solved() == {"xss"}
    pair(notebook, pc)
    sync(notebook, pc)
    assert pc.security_service.learned() == notebook.security_service.learned() == {"network", "web", "scan"}
    assert pc.security_service.solved() == {"xss"}
    time.sleep(1.1)
    notebook.security_service.set_learned("web", False)
    sync(notebook, pc)
    assert pc.security_service.learned() == {"network", "scan"}


def test_the_taskfy_folder_cannot_be_shared(group):
    pc = group("pc")
    for folder in (pc.config.data_dir, pc.config.data_dir.parent, pc.config.secrets_dir):
        with pytest.raises(ValidationError):
            pc.link.share_folder(folder)
    names = {file["name"] for file in pc.link.library.own_list()}
    assert not any(name.endswith((".key", ".pem", ".secret")) for name in names)


@pytest.mark.parametrize(
    ("given", "expected"),
    [("../../x.exe", "_.._x.exe"), ("C:\\a", "C__a"), ("CON.txt", "_CON.txt"), ("  ", "arquivo")],
)
def test_names_from_other_devices_stay_in_the_folder(given, expected):
    assert safe_name(given) == expected


def test_ranges():
    assert parse_range("bytes=0-", 10) == (0, 10)
    assert parse_range("bytes=2-4", 10) == (2, 5)
    assert parse_range("bytes=-3", 10) == (7, 10)
    assert parse_range("bytes=10-", 10) is None
    assert parse_range("bytes=1-2,4-5", 10) is None


def test_the_tailscale_address_is_among_the_first(monkeypatch):
    many = [f"172.{number}.0.1" for number in range(16, 27)]
    found = [(None, None, None, "", (item, 0)) for item in ["192.168.0.5", *many, "100.101.2.3"]]
    monkeypatch.setattr(discovery.socket, "getaddrinfo", lambda *_args: found)
    assert discovery.own_addresses()[:2] == ["192.168.0.5", "100.101.2.3"]
    assert discovery.tailscale_address(["192.168.0.5", "100.128.0.1", "100.63.0.1"]) == ""


def test_devices_find_each_other():
    beacon = discovery.Beacon(lambda: {"id": "a" * 32, "name": "PC", "port": 47810}, 0)
    try:
        found = discovery.find_devices(0.3, beacon.port, ["127.0.0.1"])
    finally:
        beacon.stop()
    assert found == [{"id": "a" * 32, "name": "PC", "address": "127.0.0.1", "port": 47810}]


def test_background_round_runs_and_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    services = build_services(AppConfig.for_testing(tmp_path))
    link = services.link
    link._preferred_port, link._host, link._discovery_port = 0, "127.0.0.1", 0
    link._library_folders = lambda: [SharedFolder(services.config.music_dir, "Músicas")]
    (services.config.music_dir / "a.mp3").write_bytes(b"1")
    told = []
    link.listen(told.append)
    assert not link.enabled() and not link.running()
    link.set_enabled(True)
    limit = time.monotonic() + 5
    while "library" not in told and time.monotonic() < limit:
        time.sleep(0.01)
    link.set_enabled(False)
    assert "library" in told and not link.running()


def test_money_travels_and_the_same_statement_is_imported_once(group):
    from taskfy.core.statement import read_statement

    pc, phone = group("PC"), group("Celular")
    lines = read_statement(b"Data,Valor,Descricao\n03/12/2026,-90.00,Mercado Bom\n").lines
    due = pc.money_service.save_bill("Luz", 5000, "2026-12-10", "month")
    goal = pc.money_service.save_goal("save", 1000, "Viagem")
    pc.money_service.put_in_goal(goal, 100)
    for services in (pc, phone):
        services.money_service.import_lines(lines)
    pair(phone, pc)
    sync(phone, pc, phone)
    [there] = phone.money_service.bills()
    # Both pay before talking: it is one payment, and one month ahead.
    pc.money_service.pay_bill(due, day="2026-12-10")
    phone.money_service.pay_bill(there.id, day="2026-12-10")
    phone.money_service.put_in_goal(phone.money_service.goals()[0].goal.id, 50)
    sync(phone, pc, phone)
    for services in (pc, phone):
        money = services.money_service
        assert sorted(item.cents for item in money.entries()) == [-9000, -5000]
        assert [bill.due for bill in money.bills()] == ["2027-01-10"]
        assert [item.cents for item in money.goals()] == [150]


# What a device of the network, or one of the group that was taken over, could try


def _connect(pc) -> ssl.SSLSocket:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    return context.wrap_socket(socket.create_connection(("127.0.0.1", pc.link.port), timeout=10))


def test_a_stranger_cannot_hold_every_place(group, monkeypatch):
    monkeypatch.setattr(http_module, "STRANGER_SECONDS", 2)
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    held = []
    for _number in range(60):
        with suppress(OSError):
            connection = _connect(pc)
            connection.sendall(b"GET /library HTTP/1.1\r\nX-Lento: ")
            held.append(connection)
    # The device of the group, at the same address, still gets in.
    assert notebook.link.ask(pc.link.device_id, "GET", "/library")["files"] == []
    ended = time.monotonic() + 8
    waiting = list(held)
    while waiting and time.monotonic() < ended:
        for connection in list(waiting):
            try:
                connection.sendall(b"a")  # One letter at a time never ends the wait for the whole request.
                connection.settimeout(0.01)
                if not connection.recv(1):
                    waiting.remove(connection)
            except TimeoutError:
                pass
            except OSError:
                waiting.remove(connection)
        time.sleep(0.2)
    for connection in held:
        connection.close()
    assert not waiting


def test_strangers_leave_room_for_the_group():
    guests = http_module._Guests()
    guests.trust(("192.168.0.4", 1))
    assert [guests.enter(("192.168.0.9", port)) for port in range(20)].count(True) == http_module.MOST_STRANGERS_EACH
    for other in range(10, 20):
        for port in range(20):
            guests.enter((f"192.168.0.{other}", port))
    assert len(guests._open) == http_module.MOST_STRANGERS
    assert all(guests.enter(("192.168.0.4", port)) for port in range(20))


def test_a_moment_that_has_not_come_does_not_rule_the_group(group):
    pc, notebook, tablet = group("pc"), group("notebook"), group("tablet")
    pair(notebook, pc)
    pair(tablet, pc)
    planted = {
        "id": "e" * 32,
        "fingerprint": "f" * 64,
        "token": "t" * 43,
        "paired_at": "9999-01-01T00:00:00+00:00",
        "me": {"name": "intruso", "kind": "computer", "port": 4000, "addresses": ["10.0.0.9"]},
    }
    for moment in ("9999-01-01T00:00:00+00:00", "z", None, 5):
        pc.link._meet([planted | {"paired_at": moment}], notebook.link.device_id)
        pc.link._learn_removed({tablet.link.device_id: moment}, notebook.link.device_id)
    assert {peer.name for peer in pc.link.devices()} == {"notebook", "tablet"}
    # The phone writes the moment in another form.
    now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    pc.link._meet([planted | {"paired_at": now}], notebook.link.device_id)
    assert "intruso" in {peer.name for peer in pc.link.devices()}
    pc.link.remove_device("e" * 32)
    pc.link._meet([planted | {"paired_at": now}], notebook.link.device_id)
    assert "intruso" not in {peer.name for peer in pc.link.devices()}


def test_only_near_addresses_find_this_computer():
    class Socket:
        def __init__(self, *_args):
            self.sent = []
            self.asked = iter([("8.8.8.8", 5), ("192.168.0.4", 5)])

        def recvfrom(self, _size):
            if (sender := next(self.asked, None)) is None:
                beacon.stop()
                raise OSError
            return discovery.QUESTION, sender

        def sendto(self, _data, sender):
            self.sent.append(sender[0])

        def __getattr__(self, _name):
            return lambda *_args: None

    fake = Socket()
    beacon = discovery.Beacon.__new__(discovery.Beacon)
    beacon._socket, beacon._describe, beacon._closed = fake, dict, False
    fake.close = lambda: None
    beacon._listen()
    assert fake.sent == ["192.168.0.4"]


def test_a_synced_title_never_opens_something_of_this_computer(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    for address in (r"\\servidor\pasta\x.exe", "file:///C:/Windows/notepad.exe", "ms-settings:"):
        _query(
            notebook,
            "INSERT INTO anime_series (title, kind, url, created_at) VALUES (?, 'service', ?, ?)",
            address,
            address,
            "2026-02-01T00:00:00+00:00",
        )
    _query(
        notebook,
        "INSERT INTO anime_series (title, kind, url, created_at) VALUES "
        "('Boa', 'service', 'https://exemplo.test/a', '2026-02-01T00:00:00+00:00')",
    )
    sync(pc, notebook)
    assert [series.title for series in pc.anime_service.list_series()] == ["Boa"]


@pytest.mark.skipif(sys.platform != "win32", reason="A marca é do Windows.")
def test_a_program_from_another_device_carries_the_mark_of_windows(group, tmp_path):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    folder = tmp_path / "pasta"
    folder.mkdir()
    (folder / "programa.exe").write_bytes(b"MZ")
    (folder / "texto.txt").write_text("oi")
    pc.link.library.folders = lambda: [SharedFolder(folder, "Pasta")]
    pc.link.library.scan()
    sync(notebook, pc)
    items = {item.name: item for item in notebook.link.library.items()}
    program = notebook.link.download(items["programa.exe"].sha256)
    text = notebook.link.download(items["texto.txt"].sha256)
    assert "ZoneId=3" in Path(f"{program}:Zone.Identifier").read_text()
    assert not Path(f"{text}:Zone.Identifier").exists()


# Who is in, and until when


def record(**changes) -> dict:
    now = f"{int(time.time() * 1000):013d}-0000-{'b' * 32}"
    data = {"name": "Nova", "color": "#112233", "position": 1, "created_at": "2026-01-01T00:00:00+00:00"}
    data["updated_at"] = data["created_at"]
    return {"uid": "c" * 32, "kind": "category", "version": now, "data": data, "deleted": False} | changes


def introduce(device_id="e" * 32, **changes) -> dict:
    about = {"name": "novo", "kind": "computer", "port": 4000, "addresses": ["10.0.0.9"]}
    moment = datetime.now(UTC).isoformat(timespec="microseconds")
    return {"id": device_id, "fingerprint": "f" * 64, "token": "t" * 43, "paired_at": moment, "me": about} | changes


def test_a_computer_that_allows_itself_does_not_enter_before_the_person_agrees(group):
    pc, notebook = group("pc"), group("notebook")
    pc.link.listen(lambda what: what == "knock" and pc.link.answer_knock(pc.link.door.waiting().ticket, True))
    given_up, agreed, result = threading.Event(), threading.Event(), []

    def ask():
        result.append(notebook.link.ask_to_join("127.0.0.1", pc.link.port, lambda _n: None, given_up, agreed))

    asking = threading.Thread(target=ask)
    asking.start()
    limit = time.monotonic() + 10
    while not pc.link.devices() and time.monotonic() < limit:
        time.sleep(0.05)
    time.sleep(0.5)
    assert pc.link.devices() and notebook.link.devices() == [] and not result
    given_up.set()
    asking.join(10)
    assert result == [None] and notebook.link.devices() == []


def test_whoever_introduced_two_devices_does_not_keep_their_password(group):
    pc, notebook, tablet = group("pc"), group("notebook"), group("tablet")
    pair(notebook, pc)
    pair(tablet, pc)
    sync(pc, notebook, tablet)
    given = next(iter(pc.link._secret("link.introductions").values()))
    notebook_id, tablet_id = notebook.link.device_id, tablet.link.device_id
    assert notebook.link._tokens(tablet_id) == tablet.link._tokens(notebook_id) != []
    assert given not in notebook.link._tokens(tablet_id)
    sync(pc, notebook, tablet)  # The same introduction comes again.
    assert not tablet.link._authorize(notebook_id, given)
    notebook.link.remove_device(pc.link.device_id)
    sync(notebook, tablet)
    assert [peer.name for peer in tablet.link.devices()] == ["notebook"]
    assert notebook.link.ask(tablet_id, "GET", "/library") == {"files": []}


def test_what_a_removed_device_supplied_stops_working(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    pc.link._meet([introduce()], notebook.link.device_id)
    assert pc.link._authorize("e" * 32, "t" * 43)
    pc.link.remove_device(notebook.link.device_id)
    assert not pc.link._authorize("e" * 32, "t" * 43)
    pc.link._meet([introduce("d" * 32)], notebook.link.device_id)
    assert not pc.link.store.peer("d" * 32)


def test_an_introduction_does_not_push_out_a_password(group):
    pc, notebook, tablet = group("pc"), group("notebook"), group("tablet")
    pair(notebook, pc)
    pair(tablet, pc)
    peer = pc.link.store.peer(tablet.link.device_id)
    for number in range(12):
        planted = introduce(peer.device_id, fingerprint=peer.fingerprint, token=f"{number:043}")
        pc.link._meet([planted], notebook.link.device_id)
        assert not pc.link._authorize(peer.device_id, planted["token"])
    assert tablet.link.ask(pc.link.device_id, "GET", "/library")


def test_a_removal_wins_over_a_clock_that_is_ahead(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    ahead = datetime.fromtimestamp(time.time() + 20 * 3600, UTC).isoformat(timespec="microseconds")
    pc.link._meet([introduce(paired_at=ahead)], notebook.link.device_id)
    assert pc.link.store.peer("e" * 32).paired_at < ahead
    pc.link.store.save_peer("e" * 32, paired_at=ahead)  # As an older version kept it.
    pc.link.remove_device("e" * 32)
    assert pc.link.store.removed()["e" * 32] >= ahead
    pc.link._meet([introduce(paired_at=ahead)], notebook.link.device_id)
    assert not pc.link.store.peer("e" * 32)


def test_another_certificate_cannot_take_the_place_of_a_device(group):
    pc, notebook, other = group("pc"), group("notebook"), group("outro")
    pair(notebook, pc)
    told = []
    pc.link.listen(told.append)
    with pytest.raises(LinkError, match="outra identidade"):
        pc.link._admit(notebook.link.device_id, "a" * 64, {"name": "x", "kind": "phone"}, "p1.x", "127.0.0.1")
    assert not any(what.startswith("again:") for what in told)
    pair(notebook, pc)
    assert f"again:{notebook.link.device_id}" in told and other


def test_a_computer_cannot_become_a_phone(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    notebook.link._about_me = lambda: {"name": "Novo nome", "kind": "phone", "port": 0, "addresses": []}
    notebook.link.sync_all()
    (peer,) = pc.link.devices()
    assert (peer.name, peer.kind) == ("Novo nome", "computer")


def test_open_connections_end_with_the_permission(group):
    from taskfy.link.line import Line

    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    line = Line(notebook.link, pc.link.device_id)
    assert line.ask("GET", "/library")
    assert len(pc.link._server._server.guests._sockets) == 1
    pc.link.remove_device(notebook.link.device_id)
    with pytest.raises(LinkError):
        line.ask("GET", "/library")

    pair(notebook, pc)
    line = Line(notebook.link, pc.link.device_id)
    assert line.ask("GET", "/library")
    pc.link.stop()
    with pytest.raises(LinkError):
        line.ask("GET", "/library")


def test_a_request_held_open_does_not_outlive_the_removal(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    ran = []
    pc.link.routes.add("POST", "/prova", lambda request: ran.append(1) or {})
    (token,) = notebook.link._tokens(pc.link.device_id)
    raw = socket.create_connection(("127.0.0.1", pc.link.port), 5)
    with ssl._create_unverified_context().wrap_socket(raw) as connection:
        head = f"POST /prova HTTP/1.1\r\nHost: x\r\nX-Taskfy-Device: {notebook.link.device_id}\r\n"
        connection.sendall(f"{head}Authorization: Bearer {token}\r\nContent-Length: 2\r\n\r\n{{".encode())
        time.sleep(0.5)
        pc.link._drop_tokens(notebook.link.device_id)
        connection.sendall(b"}")
        assert b" 401 " in connection.recv(500)
    assert not ran


def test_a_reply_that_never_ends_is_dropped(group, monkeypatch):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    monkeypatch.setattr(http_module, "MAX_REPLY", 1000)
    pc.link.routes.add("GET", "/grande", lambda _request: {"x": "y" * 5000})
    with pytest.raises(LinkError, match="grande demais"):
        notebook.link.ask(pc.link.device_id, "GET", "/grande")


def test_asking_to_enter_has_a_limit():
    door = knock_module.Door()

    def begin(address, device="a" * 32):
        return door.begin(device, "f" * 64, {}, "0" * 64, address)

    for _time in range(knock_module.MOST_ASKS_EACH):
        begin("192.168.0.9")
    with pytest.raises(LinkError, match="demais"):
        begin("192.168.0.9")
    begin("192.168.0.10")
    with pytest.raises(LinkError, match="demais"):
        for number in range(knock_module.MOST_ASKS):
            begin(f"192.168.1.{number}")


# What a device may write here


def test_a_record_from_the_future_or_of_another_kind_is_refused(group):
    pc = group("pc")
    engine = pc.link.sync
    names = lambda: {item.name for item in pc.category_service.list_categories()}  # noqa: E731
    before = names()
    ahead = f"{int(time.time() * 1000) + 3 * 86_400_000:013d}-0000-{'b' * 32}"
    engine.apply([record(version=ahead)])
    assert names() == before
    with pytest.raises(LinkError):
        engine.apply([record(version="٩" * 13 + "-0000-" + "b" * 32)])
    engine.apply([record()])
    assert names() == before | {"Nova"}
    later = f"{int(time.time() * 1000) + 1000:013d}-0000-{'b' * 32}"
    engine.apply([record(version=later, kind="deck", data=record()["data"] | {"name": "Outra"})])
    assert names() == before | {"Nova"}
    with pc.link.store.scope() as db:
        db.execute("UPDATE records SET version = ? WHERE uid = ?", (ahead, "c" * 32))  # Left by an older version.
    engine.apply([record(version=later, data=record()["data"] | {"name": "Mudou"})])
    assert names() == before | {"Mudou"}


def test_values_that_would_break_the_pages_wait_outside(group):
    pc = group("pc")
    add_task(pc, "Modelo")
    data = next(iter(pc.link.sync.changes_since(0 * pc.link.sync.collect())[0]))
    records = {item["kind"]: item for item in pc.link.sync.changes_since(0)[0]}
    task = records["task"]["data"] | {"title": "Estragada"}
    bad = (
        {"due_datetime": "0001-01-01T00:00:00+00:00"},
        {"due_datetime": "ontem"},
        {"timer_enabled": "x"},
        {"actual_minutes": 2**70},
        {"title": ["a"]},
    )
    for number, change in enumerate(bad):
        pc.link.sync.apply([record(uid=f"{number:032x}", kind="task", data=task | change)])
    assert titles(pc) == ["Modelo"] and data
    pc.link.sync.apply([record(data=record()["data"] | {"color": "red;background:url(//x/y)"})])
    assert next(c for c in pc.category_service.list_categories() if c.name == "Nova").color == sync_module.PLAIN_COLOR


def test_what_was_deleted_for_good_leaves_no_copy(group):
    pc = group("pc")
    pc.link.sync.apply([record()])
    pc.link.sync.apply([record(version=record()["version"].replace("-0000-", "-0001-"), deleted=True)])
    kept = [item for item in pc.link.sync.changes_since(0)[0] if item["uid"] == "c" * 32]
    assert [(item["deleted"], item["data"]) for item in kept] == [(True, {})]


def test_a_removal_made_by_another_computer_can_be_undone_here(group):
    pc, notebook, tablet = group("pc"), group("notebook"), group("tablet")
    pair(notebook, pc)
    pair(tablet, pc)
    sync(pc, notebook, tablet)
    lost = tablet.link.device_id
    pc.link.remove_device(lost)
    assert pc.link.taken_out() == []  # The person did it here.
    sync(pc, notebook)
    assert [peer.name for peer in notebook.link.devices()] == ["pc"]
    assert [(item["name"], item["by"]) for item in notebook.link.taken_out()] == [("tablet", "pc")]
    with pytest.raises(LinkError):
        tablet.link.ask(notebook.link.device_id, "GET", "/library")

    notebook.link.bring_back(lost)
    assert tablet.link.ask(notebook.link.device_id, "GET", "/library") == {"files": []}
    # The computer that removed it still tells the old removal, and then learns that it is back.
    sync(notebook, pc)
    assert "tablet" in {peer.name for peer in notebook.link.devices()} and notebook.link.taken_out() == []
    assert "tablet" in {peer.name for peer in pc.link.devices()}

    pc.link.remove_device(lost)
    sync(pc, notebook)
    notebook.link.keep_out(lost)
    assert notebook.link.taken_out() == []
    with pytest.raises(LinkError):
        notebook.link.bring_back(lost)


def test_a_phone_does_not_remove_the_others(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    pc.link._meet([introduce()], notebook.link.device_id)
    pc.link.store.save_peer(notebook.link.device_id, kind="phone")
    pc.link._learn_removed({"e" * 32: datetime.now(UTC).isoformat()}, notebook.link.device_id)
    assert pc.link.store.peer("e" * 32)


def test_who_brought_each_device_is_known(group):
    pc, notebook = group("pc"), group("notebook")
    pair(notebook, pc)
    pc.link._meet([introduce()], notebook.link.device_id)
    assert [peer.device_id for peer in pc.link.brought_by(notebook.link.device_id)] == ["e" * 32]
    assert not pc.link.has_unknown_origin()
    pc.link.store.set_brought("e" * 32, None)  # As after an update.
    assert pc.link.has_unknown_origin() and len(pc.link.devices()) == 2


def test_two_people_in_the_same_computer_are_both_found():
    first = discovery.Beacon(lambda: {"id": "a" * 32, "name": "PC (Ana)", "port": 47810}, 0)
    second = discovery.Beacon(lambda: {"id": "b" * 32, "name": "PC (Bia)", "port": 47812}, first.port)
    try:
        with discovery.socket.socket(discovery.socket.AF_INET, discovery.socket.SOCK_DGRAM) as asking:
            asking.setsockopt(discovery.socket.SOL_SOCKET, discovery.socket.SO_BROADCAST, 1)
            asking.settimeout(3)
            asking.bind(("127.0.0.1", 0))
            asking.sendto(discovery.QUESTION, ("127.255.255.255", first.port))
            names = {json.loads(asking.recvfrom(2048)[0])["name"] for _ in range(2)}
    finally:
        first.stop()
        second.stop()
    assert names == {"PC (Ana)", "PC (Bia)"}


def test_each_person_keeps_a_port_of_their_own(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    monkeypatch.setattr(LinkService, "_work", lambda self: None)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        usual = free.getsockname()[1]
    links = []
    for name in ("ana", "bia"):
        link = build_services(AppConfig.for_testing(tmp_path / name)).link
        link._preferred_port, link._host, link._discovery_port = usual, "127.0.0.1", 0
        links.append(link)
    ana, bia = links
    try:
        ana.start()
        bia.start()
        taken = bia.port
        assert ana.port == usual != taken
        ana.stop()
        bia.stop()
        # Now the other one opens first, and nobody changes place.
        bia.start()
        ana.start()
        assert (ana.port, bia.port) == (usual, taken)
    finally:
        ana.stop()
        bia.stop()


def test_searches_are_answered_when_the_port_is_free_again(tmp_path, monkeypatch):
    monkeypatch.setattr(LinkService, "_work", lambda self: None)
    link = build_services(AppConfig.for_testing(tmp_path)).link
    link._preferred_port, link._host = 0, "127.0.0.1"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as old:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            old.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        old.bind(("", 0))
        link._discovery_port = old.getsockname()[1]
        link.start()
        assert link._beacon is None
    try:
        assert link._answer_searches() and link._beacon
    finally:
        link.stop()
    assert link._answer_searches() and link._beacon is None


def test_a_computer_without_a_name_says_whose_it_is(tmp_path, monkeypatch):
    services = build_services(AppConfig.for_testing(tmp_path))
    link = services.link
    monkeypatch.setattr("taskfy.link.identity.socket.gethostname", lambda: "SALA")
    monkeypatch.setattr("taskfy.core.services.profile_service.getpass.getuser", lambda: "bia")
    assert link.name == "SALA (bia)"
    services.profile_service.update_profile(name="Ana")
    assert link.name == "SALA (Ana)"
    services.profile_service.update_profile(name="A" * 80)
    assert len(link.name) <= 60 and link.name.endswith(")")
    link.rename("Quarto")
    assert link.name == "Quarto"
