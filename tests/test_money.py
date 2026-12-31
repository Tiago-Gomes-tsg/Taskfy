from __future__ import annotations

import inspect
import os
import re
from datetime import date, datetime, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.quick_entry import parse_entry
from taskfy.core.repositories.money_lock_repository import MoneyLockRepository
from taskfy.core.services import money_service
from taskfy.core.services.money_service import (
    APART,
    Imported,
    categories,
    goal_text,
    money_text,
    next_due,
    plan_text,
)
from taskfy.core.statement import parse_cents, parse_day, read_statement
from taskfy.core.time_utils import local_today
from taskfy.integrations.agents.tools_server import FREE, MONEY_DELETABLE, OF_MONEY, TOOLS, ToolBox
from taskfy.ui.components.form_dialog import FormDialog

OFX = """OFXHEADER:100
CHARSET:1252
<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKACCTFROM><ACCTID>123-4</BANKACCTFROM><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261203120000[-3:BRT]<TRNAMT>-25.90<FITID>1<MEMO>IFD*Padaria S&amp;B</STMTTRN>
<STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261203</DTPOSTED><TRNAMT>-5.00</TRNAMT><MEMO>Ônibus</MEMO></STMTTRN>
<STMTTRN><DTPOSTED>20261203<TRNAMT>-5.00<MEMO>Ônibus
<STMTTRN><DTPOSTED>20261205<TRNAMT>3500.00<NAME>SALARIO
</BANKTRANLIST></STMTRS></OFX>"""


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture()
def money(services):
    return services.money_service


def test_amounts_as_people_and_banks_write_them():
    written = {
        "25,90": 2590, "25.9": 2590, "R$ 1.234,56": 123456, "1,234.56": 123456, "1.234": 123400, "1.234.567": 123456700,
        "-10": -1000, "R$ -10,00": -1000, "(10,00)": -1000, "10,00 D": -1000, "10,00 C": 1000, "−3,5": -350, ",50": 50,
    }  # fmt: skip
    assert {text: parse_cents(text) for text in written} == written
    assert parse_cents("-25.900", exact=True) == -2590
    for wrong in ("", "abc", "R$", "12a3", "9" * 15):
        with pytest.raises(ValidationError):
            parse_cents(wrong)
    assert [money_text(cents) for cents in (0, -5, 123456789)] == ["R$ 0,00", "-R$ 0,05", "R$ 1.234.567,89"]


def test_days_that_do_not_exist_are_left_out():
    assert [parse_day(text) for text in ("24/12/2026", "2026-12-24T10:00", "24/12/26", "20261224", "31/02/2026", "x")] == [
        "2026-12-24", "2026-12-24", "2026-12-24", "2026-12-24", "", "",
    ]  # fmt: skip


def test_ofx_and_the_same_file_twice(money):
    found = read_statement(OFX.encode("cp1252"))
    assert [(line.day, line.title, line.cents) for line in found.lines] == [
        ("2026-12-03", "IFD*Padaria S&B", -2590), ("2026-12-03", "Ônibus", -500), ("2026-12-03", "Ônibus", -500),
        ("2026-12-05", "SALARIO", 350000),
    ]  # fmt: skip
    assert not found.card and not found.inverted
    assert money.import_lines(found.lines) == Imported(4, 0, 0)
    # The bank may write the next file in another charset.
    assert money.import_lines(read_statement(OFX.encode()).lines) == Imported(0, 4, 0)
    december = money.month("2026-12")
    assert (december.entered, december.spent) == (350000, 3590)
    assert december.categories == [("Alimentação", 2590), ("Transporte", 1000)]


