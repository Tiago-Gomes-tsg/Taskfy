from __future__ import annotations

import json
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from uuid import uuid4

from taskfy.app.config import project_root
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import MoneyBill, MoneyEntry, MoneyGoal, MoneySaving
from taskfy.core.repositories.money_repository import MoneyRepository
from taskfy.core.statement import LONGEST_TITLE, MOST_CENTS, Line
from taskfy.core.text import fold
from taskfy.core.time_utils import local_today, utc_now_iso

# The phone reads the same file.
READY = project_root() / "taskfy" / "resources" / "financas.json"
OTHER = "Outros"
APART = "Entre minhas contas"  # Money that only changes place. It is neither an expense nor an income.
REPEATS = {"": "Não repete", "week": "Toda semana", "month": "Todo mês", "year": "Todo ano"}
GOALS = {"save": "Juntar dinheiro", "limit": "Gastar no máximo, por mês"}
NEAR = timedelta(days=3)  # A payment may reach the statement some days later.
MOST_TIMES = 480
ENTRIES, BILLS, GOAL_TABLE, SAVINGS = "money_entries", "money_bills", "money_goals", "money_savings"
PLACES, MOVES = "money_places", "money_moves"


@dataclass(frozen=True, slots=True)
class Month:
    entered: int
    spent: int  # Positive.
    categories: list[tuple[str, int]]  # What was spent in each one, from the largest.


@dataclass(frozen=True, slots=True)
class Imported:
    added: int
    known: int  # Came in another statement.
    matched: int  # The person, or a bill that was paid, had already written it.


@dataclass(frozen=True, slots=True)
class Progress:
    goal: MoneyGoal
    cents: int  # Put together, or spent this month.


@cache
def ready() -> dict:
    return json.loads(READY.read_text("utf-8"))


def categories() -> list[str]:
    return list(ready()["categories"])


