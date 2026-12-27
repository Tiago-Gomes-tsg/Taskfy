from __future__ import annotations

import time

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from taskfy.core.models.entities import MoneySaving
from taskfy.core.services.money_service import money_text
from taskfy.core.services.rates_service import checked_text
from taskfy.core.services.worth_service import Held, Loose, Step, Worth, held_text, kinds
from taskfy.core.statement import LONGEST_TITLE, parse_cents
from taskfy.core.time_utils import local_today
from taskfy.ui.components.chart_widgets import BarList, LineChart
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import ElidedLabel, button, card, confirm, label, row
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

LAST_LINES = 30
AGAIN = 300  # Seconds to wait before asking for the rates again, after a problem.
ALREADY = -1  # The money of the goal is already in the amount of some place.
SHORT_MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
MOVES = (("Coloquei dinheiro", "in"), ("Tirei dinheiro", "out"), ("Quanto há hoje", "value"))
GOOD_MOVES = (("Quanto vale hoje", "value"), ("Gastei nele", "in"), ("Recebi de volta", "out"))


class WorthPanel(QObject):
    """The part of Finances with where the money is, the goods, how much it all adds up to, and the rates of the day."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.worth = page.services.worth_service
        self.rates = page.services.rates_service
        self.opened: set[int] = set()
        self.asking = False
        self.problem = ""
        self.failed = 0.0

    def draw(self) -> None:
        found, add = self.worth.worth(), self.page.content.addWidget
        if found.held or found.loose:
            self.page.content.addLayout(row(1, *self._new_buttons()))
            self._draw_totals(found)
        else:
            self.page.empty(
                "Quanto você tem, e onde",
                "Anote onde guarda o seu dinheiro, como a conta, o CDB ou as ações, e os seus bens, como o computador. "
                "Você escreve os valores: o Taskfy não fala com o banco.",
                "Adicionar dinheiro",
                self.edit_money,
            )
            self.page.content.addLayout(row(1, button("Adicionar um bem", self.edit_good, "plus"), 1))
        money = [item for item in found.held if item.kind["group"] != "goods"]
        goods = [item for item in found.held if item.kind["group"] == "goods"]
        if money or found.loose:
            rows = [self._held_row(item) for item in money] + [self._loose_row(item) for item in found.loose]
            add(card("Onde está meu dinheiro", *rows)[0])
        if goods:
            add(card("Meus bens", *[self._held_row(item) for item in goods])[0])
        add(self._rates_card())
        if self.rates.stale() and (not self.problem or time.monotonic() - self.failed > AGAIN):
            self.ask_rates()

    def _new_buttons(self) -> list[QWidget]:
        return [
            button("Adicionar um bem", self.edit_good, "plus"),
            button("Adicionar dinheiro", self.edit_money, "plus", primary=True),
        ]

    def _draw_totals(self, found: Worth) -> None:
        add = self.page.content.addWidget
        change = f"{money_text(found.change, plus=True)} neste mês" if found.change is not None else ""
        add(StatCard("Meu patrimônio", money_text(found.total), change))
        thirds = QHBoxLayout()
        thirds.setSpacing(12)
        for name, cents in (("Guardado", found.kept), ("Investido", found.invested), ("Bens", found.goods)):
            thirds.addWidget(StatCard(name, money_text(cents), _share(cents, found.total)), 1)
        self.page.content.addLayout(thirds)
        if len(found.history) > 1:
            chart = LineChart("Patrimônio no fim de cada mês")
            chart.set_rows([(_month_text(month), cents, money_text(cents)) for month, cents in found.history])
            add(card("Evolução", chart)[0])
        halves = QHBoxLayout()
        halves.setSpacing(12)
        for title, pairs in (("Dinheiro por banco", found.banks), ("Dinheiro por tipo", found.kinds)):
            if pairs:
                bars = BarList(title)
                bars.set_rows([(name, max(0, cents), money_text(cents)) for name, cents in pairs])
                frame, layout = card(title, bars)
                layout.addStretch(1)
                halves.addWidget(frame, 1)
        self.page.content.addLayout(halves)

    # Rows

    def _held_row(self, item: Held) -> QVBoxLayout:
        place, good = item.place, item.kind["group"] == "goods"
        shown = place.id in self.opened
        buttons = [
            button("Atualizar", lambda: self.edit_move(item), "edit", tooltip=f"Atualizar {place.name}"),
            button(
                "", lambda: self.toggle(place.id), "up" if shown else "down",
                tooltip=f"{'Esconder' if shown else 'Ver'} o histórico de {place.name}",
            ),
            button("", lambda: self.edit_place(item), "settings", tooltip=f"Mudar os dados de {place.name}"),
            button("", lambda: self.remove_place(item), "delete", tooltip=f"Apagar {place.name}"),
        ]  # fmt: skip
        layout = two_lines(place.name, held_text(item), money_text(item.cents), *buttons)
        if shown:
            for step in list(reversed(item.steps))[:LAST_LINES]:
                layout.addLayout(self._step_row(item, step, good))
        return layout

    def _loose_row(self, item: Loose) -> QVBoxLayout:
        where = button("Dizer onde está", lambda: self.place_goal(item), "wallet")
        return two_lines(f"Meta {item.name}", "Você ainda não disse onde este dinheiro está", money_text(item.cents), where)

    def _step_row(self, item: Held, step: Step, good: bool) -> QHBoxLayout:
        if step.kind == "value":
            what, amount = "Valor atualizado", money_text(step.cents)
        else:
            names = ("Custo", "Recebido") if good else ("Entrada", "Retirada")
            what, amount = names[step.cents < 0], money_text(step.cents, plus=not good)
        text = ": ".join(part for part in (what, step.note) if part)
        if step.move_id is None:
            return line_row(step.day, f"{text} (meta {step.goal})", amount)
        return line_row(
            step.day, text, amount,
            button("", lambda: self.edit_move(item, step), "edit", tooltip="Editar este lançamento"),
            button("", lambda: self.remove_move(step), "delete", tooltip="Apagar este lançamento"),
        )  # fmt: skip

    def toggle(self, place_id: int) -> None:
        self.opened ^= {place_id}
        self.page.refresh()

    # Forms

    def edit_money(self) -> None:
        self._new(
            "Adicionar dinheiro",
            [
                Field("name", "Nome", "", limit=60, hint="Ex.: CDB para emergências"),
                _kind_field("account", goods=False),
                Field("bank", "Banco ou corretora", "", limit=40, hint="Ex.: Nubank"),
                Field("put", "Quanto coloquei", 0, "money", hint="Vazio, se não lembra"),
                Field("day", "Quando", local_today().isoformat(), "date"),
                Field("now", "Quanto há hoje", 0, "money", hint="Vazio, se é o mesmo valor"),
                Field("detail", "Detalhe", "", limit=LONGEST_TITLE, hint="Ex.: 110% do CDI, vence em 2028"),
            ],
        )

    def edit_good(self) -> None:
        self._new(
            "Adicionar um bem",
            [
                Field("name", "Nome", "", limit=60, hint="Ex.: Notebook"),
                _kind_field("computer", goods=True),
                Field("put", "Quanto custou", 0, "money", hint="Ex.: R$ 4.500,00"),
                Field("day", "Comprado em", local_today().isoformat(), "date"),
                Field("now", "Quanto acho que vale hoje", 0, "money", hint="Vazio, se é o mesmo valor"),
                Field("detail", "Detalhe", "", limit=LONGEST_TITLE, hint="Ex.: Dell, 16 GB"),
            ],
        )

    def _new(self, title: str, fields: list[Field]) -> None:
        def save(values: dict) -> None:
            put, now = (abs(parse_cents(text)) if text.strip() else None for text in (values["put"], values["now"]))
            self.worth.add(
                values["name"], values["kind"], values.get("bank", ""), values["detail"], put or 0, values["day"], now
            )
            self.page.saved()

        open_form(self.page, title, fields, save)

    def edit_place(self, item: Held) -> None:
        place, good = item.place, item.kind["group"] == "goods"

        def save(values: dict) -> None:
            self.worth.save_place(values["name"], values["kind"], values.get("bank", ""), values["detail"], place.id)
            self.page.saved()

        fields = [Field("name", "Nome", place.name, limit=60), _kind_field(place.kind, goods=good)]
        if not good:
            fields.append(Field("bank", "Banco ou corretora", place.bank, limit=40, hint="Ex.: Nubank"))
        fields.append(Field("detail", "Detalhe", place.detail, limit=LONGEST_TITLE))
        open_form(self.page, f"Mudar {place.name}", fields, save)

    def edit_move(self, item: Held, step: Step | None = None) -> None:
        good = item.kind["group"] == "goods"
        what = "value" if not step or step.kind == "value" else "out" if step.cents < 0 else "in"

        def save(values: dict) -> None:
            cents = abs(parse_cents(values["amount"]))
            self.worth.save_move(
                item.place.id, "value" if values["what"] == "value" else "move",
                -cents if values["what"] == "out" else cents, values["note"], values["day"], step and step.move_id,
            )  # fmt: skip
            self.page.saved()

        open_form(
            self.page,
            item.place.name,
            [
                Field("what", "O que aconteceu", what, "choice", options=GOOD_MOVES if good else MOVES),
                Field("amount", "Valor", step.cents if step else 0, "money", hint=f"Hoje está em {money_text(item.cents)}"),
                Field("note", "Descrição", step.note if step else "", limit=LONGEST_TITLE, hint="Se quiser. Ex.: Sobra do mês"),
                Field("day", "Dia", step.day if step else local_today().isoformat(), "date"),
            ],
            save,
        )

    def place_goal(self, item: Loose) -> None:
        def save(values: dict) -> None:
            chosen = values["place"]
            self.page.money.place_goal(item.goal_id, None if chosen == ALREADY else chosen)
            self.page.saved()

        open_form(
            self.page,
            f"Onde está o dinheiro de {item.name}?",
            [
                Field(
                    "about", "",
                    "Se escolher um lugar, este valor é somado ao que há nele. Se ele já faz parte do valor que você "
                    "anotou em algum lugar, escolha a primeira opção, para não contar duas vezes.",
                    "note",
                ),
                Field("place", "Onde", ALREADY, "choice", options=(("Já está nos valores que anotei", ALREADY), *self.places())),
            ],
            save,
        )  # fmt: skip

    def places(self) -> list[tuple[str, int]]:
        """To choose where the money of a goal goes."""
        return [(item.place.name, item.place.id) for item in self.worth.held() if item.kind["group"] != "goods"]

    def remove_place(self, item: Held) -> None:
        name = item.place.name
        text = "O histórico dele também some, aqui e nos outros aparelhos."
        if any(step.goal for step in item.steps):
            text += " O que é de uma meta continua na meta."
        confirm(self.page, f"Apagar {name}?", text, "Apagar", lambda: self.page.change(self.worth.remove_place, item.place.id))

    def remove_move(self, step: Step) -> None:
        text = f"{money_text(step.cents)}, em {_day_text(step.day)}."
        confirm(
            self.page, "Apagar este lançamento?", text, "Apagar",
            lambda: self.page.change(self.worth.remove_move, step.move_id),
        )  # fmt: skip

    # Rates

    def _rates_card(self) -> QWidget:
        rates, at = self.rates.kept()
        frame, layout = card("Taxas")
        for rate in rates:
            found = row()
            found.addWidget(ElidedLabel(f"{rate.name}: {rate.about}", ""), 1)
            found.addWidget(label(rate.when, wrap=False))
            found.addWidget(label(rate.text, "SectionTitle", wrap=False))
            layout.addLayout(found)
        if self.asking:
            text = "Buscando no Banco Central…"
        elif self.problem:
            text = self.problem + (f" Estes valores são de {checked_text(at)}." if rates and at else "")
        else:
            text = f"Fonte: Banco Central. Conferido em {checked_text(at)}." if at else ""
        again = button("Atualizar taxas", self.ask_rates, "restore")
        again.setEnabled(not self.asking)
        status = label(text)
        bottom = row()
        bottom.addWidget(status, 1)
        bottom.addWidget(again)
        layout.addLayout(bottom)
        return frame

    def ask_rates(self) -> None:
        if self.asking:
            return
        self.asking, self.problem = True, ""

        def end(problem: str = "") -> None:
            self.asking, self.problem, self.failed = False, problem, time.monotonic()
            if self.page.view == "worth":
                self.page.refresh()

        run_in_background(self, self.rates.update, lambda _none: end(), end)


def saving_text(item: MoneySaving, places: dict[int, str]) -> str:
    text = item.note or ("Guardado" if item.cents > 0 else "Retirado")
    return f"{text} ({places[item.place_id]})" if item.place_id in places else text


def two_lines(title: str, detail: str, amount: str, *buttons: QWidget) -> QVBoxLayout:
    """The name and the amount, with the details below them."""
    name, about = ElidedLabel(title, "SectionTitle"), ElidedLabel(detail, "Muted")
    name.setToolTip(plain_tip(title))
    about.setToolTip(plain_tip(detail))
    top, bottom = row(), row(spacing=4)
    top.addWidget(name, 1)
    top.addWidget(label(amount, "SectionTitle", wrap=False))
    bottom.addWidget(about, 1)
    for item in buttons:
        bottom.addWidget(item)
    layout = QVBoxLayout()
    layout.setSpacing(2)
    layout.addLayout(top)
    layout.addLayout(bottom)
    return layout


def line_row(day: str, text: str, amount: str, *buttons: QWidget) -> QHBoxLayout:
    when, title = label(_day_text(day), wrap=False), ElidedLabel(text, "")
    when.setMinimumWidth(78)
    title.setToolTip(plain_tip(text))
    found = row(when)
    found.addWidget(title, 1)
    for item in (label(amount, "", wrap=False), *buttons):
        found.addWidget(item)
    return found


def _kind_field(value: str, *, goods: bool) -> Field:
    options = tuple((item["name"], item["key"]) for item in kinds() if (item["group"] == "goods") == goods)
    return Field("kind", "Tipo", value, "choice", options=options)


def _day_text(day: str) -> str:
    return f"{day[8:]}/{day[5:7]}/{day[:4]}"


def _month_text(month: str) -> str:
    return f"{SHORT_MONTHS[int(month[5:]) - 1]}/{month[2:4]}"


def _share(cents: int, total: int) -> str:
    return f"{round(cents * 100 / total)}% do total" if total > 0 else ""
