"""Where the money is, the goods, what is written with each amount of a goal, and the rates of the Central Bank."""

from __future__ import annotations

import json
import os
import sqlite3
import zipfile
from contextlib import closing
from datetime import date, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from test_link import group, pair, sync  # noqa: F401
from test_money import money, page, services, submit  # noqa: F401

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import initialize_database
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.services.worth_service import LOOSE, NO_BANK, amounts
from taskfy.core.statement import typed_amount
from taskfy.core.time_utils import local_today
from taskfy.integrations.agents.tools_server import FREE, ToolBox
from taskfy.integrations.world import client
from taskfy.integrations.world.client import OfflineError
from taskfy.link import sync as sync_module
from taskfy.ui.components.form_dialog import FormDialog
from taskfy.ui.pages.worth_panel import ALREADY


def ago(days: int) -> str:
    return (local_today() - timedelta(days)).isoformat()


@pytest.fixture()
def worth(services):  # noqa: F811
    return services.worth_service


def test_what_was_put_and_what_it_is_worth(worth):
    cdb = worth.add("CDB", "cdb", "Nubank", "110% do CDI", 100000, ago(90), 104000)
    worth.add("Ação", "stock", "nubank", put=50000, day=ago(40), now=45000)
    worth.add("Conta", "account", now=20000)
    worth.add("Notebook", "computer", "não fica", put=450000, day=ago(400), now=300000)
    found = worth.worth()
    assert [(item.place.name, item.cents, item.put) for item in found.held] == [
        ("Notebook", 300000, 450000), ("CDB", 104000, 100000), ("Ação", 45000, 50000), ("Conta", 20000, None),
    ]  # fmt: skip
    assert found.held[0].place.bank == ""
    assert (found.kept, found.invested, found.goods, found.total) == (20000, 149000, 300000, 469000)
    assert found.banks == [("Nubank", 149000), (NO_BANK, 20000)]
    assert found.kinds == [("CDB ou RDB", 104000), ("Ações", 45000), ("Conta corrente", 20000)]
    assert len(found.history) == 12 and found.history[0][1] == 450000 and found.history[-1][1] == found.total
    assert found.change == found.history[-1][1] - found.history[-2][1]

    assert worth.save_move(cdb, "move", -4000, "Conserto") == 100000
    assert worth.save_move(cdb, "value", 101000) == 101000
    assert worth.save_move(cdb, "move", 500) == 101500  # In the same second, the order in which they were written holds.
    [first, *_rest] = worth.one(cdb).steps
    assert worth.save_move(cdb, "move", 90000, day=ago(90), move_id=first.move_id) == 101500
    assert worth.one(cdb).put == 86500


def test_what_is_refused(worth):
    place = worth.add("Conta", "account", put=1000)
    refused = [
        lambda: worth.add("conta", "cdb", put=1), lambda: worth.add("A", "x", put=1), lambda: worth.add("A", "cdb"),
        lambda: worth.add("", "cdb", put=1), lambda: worth.add("A" * 61, "cdb", put=1), lambda: worth.add("A", "cdb", "B" * 41, put=1),
        lambda: worth.add("A", "cdb", put=1, day=ago(-1)), lambda: worth.save_move(place, "move", -1001),
        lambda: worth.save_move(place, "move", 0), lambda: worth.save_move(place, "x", 1),
    ]  # fmt: skip
    for action in refused:
        with pytest.raises(ValidationError):
            action()
    with pytest.raises(NotFoundError):
        worth.save_move(99, "move", 1)
    assert len(worth.held()) == 1 and worth.save_move(place, "value", 0) == 0


def test_goals_say_where_the_money_came_from_and_why_it_left(money, worth):  # noqa: F811
    goal = money.save_goal("save", 6000000, "Apartamento")
    cdb = worth.add("CDB", "cdb", put=100000)
    good = worth.add("Celular", "phone", put=180000)
    assert money.put_in_goal(goal, 50000, "500 que sobrou da compra do mês") == 50000
    with pytest.raises(ValidationError, match="motivo"):
        money.put_in_goal(goal, -20000)
    money.put_in_goal(goal, -20000, "Reparo do banheiro")
    assert [(item.cents, item.note) for item in money.savings(goal)] == [
        (-20000, "Reparo do banheiro"), (50000, "500 que sobrou da compra do mês"),
    ]  # fmt: skip
    assert worth.worth().loose[0].cents == 30000 and worth.worth().total == 310000

    # It can be changed and erased, as long as the goal never goes below zero.
    out, into = money.savings(goal)
    assert money.put_in_goal(goal, 60000, "600 que sobrou", saving_id=into.id) == 40000
    with pytest.raises(ValidationError, match="Apague antes"):
        money.remove_saving(into.id)
    money.remove_saving(out.id)
    with pytest.raises(ValidationError):
        money.put_in_goal(goal, 1, place_id=good)

    money.place_goal(goal, cdb)
    assert worth.one(cdb).cents == 160000 and worth.worth().loose == []
    with pytest.raises(ValidationError, match="Há só"):
        worth.save_move(cdb, "move", -160001)
    # The plan ends, the money stays.
    money.remove_goal(goal)
    assert worth.one(cdb).cents == 160000 and worth.one(cdb).steps[-1].note == "600 que sobrou"