class MoneyService:
    """Everything stays on the devices of the person: no bank is asked, and no bank password exists here.

    The rules are repeated in celular/src/financas.js, for the phone.
    """

    def __init__(self, money: MoneyRepository):
        self.money = money

    # Entries

    def entries(self, month: str = "", search: str = "") -> list[MoneyEntry]:
        """Of a month, such as 2026-12, or all of them. From the newest."""
        found = self.money.entries(f"{month}-01", f"{month}-31") if month else self.money.entries()
        words = fold(search).split()
        return [item for item in found if all(word in fold(f"{item.title} {item.category}") for word in words)]

    def entry(self, entry_id: int) -> MoneyEntry:
        found = next((item for item in self.money.every_entry() if item.id == entry_id and not item.hidden_at), None)
        if not found:
            raise NotFoundError("Este lançamento não existe mais.")
        return found

    def save_entry(
        self, title: str, cents: int, day: str = "", category: str = "", entry_id: int | None = None
    ) -> int:
        """An expense has negative cents. Without a category, it is guessed from the title."""
        title = _title(title)
        values = {"title": title, "cents": check_amount(cents), "day": check_day(day)}
        values["category"] = _category(category) if category else self.guess(title)
        if entry_id is None:
            values["mark"] = uuid4().hex
        else:
            self.entry(entry_id)
        return self.money.save(ENTRIES, entry_id, **values)

    def remove_entry(self, entry_id: int) -> None:
        if self.entry(entry_id).bank:
            self.money.save(ENTRIES, entry_id, hidden_at=utc_now_iso())
        else:
            self.money.delete(ENTRIES, entry_id)

    def guess(self, title: str, before: dict[str, str] | None = None) -> str:
        """The category that the person gave last time to the same title, or the one of a known word."""
        before = self._chosen() if before is None else before
        if known := before.get(fold(title)):
            return known
        text = f" {' '.join(re.sub(r'[^a-z0-9]', ' ', fold(title)).split())} "
        return next((name for name, words in ready()["words"] if any(f" {word}" in text for word in words)), OTHER)

    def _chosen(self) -> dict[str, str]:
        return {fold(item.title): item.category for item in self.money.every_entry()}

    def import_lines(self, lines: list[Line], invert: bool = False) -> Imported:
        """Bring in what is not here yet. `invert` is for a statement that shows expenses as positive."""
        mine = self.money.every_entry()
        known = {item.bank for item in mine if item.bank}
        # What was written by hand waits for its line of the statement.
        waiting = [item for item in mine if not item.bank and not item.hidden_at]
        chosen = {fold(item.title): item.category for item in mine}
        changes: list[tuple[int | None, dict]] = []
        added = matched = 0
        for line in lines:
            if line.mark in known:
                continue
            known.add(line.mark)
            cents, day = -line.cents if invert else line.cents, date.fromisoformat(line.day)
            near = [
                (abs(date.fromisoformat(item.day) - day), index)
                for index, item in enumerate(waiting)
                if item.cents == cents and abs(date.fromisoformat(item.day) - day) <= NEAR
            ]
            if near:
                changes.append((waiting.pop(min(near)[1]).id, {"bank": line.mark}))
                matched += 1
                continue
            values = {"mark": line.mark, "bank": line.mark, "title": line.title, "cents": cents, "day": line.day}
            changes.append((None, {**values, "category": self.guess(line.title, chosen)}))
            added += 1
        self.money.save_all(ENTRIES, changes)
        return Imported(added, len(lines) - added - matched, matched)

    def month(self, month: str) -> Month:
        entered, spent = 0, {}
        for item in self.entries(month):
            if item.category == APART:
                continue
            if item.cents > 0:
                entered += item.cents
            else:
                spent[item.category] = spent.get(item.category, 0) - item.cents
        ordered = sorted(spent.items(), key=lambda pair: (-pair[1], fold(pair[0])))
        return Month(entered, sum(spent.values()), ordered)

    # Bills

    def bills(self) -> list[MoneyBill]:
        """The ones still to pay, from the first to be due."""
        return [item for item in self.money.bills() if not item.closed_at]

    def bill(self, bill_id: int) -> MoneyBill:
        found = next((item for item in self.bills() if item.id == bill_id), None)
        if not found:
            raise NotFoundError("Esta conta não existe mais.")
        return found

    def save_bill(
        self, title: str, cents: int, due: str, repeats: str = "", times: int = 0, category: str = "",
        bill_id: int | None = None,
    ) -> int:  # fmt: skip
        """`cents` is 0 when the amount changes every time, and `times` is 0 when it has no end."""
        if repeats not in REPEATS:
            raise ValidationError("Escolha de quanto em quanto tempo a conta se repete.")
        if not 0 <= int(times) <= MOST_TIMES:
            raise ValidationError(f"Use de 0 a {MOST_TIMES} vezes.")
        title, due = _title(title), check_day(due)
        values = {
            "title": title, "cents": check_amount(cents, empty=True), "due": due, "repeats": repeats,
            "times": int(times) if repeats else 0, "category": _category(category) if category else self.guess(title),
        }  # fmt: skip
        if bill_id is None:
            values["mark"] = uuid4().hex
        if bill_id is None or self.bill(bill_id).due != due:
            values["month_day"] = int(due[8:])
        return self.money.save(BILLS, bill_id, **values)

    def remove_bill(self, bill_id: int) -> None:
        """What was already paid stays in the entries."""
        self.money.delete(BILLS, bill_id)

    def pay_bill(self, bill_id: int, cents: int = 0, day: str = "") -> bool:
        """Write down that it was paid. No money moves. True when the statement had already brought the payment."""
        bill = self.bill(bill_id)
        cents, day = check_amount(cents or bill.cents, empty=True), check_day(day)
        if not cents:
            raise ValidationError("Escreva quanto você pagou.")
        name, paid = f"{bill.mark}-{bill.due}", date.fromisoformat(day)
        mine = [item for item in self.money.every_entry() if not item.hidden_at]
        near = [
            (abs(date.fromisoformat(item.day) - paid), item.id)
            for item in mine
            if item.bank and not item.bill and item.cents == -cents and abs(date.fromisoformat(item.day) - paid) <= NEAR
        ]
        # Another device may have paid the same one before both talked.
        if not any(item.bill == name for item in mine):
            if near:
                self.money.save(ENTRIES, min(near)[1], bill=name)
            else:
                self.money.save(
                    ENTRIES, None, mark=name, bill=name, title=bill.title, cents=-cents, day=day, category=bill.category
                )
        following = next_due(bill.due, bill.repeats, bill.month_day)
        if not following or bill.times == 1:
            self.money.save(BILLS, bill_id, closed_at=utc_now_iso())
        else:
            self.money.save(BILLS, bill_id, due=following, times=max(0, bill.times - 1))
        return bool(near)

    # Goals

    def goals(self) -> list[Progress]:
        saved: dict[int, int] = {}
        for item in self.money.savings():
            saved[item.goal_id] = saved.get(item.goal_id, 0) + item.cents
        now = self.month(local_today().isoformat()[:7])
        spent = dict(now.categories)
        return [
            Progress(
                goal,
                saved.get(goal.id, 0)
                if goal.kind == "save"
                else spent.get(goal.category, 0) if goal.category else now.spent,
            )
            for goal in self.money.goals()
        ]

    def save_goal(self, kind: str, cents: int, name: str = "", category: str = "", goal_id: int | None = None) -> int:
        """The name of a limit comes from its category. An empty category is everything spent in the month."""
        if kind not in GOALS:
            raise ValidationError("Escolha o tipo da meta.")
        if kind == "limit":
            category = _category(category) if category else ""
            name = f"Limite de {category}" if category else "Limite do mês"
        else:
            category = ""
        name = check_name(name)
        if any(fold(item.name) == fold(name) and item.id != goal_id for item in self.money.goals()):
            raise ValidationError("Já existe uma meta com esse nome.")
        return self.money.save(GOAL_TABLE, goal_id, name=name, kind=kind, cents=abs(check_amount(cents)), category=category)

    def remove_goal(self, goal_id: int) -> None:
        self.money.remove_goal(goal_id)

    def savings(self, goal_id: int) -> list[MoneySaving]:
        """What was put in a goal and taken from it, from the newest."""
        found = [item for item in self.money.savings() if item.goal_id == goal_id]
        return sorted(found, key=lambda item: (item.day, item.created_at, item.id), reverse=True)

    def put_in_goal(
        self, goal_id: int, cents: int, note: str = "", day: str = "", place_id: int | None = None,
        counted: bool = False, saving_id: int | None = None,
    ) -> int:  # fmt: skip
        """Negative takes it out, and then the reason is needed. Returns how much there is.

        With `place_id` the money also goes into that place, or leaves it. `counted` says that some place already has it.
        """
        from taskfy.core.services.worth_service import next_moment

        now = next((item for item in self.goals() if item.goal.id == goal_id), None)
        if not now or now.goal.kind != "save":
            raise NotFoundError("Esta meta não existe mais.")
        before = next((item for item in self.savings(goal_id) if item.id == saving_id), None) if saving_id else None
        if saving_id and not before:
            raise NotFoundError("Este lançamento não existe mais.")
        cents, note, day = check_amount(cents), check_note(note), check_day(day)
        if day > local_today().isoformat():
            raise ValidationError("Use um dia até hoje.")
        if cents < 0 and not note and not (before and before.cents < 0):  # Older versions did not ask for it.
            raise ValidationError("Escreva o motivo da retirada.")
        total = now.cents + cents - (before.cents if before else 0)
        if total < 0:
            raise ValidationError("Não dá para tirar mais do que foi guardado.")
        values = {"cents": cents, "note": note, "day": day, "place_id": place_id or None}
        near = self._check_place(place_id, cents, before) if place_id else []
        if not before:
            values["created_at"] = next_moment([*near, *self.savings(goal_id)], day)
        self.money.save(SAVINGS, saving_id, goal_id=goal_id, counted=int(counted and not place_id), **values)
        return total

    def _check_place(self, place_id: int, cents: int, before: MoneySaving | None = None) -> list:
        """Refuse what does not fit there. Returns what the place already has."""
        from taskfy.core.services.worth_service import WorthService, too_much

        held = WorthService(self.money).one(place_id)
        if held.kind["group"] == "goods":
            raise ValidationError("Escolha um lugar que guarda dinheiro.")
        mine = before.cents if before and before.place_id == place_id else 0
        if cents < 0 and held.cents + cents - mine < 0:
            raise ValidationError(too_much(held))
        return held.steps

    def remove_saving(self, saving_id: int) -> None:
        found = next((item for item in self.money.savings() if item.id == saving_id), None)
        if not found:
            raise NotFoundError("Este lançamento não existe mais.")
        if sum(item.cents for item in self.savings(found.goal_id)) - found.cents < 0:
            raise ValidationError("Apague antes as retiradas que usaram este valor.")
        self.money.delete(SAVINGS, saving_id)

    def place_goal(self, goal_id: int, place_id: int | None) -> None:
        """Say where is what the goal had without a place. Nothing in `place_id` means that some place already has it."""
        from taskfy.core.services.worth_service import WorthService

        waiting = [item for item in self.savings(goal_id) if not item.place_id and not item.counted]
        added, worth = sum(item.cents for item in waiting), WorthService(self.money)
        if place_id:
            self._check_place(place_id, added)
            before = worth.one(place_id).cents
        values = {"place_id": place_id or None, "counted": int(not place_id)}
        self.money.save_all(SAVINGS, [(item.id, values) for item in waiting])
        # An amount written for the place after these days would hide them, so today gets the new one.
        if place_id and worth.one(place_id).cents != before + added:
            worth.save_move(place_id, "value", before + added)