def test_csv_of_several_banks():
    nubank = "Data,Valor,Identificador,Descrição\n03/12/2026,-10.50,abc,Compra no débito - Mercado Bom\n"
    inter = (
        "Extrato Conta Corrente\nConta ;123\n\nData Lançamento;Histórico;Descrição;Valor;Saldo\n"
        "03/12/2026;Pix enviado;Maria;-1.010,50;5,00\n04/12/2026;Saldo do dia;Saldo do dia;5,00;5,00\n"
    )
    bradesco = 'Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)\n03/12/26;"Conta de luz";1;;99,90;1\n04/12/26;Pix;2;7,00;;1\n'
    read = lambda text: [(line.day, line.title, line.cents) for line in read_statement(text.encode()).lines]  # noqa: E731
    assert read(nubank) == [("2026-12-03", "Compra no débito - Mercado Bom", -1050)]
    assert read(inter) == [("2026-12-03", "Maria", -101050)]
    assert read(bradesco) == [("2026-12-03", "Conta de luz", -9990), ("2026-12-04", "Pix", 700)]
    card = read_statement(b"date,title,amount\n2026-12-03,Uber,20.00\n2026-12-04,Pagamento recebido,-50.00\n")
    assert card.card and card.inverted
    for wrong in (b"", b"a,b\n1,2", b"\x89PNG\r\n\x1a\n\x00\x00", b"<OFX></OFX>"):
        with pytest.raises(ValidationError):
            read_statement(wrong)


def test_an_inverted_statement_is_the_same_on_the_next_time(money):
    card = read_statement(b"date,title,amount\n2026-12-03,Uber,20.00\n2026-12-04,Pagamento recebido,-50.00\n")
    money.import_lines(card.lines, invert=True)
    assert [(item.cents, item.category) for item in money.entries()] == [(5000, APART), (-2000, "Transporte")]
    assert money.month("2026-12").entered == 0  # Paying the card is not an income.
    assert money.import_lines(card.lines, invert=False).known == 2


def test_what_was_typed_before_joins_the_line_of_the_statement(money):
    mine = money.save_entry("Padaria", -2590, "2026-12-02")
    far = money.save_entry("Ônibus", -500, "2026-11-20")
    assert money.import_lines(read_statement(OFX.encode()).lines) == Imported(3, 0, 1)
    assert money.entry(mine).bank and not money.entry(far).bank
    assert money.entry(mine).title == "Padaria"
    assert money.import_lines(read_statement(OFX.encode()).lines).known == 4


def test_a_line_that_was_deleted_does_not_come_back(money):
    lines = read_statement(OFX.encode()).lines
    money.import_lines(lines)
    gone = next(item for item in money.entries() if item.title == "SALARIO")
    money.remove_entry(gone.id)
    assert money.import_lines(lines).added == 0
    assert money.month("2026-12").entered == 0
    with pytest.raises(NotFoundError):
        money.entry(gone.id)


def test_the_category_follows_the_last_choice(money):
    first = money.save_entry("Loja do Zé", -100)
    assert money.entry(first).category == "Compras"
    money.save_entry("Loja do Zé", -100, category="lazer", entry_id=first)
    assert money.entry(money.save_entry("LOJA DO ZE", -100)).category == "Lazer"
    assert money.guess("Barbearia") == "Outros"  # "bar" alone is a word, not the start of one.
    with pytest.raises(ValidationError):
        money.save_entry("Algo", -1, category="Inventada")
    for wrong in (("", -1, ""), ("Algo", 0, ""), ("Algo", -1, "2026-02-30")):
        with pytest.raises(ValidationError):
            money.save_entry(*wrong)


def test_a_bill_keeps_the_31_through_shorter_months():
    due, seen = "2026-12-31", []
    for _month in range(4):
        due = next_due(due, "month", 31)
        seen.append(due)
    assert seen == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"]
    assert next_due("2028-02-29", "year", 29) == "2029-02-28"
    assert next_due("2026-12-28", "week", 28) == "2027-01-04"


def test_paying_bills(money):
    due = local_today().isoformat()
    bill = money.save_bill("Notebook", 30000, due, "month", times=2, category="Compras")
    assert money.pay_bill(bill) is False
    [entry] = money.entries()
    assert (entry.cents, entry.category, money.bill(bill).times) == (-30000, "Compras", 1)
    money.pay_bill(bill)
    assert money.bills() == [] and len(money.entries()) == 2
    changing = money.save_bill("Luz", 0, due, "month")
    with pytest.raises(ValidationError):
        money.pay_bill(changing)
    money.pay_bill(changing, 9000)
    assert money.bill(changing).cents == 0


