from __future__ import annotations

import hashlib
import json
import re
import socket
import ssl
import threading
import time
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
from taskfy.link import discovery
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


def test_code_works_once_and_wrong_codes_run_out(group):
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
    for _attempt in range(5):
        with pytest.raises(LinkError, match="incorreto"):
            other.link.join("127.0.0.1", pc.link.port, wrong)
    with pytest.raises(LinkError, match="Não há um código aberto"):
        other.link.join("127.0.0.1", pc.link.port, code)
    with pytest.raises(ValidationError):
        other.link.join("127.0.0.1", pc.link.port, "curto")


def enter(new, member, *, allowed=True, seen=None):
    """Ask to enter and answer on the other side, as its owner would."""

    def answer(subject):
        if subject == "knock" and (knock := member.link.door.waiting()):
            numbers.append(knock.number)
            member.link.answer_knock(knock.ticket, allowed)

    numbers = seen if seen is not None else []
    member.link.listen(answer)
    return new.link.ask_to_join("127.0.0.1", member.link.port, numbers.append, threading.Event())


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
        notebook.link.ask_to_join("127.0.0.1", attacker.link.port, numbers.append, threading.Event())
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
    workout = pc.gym_service.save_workout("Treino A", [0, 3])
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
        assert found.days == [0, 3]
        assert [(item.sets, item.reps) for item, _exercise in gym.items(found.id)] == [(4, 8)]

    phone.gym_service.remove_workout(phone.gym_service.workouts()[0].id)
    sync(phone, pc, phone)
    assert pc.gym_service.workouts() == []
    assert len(pc.gym_service.today()[ids[0]]) == 2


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
        reply = notebook.link._try_tokens(peer, "127.0.0.1", "POST", path, body, {}, 10)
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