def test_money_already_counted_does_not_add_twice(money, worth):  # noqa: F811
    goal = money.save_goal("save", 6000000, "Apartamento")
    worth.add("Conta", "account", now=50000)
    money.put_in_goal(goal, 30000)
    assert worth.worth().total == 80000 and (LOOSE, 30000) in worth.worth().banks
    money.place_goal(goal, None)
    assert worth.worth().total == 50000 and money.goals()[0].cents == 30000


def test_removing_a_place_keeps_the_goal(money, worth):  # noqa: F811
    goal = money.save_goal("save", 1000, "Viagem")
    place = worth.add("Conta", "account", put=100)
    money.put_in_goal(goal, 500, place_id=place)
    worth.remove_place(place)
    assert money.goals()[0].cents == 500 and worth.worth().total == 500 and worth.worth().loose[0].cents == 500


OLD = """
CREATE TABLE antigo AS SELECT id, goal_id, cents, day, created_at, updated_at FROM money_savings;
DROP TABLE money_savings; DROP TABLE money_moves; DROP TABLE money_places;
CREATE TABLE money_savings (id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES money_goals(id) ON DELETE CASCADE,
    cents INTEGER NOT NULL, day TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
INSERT INTO money_savings SELECT * FROM antigo; DROP TABLE antigo;
"""


def make_old(backup, folder):
    """A backup as the version before this one wrote it: without the places, and without a description in the goals."""
    folder.mkdir()
    with zipfile.ZipFile(backup) as before:
        before.extractall(folder)
    [database] = folder.rglob("*.sqlite3")
    with closing(sqlite3.connect(database)) as connection:
        connection.executescript(OLD)
    old = folder.with_suffix(".zip")
    with zipfile.ZipFile(old, "w") as after:
        for item in folder.rglob("*"):
            if item.is_file():
                after.write(item, item.relative_to(folder).as_posix())
    return old


def test_an_old_backup_keeps_every_amount(tmp_path):
    first = build_services(AppConfig.for_testing(tmp_path / "a"))
    goal = first.money_service.save_goal("save", 6000000, "Apartamento")
    first.money_service.put_in_goal(goal, 50000)
    first.money_service.put_in_goal(goal, -10000, "x")
    first.money_service.save_entry("Padaria", -1250)
    old = make_old(first.backup_service.create_local_backup(tmp_path / "out"), tmp_path / "antigo")

    second = build_services(AppConfig.for_testing(tmp_path / "b"))
    second.worth_service.add("Conta", "account", put=1)
    second.backup_service.restore_backup(old)
    again = second.money_service
    assert [item.cents for item in again.goals()] == [40000] and again.entries()[0].title == "Padaria"
    assert sorted((item.cents, item.note, item.place_id, item.counted) for item in again.money.savings()) == [
        (-10000, "", None, 0), (50000, "", None, 0),
    ]  # fmt: skip
    assert second.worth_service.worth().total == 40000
    place = second.worth_service.add("CDB", "cdb", put=100)
    again.place_goal(again.goals()[0].goal.id, place)
    assert second.worth_service.worth().total == 40100


# Between devices


def test_places_and_notes_travel(group):  # noqa: F811
    pc, phone = group("PC"), group("Celular")
    cdb = pc.worth_service.add("CDB", "cdb", "Nubank", put=100000, now=104000)
    goal = pc.money_service.save_goal("save", 1000000, "Apartamento")
    pc.money_service.put_in_goal(goal, 5000, "Sobra", place_id=cdb)
    pair(phone, pc)
    sync(phone, pc, phone)
    there = phone.worth_service.held()[0]
    assert (there.place.name, there.cents, there.steps[-1].note) == ("CDB", 109000, "Sobra")
    phone.worth_service.save_move(there.place.id, "move", 1000)
    phone.money_service.remove_goal(phone.money_service.goals()[0].goal.id)
    sync(phone, pc, phone)
    for each in (pc, phone):
        assert each.worth_service.worth().total == 110000 and each.money_service.goals() == []