def test_a_bill_already_in_the_statement_is_not_counted_twice(money):
    line = read_statement(b"Data,Valor,Descricao\n03/12/2026,-90.00,ENEL\n").lines
    money.import_lines(line)
    bill = money.save_bill("Luz", 9000, "2026-12-03")
    assert money.pay_bill(bill, day="2026-12-04") is True
    assert len(money.entries()) == 1 and money.bills() == []
    # The other way around: paid here first, and then the statement comes.
    other = money.save_bill("Água", 5000, "2026-12-10")
    money.pay_bill(other, day="2026-12-10")
    line = read_statement(b"Data,Valor,Descricao\n11/12/2026,-50.00,SABESP\n").lines
    assert money.import_lines(line) == Imported(0, 0, 1)


def test_goals(money):
    trip = money.save_goal("save", 100000, "Viagem")
    assert money.put_in_goal(trip, 30000) == 30000 and money.put_in_goal(trip, -10000, "Conserto") == 20000
    with pytest.raises(ValidationError):
        money.put_in_goal(trip, -20001, "Conserto")
    with pytest.raises(ValidationError):
        money.save_goal("save", 1, "viagem")
    money.save_goal("limit", 50000, category="Mercado")
    money.save_goal("limit", 90000)
    money.save_entry("Compra", -7000, category="Mercado")
    money.save_entry("Cinema", -3000, category="Lazer")
    money.save_entry("Reserva", -99999, category=APART)
    assert {item.goal.name: item.cents for item in money.goals()} == {
        "Viagem": 20000, "Limite de Mercado": 7000, "Limite do mês": 10000,
    }  # fmt: skip
    money.remove_goal(trip)
    assert money.money.savings() == []


def test_bills_in_the_summary_of_the_day(services):
    noon = datetime(2026, 12, 24, 12).astimezone()
    said = lambda: next((line.text for line in services.briefing_service.lines(now=noon) if line.key == "bills"), "")  # noqa: E731
    add = lambda title, days: services.money_service.save_bill(title, 100, (date(2026, 12, 24) + timedelta(days)).isoformat())  # noqa: E731
    add("Longe", 4)
    assert said() == ""
    add("Perto", 3)
    assert said() == "A próxima conta é “Perto”, em 3 dias."
    add("Amanhã", 1)
    assert said() == "A próxima conta é “Amanhã”, amanhã."
    add("Luz", 0)
    assert said() == "A conta “Luz” vence hoje."
    add("Água", 0)
    assert said() == "2 contas vencem hoje. A primeira é “Luz”."
    add("Gás", -1)
    assert said() == "Você tem 1 conta atrasada e 2 que vencem hoje. Comece por “Gás”."


def test_tools_of_the_agent(services):
    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    assert "ver_financas" in FREE
    writing = {"lancar_dinheiro", "criar_conta_a_pagar", "marcar_conta_paga", "criar_meta", "guardar_na_meta"}
    assert not writing & set(FREE)  # What writes waits for the person's yes.
    assert "Padaria, -R$ 12,50" in use("lancar_dinheiro", tipo="gasto", titulo="Padaria", valor="12,50")
    use("criar_conta_a_pagar", titulo="Internet", vence=local_today().isoformat(), valor="99,90", repete="mes")
    assert "A próxima vence em" in use("marcar_conta_paga", nome="internet")
    use("criar_meta", tipo="juntar", valor="1000", nome="Viagem")
    assert use("guardar_na_meta", meta="viagem", valor="100") == "Viagem: R$ 100,00 de R$ 1.000,00"
    seen = use("ver_financas")
    assert "saiu R$ 112,40" in seen and "Internet" in seen and "todo mês" in seen and "- Viagem: R$ 100,00" in seen
    assert "para ver quanto ainda dá para gastar" in seen
    later = (local_today() + timedelta(days=400)).isoformat()
    use("editar_financas", tipo="meta", nome="Viagem", prazo=later)
    assert services.money_service.goals()[0].goal.due == later and "por mês" in use("ver_financas")
    use("editar_financas", tipo="meta", nome="Viagem", prazo="nenhum")
    assert services.money_service.goals()[0].goal.due == ""
    use("criar_meta", tipo="juntar", valor="10", nome="Curso", prazo=later)
    use("apagar", tipo="meta", nome="Curso")
    use("apagar", tipo="conta_a_pagar", nome="Internet")
    use("apagar", tipo="meta", nome="Viagem")
    assert services.money_service.bills() == [] and services.money_service.goals() == []
    with pytest.raises(ValidationError):
        use("ver_financas", mes="dezembro")