def next_due(due: str, repeats: str, month_day: int) -> str:
    """The due day after this one. Nothing when it does not repeat."""
    day = date.fromisoformat(due)
    if repeats == "week":
        return (day + timedelta(days=7)).isoformat()
    if repeats not in ("month", "year"):
        return ""
    months = day.year * 12 + day.month - 1 + (1 if repeats == "month" else 12)
    year, month = divmod(months, 12)
    return date(year, month + 1, min(month_day, monthrange(year, month + 1)[1])).isoformat()


def money_text(cents: int, *, plus: bool = False) -> str:
    whole, part = divmod(abs(int(cents)), 100)
    sign = "-" if cents < 0 else "+" if plus and cents else ""
    return f"{sign}R$ {whole:,}".replace(",", ".") + f",{part:02d}"


def check_name(text: str, most: int = 60, *, empty: bool = False) -> str:
    text = " ".join(text.split())
    if not (text or empty) or len(text) > most:
        raise ValidationError(f"Escreva um nome de até {most} letras.")
    return text


def check_note(text: str) -> str:
    text = " ".join(text.split())
    if len(text) > LONGEST_TITLE:
        raise ValidationError(f"Escreva uma descrição de até {LONGEST_TITLE} letras.")
    return text


def _title(text: str) -> str:
    text = " ".join(text.split())
    if not text or len(text) > LONGEST_TITLE:
        raise ValidationError(f"Escreva uma descrição de até {LONGEST_TITLE} letras.")
    return text


def check_amount(cents: int, *, empty: bool = False) -> int:
    if not cents and not empty:
        raise ValidationError("O valor não pode ser zero.")
    if abs(int(cents)) > MOST_CENTS:
        raise ValidationError("Este valor é grande demais.")
    return int(cents)


def check_day(text: str) -> str:
    if not text:
        return local_today().isoformat()
    try:
        day = date.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError("Esta data não existe. Escreva como 2026-12-24.") from exc
    if not 1990 <= day.year <= 2100:
        raise ValidationError("Confira o ano da data.")
    return day.isoformat()


def _category(name: str) -> str:
    found = next((item for item in categories() if fold(item) == fold(name.strip())), None)
    if not found:
        raise ValidationError(f"Categorias: {', '.join(categories())}.")
    return found