def test_the_update_of_one_device_loses_nothing_of_the_other(group, monkeypatch):  # noqa: F811
    """One still has the version without places. It keeps what came, and shows it after the update."""
    old, new = group("Antigo"), group("Novo")
    goal = new.money_service.save_goal("save", 1000000, "Apartamento")
    cdb = new.worth_service.add("CDB", "cdb", put=100000)
    new.money_service.put_in_goal(goal, 5000, "Sobra", place_id=cdb)
    new.link.sync.collect()
    records, _position, _more = new.link.sync.changes_since(0)

    def before(kind):
        return sync_module.Kind(kind.name, kind.table, parents={"goal_id": "money_goal"}) if kind.name == "money_saving" else kind

    with old.money_service.money.scope() as connection:
        connection.executescript(OLD)
    known = tuple(before(kind) for kind in sync_module.KINDS if kind.name not in ("money_place", "money_move"))
    with monkeypatch.context() as earlier:
        earlier.setattr(sync_module, "KINDS", known)
        old.link.sync.apply(records)
        old.link.sync.collect()
    initialize_database(old.config.db_path)
    old.link.sync.collect()
    old.link.sync.collect()
    found = old.worth_service.worth()
    assert found.total == 105000 and found.held[0].steps[-1].note == "Sobra"
    # And it does not send back an empty note as if the person had erased it.
    records, _position, _more = old.link.sync.changes_since(0)
    new.link.sync.apply(records)
    assert new.money_service.savings(goal)[0].note == "Sobra" and new.worth_service.worth().total == 105000


# Rates


def answer(*pairs) -> bytes:
    return json.dumps([{"data": f"{date.fromisoformat(day):%d/%m/%Y}", "valor": value} for day, value in pairs]).encode()


def test_rates_of_the_central_bank(services, monkeypatch):  # noqa: F811
    rates, asked = services.rates_service, []

    def fetch(url):
        asked.append(url)
        return answer((ago(-20), "99.00"), (ago(1), "13.75"), (ago(5), "15.00"))

    monkeypatch.setattr(client, "get", fetch)
    assert rates.stale() and rates.kept() == ([], 0.0)
    rates.update()
    found, _at = rates.kept()
    assert [(rate.value, rate.day) for rate in found] == [(13.75, ago(1))] * 5 and not rates.stale()
    assert found[0].text == "13,75% ao ano"
    first, last = f"{local_today() - timedelta(75):%d/%m/%Y}", f"{local_today():%d/%m/%Y}"
    tail = f"/dados?formato=json&dataInicial={first}&dataFinal={last}"  # Two dates, and nothing about the person.
    assert all(url.startswith("https://api.bcb.gov.br/dados/serie/bcdata.sgs.") and url.endswith(tail) for url in asked)

    # One that fails keeps what it had.
    monkeypatch.setattr(client, "get", lambda url: b"<html>" if ".432/" in url else answer((ago(0), "1.00")))
    with pytest.raises(ValidationError):
        rates.update()
    assert [rate.value for rate in rates.kept()[0]] == [13.75, 1.0, 1.0, 1.0, 1.0]

    def offline(_url):
        raise OfflineError("x")

    monkeypatch.setattr(client, "get", offline)
    with pytest.raises(OfflineError, match="Sem internet"):
        rates.update()
    assert len(rates.kept()[0]) == 5
    asked.clear()
    monkeypatch.setattr(client, "get", fetch)
    services.settings_service.set("privacy.offline_mode", "true")
    with pytest.raises(ValidationError, match="desligadas"):
        rates.update()
    assert asked == []


# Typing


def type_keys(keys: str) -> tuple[str, int]:
    text, place = "", 0
    for key in keys:
        text, place = typed_amount(text[:place] + key + text[place:], place + 1, text)
    return text, place