@pytest.fixture()
def the_12th(monkeypatch):
    monkeypatch.setattr(money_service, "local_today", lambda: date(2026, 12, 12))


def test_what_can_still_be_spent(money, the_12th):
    assert money.plan() is None and plan_text(None)[0] == ""
    money.save_entry("Salário", 300000, "2026-12-05", "Renda" if "Renda" in categories() else "Outros")
    money.save_entry("Compra", -50000, "2026-12-06", "Mercado")
    money.save_entry("Fatura", -99999, "2026-12-06", APART)
    money.save_bill("Aluguel", 100000, "2026-11-30", "month")  # Late, and due again on the 30th.
    money.save_bill("Fatura", 80000, "2026-12-20", "month", category=APART)
    money.save_bill("Luz", 0, "2026-12-20", "month")
    money.save_bill("Curso", 1000, "2026-12-14", "week", times=2)
    trip = money.save_goal("save", 100000, "Viagem", due="2027-03-01")
    money.put_in_goal(trip, 8000, day="2026-12-10")
    plan = money.plan()
    assert (plan.to_pay, plan.saved, plan.unknown, plan.days) == (202000, 8000, 1, 20)
    assert plan_text(plan) == (
        "Ainda dá para gastar neste mês", "R$ 400,00",
        "São R$ 20,00 por dia, nos 20 dias que restam. Já descontei R$ 2.020,00 de contas a pagar e R$ 80,00 "
        "guardados em metas. Falta contar 1 conta sem valor.",
    )  # fmt: skip
    money.save_goal("limit", 200000)
    assert plan_text(money.plan())[:2] == ("Passou do limite do mês", "R$ 520,00")
    money.save_goal("limit", 60000, category="Mercado")
    assert money.limit_warnings() == ["Limite de Mercado: já foram 83%."]


def test_against_the_month_before(money, the_12th):
    assert money.compared("2026-12") == "" and money.history("2026-12") == []
    money.save_entry("Compra", -10000, "2026-11-12", "Mercado")
    money.save_entry("Compra", -70000, "2026-11-13", "Mercado")
    money.save_entry("Compra", -9000, "2026-12-01", "Mercado")
    money.save_entry("Cinema", -4000, "2026-12-02", "Lazer")
    assert money.compared("2026-12") == (
        "Até o dia 12, você gastou R$ 30,00 a mais que em novembro. A maior diferença foi em Lazer, com R$ 40,00 a mais."
    )
    assert money.history("2026-12") == [("2026-11", 80000), ("2026-12", 13000)]
    assert money.compared("2027-01") == ""


def test_a_goal_with_a_day_to_be_ready(money, the_12th):
    trip = money.save_goal("save", 100000, "Viagem", due="2027-03-01")
    assert goal_text(money.goals()[0]).endswith("Para ter tudo até 01/03/2027, guarde R$ 333,34 por mês.")
    with pytest.raises(ValidationError):
        money.save_goal("save", 1, "Outra", due="2026-12-12")
    money.save_goal("save", 100000, "Viagem", goal_id=trip)
    assert money.goals()[0].goal.due == ""


