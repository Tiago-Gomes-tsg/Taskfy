from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import uuid4

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import MoneyPlace
from taskfy.core.repositories.money_repository import MoneyRepository
from taskfy.core.services.money_service import (
    MOVES,
    PLACES,
    check_amount,
    check_day,
    check_name,
    check_note,
    money_text,
    ready,
)
from taskfy.core.text import fold
from taskfy.core.time_utils import local_today, utc_now_iso

LOOSE = "Metas, sem dizer onde"
NO_BANK = "Sem banco informado"
UNKNOWN = {"key": "", "name": "Outro", "group": "invested"}  # A kind of a newer version of Taskfy.
MONTHS_SHOWN = 12


@dataclass(frozen=True, slots=True)
class Step:
    """One line of the history of a place."""

    day: str
    kind: str  # move or value
    cents: int
    note: str
    created_at: str
    move_id: int | None = None  # Nothing when it belongs to a goal, and is changed there.
    goal: str = ""


@dataclass(frozen=True, slots=True)
class Held:
    place: MoneyPlace
    kind: dict
    steps: list[Step]  # From the oldest.
    cents: int  # How much there is today.
    put: int | None  # What was put, less what was taken out. Nothing when the person never said it.


@dataclass(frozen=True, slots=True)
class Loose:
    """What was put in a goal without saying where the money is."""

    goal_id: int
    name: str
    steps: list[Step]
    cents: int


@dataclass(slots=True)
class Worth:
    held: list[Held] = field(default_factory=list)  # From the largest.
    loose: list[Loose] = field(default_factory=list)
    kept: int = 0
    invested: int = 0
    goods: int = 0
    kinds: list[tuple[str, int]] = field(default_factory=list)  # Only money, from the largest.
    banks: list[tuple[str, int]] = field(default_factory=list)
    history: list[tuple[str, int]] = field(default_factory=list)  # The end of each month, and today.

    @property
    def total(self) -> int:
        return self.kept + self.invested + self.goods

    @property
    def change(self) -> int | None:
        """Since the end of the last month."""
        return self.history[-1][1] - self.history[-2][1] if len(self.history) > 1 else None


def kinds() -> list[dict]:
    return ready()["places"]


def kind_of(key: str) -> dict:
    return next((item for item in kinds() if item["key"] == key), UNKNOWN)


def amounts(steps: list[Step], day: str = "9999") -> tuple[int, int | None]:
    """How much there was at the end of a day, and what had been put. On the same day, a value counts after the moves."""
    now, put = 0, None
    for step in sorted(steps, key=lambda step: (step.day, step.created_at, step.kind == "value", step.cents)):
        if step.day > day:
            break
        if step.kind == "value":
            now = step.cents
        else:
            now += step.cents
            put = (put or 0) + step.cents
    return now, put


def next_moment(steps: list[Step], day: str) -> str:
    """When a new line is written. Two of the same day never share a second, because their order changes the result."""
    last = max((step.created_at for step in steps if step.day == day), default="")
    now = utc_now_iso()
    return now if now > last else (datetime.fromisoformat(last) + timedelta(seconds=1)).isoformat()