def test_amounts_become_money_while_typed():
    typed = {"1500": "R$ 1.500", "1500,5": "R$ 1.500,5", "1500.50": "R$ 1.500,50", "0,05": "R$ 0,05", ",5": "R$ 0,5",
             "007": "R$ 7", "12a3": "R$ 123", "1,2,3": "R$ 1,23", "1,239": "R$ 1,23"}  # fmt: skip
    assert {keys: type_keys(keys)[0] for keys in typed} == typed
    assert typed_amount("1.234,56", 8) == ("R$ 1.234,56", 11)  # Pasted.
    assert typed_amount("R$ 1.00", 5, "R$ 1.500") == ("R$ 100", 4)  # Erased in the middle.
    assert typed_amount("abc", 3) == ("", 0) and typed_amount("", 0, "R$ 1") == ("", 0)


def test_no_steps_is_nothing():
    assert amounts([]) == (0, None)


# Assistant


def test_tools_of_the_agent(services):  # noqa: F811
    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    assert "ver_patrimonio" in FREE and not {"anotar_patrimonio", "atualizar_patrimonio"} & set(FREE)
    made = use("anotar_patrimonio", nome="Reserva", tipo="CDB ou RDB", banco="Nubank", pago="1000", vale="1.050,00")
    assert made == "Anotado: Reserva, R$ 1.050,00"
    use("criar_meta", tipo="juntar", valor="1000", nome="Viagem")
    use("guardar_na_meta", meta="viagem", valor="100", descricao="Sobra", onde="reserva")
    with pytest.raises(ValidationError, match="motivo"):
        use("guardar_na_meta", meta="viagem", valor="-50")
    use("guardar_na_meta", meta="viagem", valor="-50", descricao="Conserto", onde="reserva")
    assert use("atualizar_patrimonio", nome="reserva", acao="saiu", valor="100") == "Reserva: R$ 1.000,00"
    seen = use("ver_patrimonio")
    assert "Patrimônio: R$ 1.000,00" in seen and "Reserva (CDB ou RDB, Nubank): R$ 1.000,00" in seen
    assert "-R$ 50,00, Conserto" in use("ver_financas")
    use("apagar", tipo="patrimonio", nome="Reserva")
    assert services.worth_service.held() == [] and services.money_service.goals()[0].cents == 5000
    for wrong in ({"acao": "x"}, {"acao": "vale", "nome": "nada"}):
        with pytest.raises((ValidationError, NotFoundError)):
            use("atualizar_patrimonio", **{"nome": "Reserva", "valor": "1", **wrong})


# Page


def test_the_page_of_the_worth(page, money):  # noqa: F811
    worth = page.services.worth_service
    page.open_view("worth")
    page.worth.edit_money()
    form = page.window().findChildren(FormDialog)[-1]
    QTest.keyClicks(form.inputs["put"], "1500.5")
    assert form.inputs["put"].text() == "R$ 1.500,5"
    form.inputs["put"].editingFinished.emit()
    assert form.inputs["put"].text() == "R$ 1.500,50"
    submit(page, name="Reserva", kind="cdb", bank="Nubank")
    page.worth.edit_good()
    submit(page, name="Notebook", put="4500", now="3000")
    [good, cdb] = worth.held()
    assert (cdb.cents, good.cents, good.put) == (150050, 300000, 450000)
    page.worth.edit_move(cdb)
    submit(page, amount="1600")
    assert worth.one(cdb.place.id).cents == 160000

    money.save_goal("save", 6000000, "Apartamento")
    [goal] = [item.goal for item in money.goals()]
    page.open_view("goals")
    page.put(goal)
    submit(page, amount="500", note="Sobra da compra do mês")
    page.put(goal, out=True)
    form = submit(page, amount="200")
    assert "motivo" in form.notice.text()
    submit(page, note="Reparo do banheiro")
    assert [item.note for item in money.savings(goal.id)] == ["Reparo do banheiro", "Sobra da compra do mês"]
    page.open_view("worth")
    page.worth.place_goal(worth.loose()[0])
    submit(page, place=cdb.place.id)
    assert worth.one(cdb.place.id).cents == 190000 and ALREADY not in dict(page.worth.places()).values()
    page.worth.toggle(cdb.place.id)
    QApplication.processEvents()
    tips = {item.toolTip() for item in page.content.parentWidget().findChildren(QPushButton)}
    assert "Editar este lançamento" in tips and "Esconder o histórico de Reserva" in tips


def test_the_page_says_when_there_is_no_internet(page):  # noqa: F811
    page.open_view("worth")
    for _turn in range(100):
        QTest.qWait(20)
        if page.worth.problem:
            break
    assert "Sem internet" in page.worth.problem and not page.worth.asking