def test_an_entry_in_one_line(money):
    today = date(2026, 12, 12)
    read = {
        "almoço 25,90 ontem": ("Almoço", -2590, "2026-12-11"),
        "gastei 30 reais no mercado": ("Mercado", -3000, "2026-12-12"),
        "2 pizzas 60": ("2 pizzas", -6000, "2026-12-12"),
        "R$ 18 uber 99": ("Uber 99", -1800, "2026-12-12"),
        "Recebi 1.500 do freela dia 20": ("Freela", 150000, "2026-11-20"),
        "salário 3500 em 05/12": ("Salário", 350000, "2026-12-05"),
        "presente +50 24/12": ("Presente", 5000, "2025-12-24"),
    }
    assert {text: parse_entry(text, today) for text in read} == read
    for wrong in ("", "almoço", "25,90", "almoço 0", "almoço 10 31/02"):
        with pytest.raises(ValidationError):
            parse_entry(wrong, today)


@pytest.fixture()
def page(services):
    from taskfy.ui.windows.main_window import MainWindow

    QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.resize(window.minimumSize())
    window.show()
    window.show_page("money")
    QApplication.processEvents()
    yield window.pages["money"]
    window.force_quit = True
    window.close()
    window.deleteLater()


def submit(page, **values):
    form = page.window().findChildren(FormDialog)[-1]
    for key, value in values.items():
        widget = form.inputs[key]
        if hasattr(widget, "findData"):
            assert widget.findData(value) >= 0
            widget.setCurrentIndex(widget.findData(value))
        else:
            widget.setText(value)
    form.submitted.emit()
    QApplication.processEvents()
    return form


def test_the_page(page, money):
    page.edit_entry()
    form = submit(page, amount="abc", title="Almoço")
    assert "25,90" in form.notice.text() and not money.entries()
    submit(page, amount="32,50")
    assert money.entries()[0].cents == -3250 and money.entries()[0].day == local_today().isoformat()

    page.review(read_statement(b"date,title,amount\n2026-11-03,Uber,20.00\n"))
    submit(page)
    assert page._month() == "2026-11" or local_today().isoformat()[:7] == "2026-11"
    assert money.entries("2026-11")[0].cents == -2000

    page.typed.setText("recebi 100 do freela")
    page.save_typed()
    assert money.entries()[0].cents == 10000 and page.typed.text() == "" and page.month == ""
    page.typed.setText("sem valor")
    page.save_typed()
    assert page.typed.text() == "sem valor"

    page.open_view("bills")
    page.edit_bill()
    submit(page, title="Internet", amount="")
    [bill] = money.bills()
    page.pay(bill)
    submit(page, amount="99,90")
    assert money.bills()[0].due > bill.due
    page.open_view("goals")
    page.edit_goal()
    submit(page, amount="500", kind="limit", category="Mercado")
    assert money.goals()[0].goal.name == "Limite de Mercado"
    page.edit_goal()
    form = submit(page, amount="500", name="Viagem", due="amanhã")
    assert "30/06/2027" in form.notice.text()
    submit(page, due="30/06/2090")
    assert money.goals()[1].goal.due == "2090-06-30"


def test_nothing_is_cut_in_the_smallest_window(page, money):
    long = "Um nome de compra muito comprido que o banco mandou " * 2
    for index in range(45):
        money.save_entry(long, -123456789, category=categories()[index % 13])
    money.save_bill(long, 123456789, "2026-01-31", "month", 400)
    money.save_goal("save", 123456789, "Uma meta com um nome bem grande para caber na tela dela", due="2090-06-30")
    money.save_goal("limit", 123456789, category=categories()[1])
    money.save_goal("limit", 123456789)
    money.save_entry(long, -123456789, f"{money_service.month_before(local_today().isoformat()[:7])}-01")
    worth = page.services.worth_service
    place = worth.add(long[:60], "cdb", long[:40], long, 12345678900)
    worth.add("Um bem com nome comprido que não cabe em uma linha só", "good", detail=long, put=123456789)
    saving = next(item.goal.id for item in money.goals() if item.goal.kind == "save")
    money.put_in_goal(saving, 123456, long, place_id=place)
    money.put_in_goal(saving, 12345678)
    page.worth.toggle(place)
    for view in ("month", "bills", "goals", "worth"):
        page.open_view(view)
        QApplication.processEvents()
        assert page.content.parentWidget().width() <= page.scroll.viewport().width()
        area = page.scroll.viewport()
        for item in page.content.parentWidget().findChildren(QPushButton):
            if item.isVisible():
                assert item.mapTo(area, QPoint(item.width(), 0)).x() <= area.width(), (view, item.text())