class WorthService:
    """Where the money of the person is, their goods, and how much all of it adds up to.

    Nothing is asked to a bank: the amounts are the ones the person wrote. The rules are repeated in
    celular/src/patrimonio.js, for the phone.
    """

    def __init__(self, money: MoneyRepository):
        self.money = money

    def held(self) -> list[Held]:
        steps: dict[int, list[Step]] = {}
        for item in self.money.moves():
            step = Step(item.day, item.kind, item.cents, item.note, item.created_at, item.id)
            steps.setdefault(item.place_id, []).append(step)
        goals = {goal.id: goal.name for goal in self.money.goals()}
        for item in self.money.savings():
            if item.place_id:
                step = Step(item.day, "move", item.cents, item.note, item.created_at, goal=goals[item.goal_id])
                steps.setdefault(item.place_id, []).append(step)
        found = []
        for place in self.money.places():
            mine = sorted(steps.get(place.id, []), key=lambda step: (step.day, step.created_at))
            found.append(Held(place, kind_of(place.kind), mine, *amounts(mine)))
        return sorted(found, key=lambda item: (-item.cents, fold(item.place.name)))

    def one(self, place_id: int) -> Held:
        found = next((item for item in self.held() if item.place.id == place_id), None)
        if not found:
            raise NotFoundError("Este item não existe mais.")
        return found

    def loose(self) -> list[Loose]:
        steps: dict[int, list[Step]] = {}
        for item in self.money.savings():
            if not item.place_id and not item.counted:
                step = Step(item.day, "move", item.cents, item.note, item.created_at)
                steps.setdefault(item.goal_id, []).append(step)
        goals = [goal for goal in self.money.goals() if goal.id in steps]
        found = [Loose(goal.id, goal.name, steps[goal.id], amounts(steps[goal.id])[0]) for goal in goals]
        return [item for item in found if item.cents]

    def worth(self) -> Worth:
        found = Worth(self.held(), self.loose())
        by_kind: dict[str, int] = {}
        by_bank: dict[str, list] = {}
        for item in found.held:
            group = item.kind["group"]
            setattr(found, group, getattr(found, group) + item.cents)
            if group == "goods" or not item.cents:
                continue
            by_kind[item.kind["name"]] = by_kind.get(item.kind["name"], 0) + item.cents
            bank = item.place.bank or NO_BANK
            by_bank.setdefault(fold(bank), [bank, 0])[1] += item.cents
        if spare := sum(item.cents for item in found.loose):
            found.kept += spare
            by_kind[LOOSE] = spare
            by_bank[LOOSE] = [LOOSE, spare]
        found.kinds = _largest(by_kind.items())
        found.banks = _largest(by_bank.values())
        found.history = _history([item.steps for item in (*found.held, *found.loose)])
        return found

    def save_place(self, name: str, kind: str, bank: str = "", detail: str = "", place_id: int | None = None) -> int:
        if kind not in {item["key"] for item in kinds()}:
            raise ValidationError("Escolha o tipo.")
        values = {
            "name": check_name(name), "kind": kind, "detail": check_note(detail),
            "bank": "" if kind_of(kind)["group"] == "goods" else check_name(bank, 40, empty=True),
        }  # fmt: skip
        if any(fold(item.name) == fold(values["name"]) and item.id != place_id for item in self.money.places()):
            raise ValidationError("Já existe um item com esse nome.")
        if place_id is None:
            values["mark"] = uuid4().hex
        else:
            self.one(place_id)
        return self.money.save(PLACES, place_id, **values)

    def add(
        self, name: str, kind: str, bank: str = "", detail: str = "", put: int = 0, day: str = "", now: int | None = None
    ) -> int:
        """`put` is what was paid, or put there, on `day`. `now` is what it is worth today, when it is not the same."""
        put, day = check_amount(abs(put), empty=True), past_day(day)
        if now is not None:
            now = check_amount(abs(now), empty=True)
        elif not put:
            raise ValidationError("Escreva quanto você pôs, ou quanto vale hoje.")
        place = self.save_place(name, kind, bank, detail)
        rows = []
        if put:
            rows.append((None, {"place_id": place, "kind": "move", "cents": put, "day": day}))
        if now is not None and (now != put or not put):
            today = local_today().isoformat()
            rows.append((None, {"place_id": place, "kind": "value", "cents": now, "day": today}))
        self.money.save_all(MOVES, rows)
        return place

    def save_move(
        self, place_id: int, kind: str, cents: int, note: str = "", day: str = "", move_id: int | None = None
    ) -> int:
        """Money that went in, or out when negative, or how much there is on that day. Returns how much there is now."""
        held = self.one(place_id)
        if kind not in ("move", "value"):
            raise ValidationError("Diga se pôs, tirou, ou se é o valor de hoje.")
        cents = check_amount(abs(cents) if kind == "value" else cents, empty=kind == "value")
        note, day = check_note(note), past_day(day)
        before = next((step for step in held.steps if step.move_id == move_id), None) if move_id else None
        if move_id and not before:
            raise NotFoundError("Este lançamento não existe mais.")
        others = [step for step in held.steps if step is not before]
        moment = before.created_at if before else next_moment(others, day)
        now = amounts([*others, Step(day, kind, cents, note, moment)])[0]
        if now < 0:
            raise ValidationError(too_much(held))
        values = {"place_id": place_id, "kind": kind, "cents": cents, "day": day, "note": note, "created_at": moment}
        self.money.save(MOVES, move_id, **values)
        return now

    def remove_move(self, move_id: int) -> None:
        self.money.delete(MOVES, move_id)

    def remove_place(self, place_id: int) -> None:
        """What a goal had there goes back to not saying where it is."""
        self.money.delete(PLACES, place_id)


def held_text(item: Held) -> str:
    """The detail comes last, because it is what a narrow window cuts."""
    place = item.place
    parts = [", ".join(fact for fact in (item.kind["name"], place.bank) if fact)]
    if item.put is not None and item.put > 0:
        gain = item.cents - item.put
        if item.kind["group"] == "goods":
            parts.append(f"Custou {money_text(item.put)}")
        elif gain and place.kind not in ("account", "cash"):
            parts.append(f"Coloquei {money_text(item.put)}, {'rendeu' if gain > 0 else 'perdeu'} {money_text(abs(gain))}")
    return ". ".join([*parts, place.detail] if place.detail else parts)


def past_day(text: str) -> str:
    day = check_day(text)
    if day > local_today().isoformat():
        raise ValidationError("Use um dia até hoje.")
    return day


def too_much(held: Held) -> str:
    return f"Há só {money_text(held.cents)} em {held.place.name}. Se o valor mudou, atualize-o antes."


def _largest(pairs) -> list[tuple[str, int]]:
    return sorted(((name, cents) for name, cents in pairs if cents), key=lambda pair: (-pair[1], fold(pair[0])))


def _history(all_steps: list[list[Step]]) -> list[tuple[str, int]]:
    days = [step.day for steps in all_steps for step in steps]
    if not days:
        return []
    today = local_today().isoformat()
    year, month = map(int, today[:7].split("-"))
    found = []
    for back in range(MONTHS_SHOWN - 1, -1, -1):
        this_year, this_month = divmod(year * 12 + month - 1 - back, 12)
        name = f"{this_year:04d}-{this_month + 1:02d}"
        if name < min(days)[:7]:
            continue
        end = f"{name}-{monthrange(this_year, this_month + 1)[1]:02d}" if back else "9999"
        found.append((name, sum(amounts(steps, end)[0] for steps in all_steps)))
    return found