def test_a_password_closes_the_tools_and_the_summary(services, monkeypatch):
    lock, box = services.money_lock, ToolBox(services)
    services.money_service.save_bill("Segredo", 12345, local_today().isoformat())
    said = lambda: next(line.text for line in services.briefing_service.lines() if line.key == "bills")  # noqa: E731
    assert "Segredo" in said() and "Segredo" in box.call("ver_financas", {})
    code = lock.turn_on("1234", "1234")
    assert lock.is_open() and "1234" not in "".join(lock.kept.get()) and "Segredo" not in said()
    for name in OF_MONEY:  # Also while the person has it open.
        with pytest.raises(ValidationError, match="bloqueada com senha"):
            box.call(name, {})
    for kind in MONEY_DELETABLE:
        with pytest.raises(ValidationError, match="bloqueada com senha"):
            box.call("apagar", {"tipo": kind, "nome": "Segredo"})
    lock.close()
    for _try in range(5):
        with pytest.raises(ValidationError, match="incorreta"):
            lock.open("0000")
    with pytest.raises(ValidationError, match="Espere"):
        lock.open("1234")
    lock._until = 0
    with pytest.raises(ValidationError):
        lock.turn_off("0000")
    lock._until = 0
    lock.recover(code)
    assert not lock.on() and services.money_service.bills()[0].title == "Segredo"


def test_every_tool_that_touches_money_is_closed(services):
    """A new tool of Finanças enters OF_MONEY too."""
    for name in {tool["name"] for tool in TOOLS} - OF_MONEY - {"apagar"}:
        source = inspect.getsource(getattr(ToolBox, name)) if hasattr(ToolBox, name) else ""
        assert not re.search(r"money_service|worth_service", source), name


def test_an_older_backup_keeps_the_password(services, tmp_path):
    from taskfy.core.backup.intake import copy_rows, keep_ours

    live, fresh = services.config.db_path, tmp_path / "fresh.db"
    services.backup_service.create_local_backup()
    copy_rows(live, fresh)
    services.money_lock.turn_on("1234", "1234")
    keep_ours(fresh, live)
    assert MoneyLockRepository(fresh).get() == services.money_lock.kept.get()


def test_the_page_asks_for_the_password(page, money):
    money.save_entry("Segredo", -5000)
    lock = page.lock
    page.set_lock()
    submit(page, password="1234", again="1234")
    code = page.window().findChildren(FormDialog)[-1]
    assert len(code.inputs["code"].text()) == 19
    page.close_again()
    QApplication.processEvents()
    assert code.isVisible() and not lock.is_open()
    lock.open("1234")
    page.refresh()
    code.submitted.emit()
    page.edit_entry(money.entries()[0])
    page.close_again()  # As after five minutes.
    QApplication.processEvents()
    texts = lambda: " ".join(item.text() for item in page.findChildren(QLabel) if item.isVisible())  # noqa: E731
    assert "Segredo" not in texts() and "bloqueada" in texts() and not page.tabs["bills"].isVisible()
    assert not [form for form in page.window().findChildren(FormDialog) if form.isVisible()]
    page.password.setText("0000")
    page.unlock()
    assert not lock.is_open()
    page.password.setText("1234")
    page.unlock()
    QApplication.processEvents()
    assert lock.is_open() and page.tabs["bills"].isVisible()
    page.window().show_page("tasks")
    QApplication.processEvents()
    assert not lock.is_open()
    page.window().show_page("money")
    QApplication.processEvents()
    assert "bloqueada" in texts()
