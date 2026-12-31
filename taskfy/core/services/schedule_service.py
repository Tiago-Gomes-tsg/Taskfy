from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta
from uuid import uuid4

from taskfy.core import planner
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import (
    RoutineItem,
    StreakRule,
    StudyBlock,
    StudyPause,
    StudyRoutine,
    StudySession,
    StudySubject,
    Task,
)
from taskfy.core.planner import DAY, clock, days_of
from taskfy.core.repositories.study_repository import StudyRepository
from taskfy.core.text import fold
from taskfy.core.time_utils import WEEKDAYS as DAY_NAMES
from taskfy.core.time_utils import (
    end_of_day,
    format_day,
    is_whole_day,
    local_day,
    local_now,
    local_today,
    to_local,
    utc_now_iso,
)

LIMITS = planner.DATA["routine"]
TIMES = dict(planner.DATA["times"])
FOCUS = {int(value): name for value, name in planner.DATA["focus"]}
EVERY_DAY = "0,1,2,3,4,5,6"
COLORS = ("#6FB1FF", "#FF9F6E", "#66D3A0", "#C79BFF", "#F2C879", "#FF8FB1", "#5FD0D8", "#B5CC6A")
CATEGORY = "Estudos"
AUTO = re.compile(r"a[0-9]{1,9}")
MOST_WAY = 240
MOST_WEEKS = 52
FREE_NIGHT = (22 * 60, 10 * 60)  # A sleep without a time: no study after the first nor before the second.
LEAST_FOCUS = 5 * 60  # Seconds. Less than this is a focus started by mistake.
CARD_SECONDS = 20
WITH_WORKOUT = "gym|"  # Begins the mark of a time of the gym that came with a workout in another date.
LATE_HOURS = 4  # A study of yesterday can still be done until this time.
LEAST_SLOT = 15
AHEAD = 6  # How many days a study that lost its place looks for another one.
REMIND_AT = 20  # The hour of the night when a fire that still waits is remembered.
OLDEST = 1100  # Days that a streak looks back.


@dataclass(slots=True)
class DayItem:
    """What the routine has on one date, in minutes of that date. It may begin before it or end after it."""

    item: RoutineItem | None
    title: str
    kind: str
    start: int  # With the way and the getting ready.
    end: int
    first: int
    last: int
    changed: bool


@dataclass(slots=True)
class FreeSlot:
    start: datetime
    end: datetime
    label: str
    light: bool  # Only for something quick, such as cards in the lunch.


@dataclass(slots=True)
class Streak:
    key: str
    title: str
    color: str
    count: int
    best: int
    today: str  # done, due or free
    recent: list[dict]  # The last 14 days, each with `date` and `state`.
    grace: int  # Misses that can still happen this week.
    owed: int  # Misses that another day of this week can still cover.
    rule: StreakRule


@dataclass(frozen=True, slots=True)
class Either:
    """Something that is on one day or on another of the same week."""

    item: RoutineItem
    days: list[date]
    chosen: date | None  # None when it does not happen in this week.


class ScheduleService:
    """The routine becomes a week of study, the week becomes tasks, and what is done keeps the fire alive.

    The rules are the same in `celular/src/cronograma.js`: change both. Nothing here uses the AI or the internet.
    """

    def __init__(self, study: StudyRepository, tasks, gym, notebooks=None):
        self.study = study
        self.tasks = tasks
        self.gym = gym
        self.notebooks = notebooks
        self._weeks: dict[str, list[dict] | None] = {}  # The weeks that are not the usual one, by what they are made of.

    # Routine

    def routine(self) -> StudyRoutine:
        usual = StudyRoutine(id=0, **{name: item["default"] for name, item in LIMITS.items()})
        found = next(iter(self.study.rows("study_routine")), usual)
        for name, item in LIMITS.items():  # Another device may send any number.
            setattr(found, name, max(item["min"], min(item["max"], getattr(found, name))))
        return found

    def save_routine(self, **changes) -> str:
        """Changes how the week is made, and makes it again."""
        clean = {}
        for name, value in changes.items():
            if name in LIMITS:
                clean[name] = _number(value, LIMITS[name]["name"], LIMITS[name]["min"], LIMITS[name]["max"])
            elif name == "best_time":
                if value not in TIMES:
                    raise ValidationError("Escolha manhã, tarde, noite ou tanto faz.")
                clean[name] = value
            elif name == "rest_days":
                clean[name] = _weekdays(value)
            elif name == "make_tasks":
                clean[name] = int(bool(value))
            else:
                raise ValidationError(f"O cronograma não tem o ajuste {name}.")
        self._keep_routine(**clean)
        return self.rebuild()

    def _keep_routine(self, **changes) -> None:
        now = self.routine()
        values = {name: value for name, value in asdict(now).items() if name not in ("id", "created_at", "updated_at")}
        if now.id:
            self.study.save("study_routine", now.id, **values | changes)
        else:
            self.study.save("study_routine", None, id=1, **values | changes)

    def questions(self) -> list[dict]:
        """What everybody has and was not answered yet, in the order of the interview."""
        answered = set(self.routine().answered.split(","))
        known = {item.kind for item in self.items()}
        return [kind for kind in planner.DATA["kinds"] if kind["base"] and kind["key"] not in answered | known]

    def answer_no(self, kind: str) -> None:
        """The person does not have it, so nobody asks again."""
        if kind not in planner.KINDS:
            raise ValidationError("Esse tipo de compromisso não existe.")
        answered = set(filter(None, self.routine().answered.split(",")))
        self._keep_routine(answered=",".join(sorted(answered | {kind})))

    def items(self) -> list[RoutineItem]:
        """What is of every week, in the order of the day."""
        return sorted(self._items(weekly=True), key=lambda item: (item.starts, item.title))

    def _items(self, *, weekly: bool = False) -> list[RoutineItem]:
        found = self.study.rows("routine_items", "WHERE day = '' ORDER BY id" if weekly else "ORDER BY id")
        for item in found:
            item.starts, item.ends = item.starts % DAY, item.ends % DAY
            for name in ("ready", "going", "coming", "spare"):
                setattr(item, name, max(0, min(MOST_WAY, getattr(item, name))))
            item.every = max(1, min(MOST_WEEKS, item.every))
            item.since = item.since if _day_of(item.since) else ""
        return found

    def item(self, item_id: int) -> RoutineItem:
        found = next((item for item in self._items() if item.id == item_id), None)
        if not found:
            raise NotFoundError("Esse compromisso não está mais na rotina.")
        return found

    def save_item(self, values: dict, item_id: int | None = None) -> str:
        """Puts or changes something of the routine. The times are minutes of the day or a text such as 07:30."""
        self.study.save("routine_items", item_id, **self._clean_item(values, self.item(item_id) if item_id else None))
        return self.rebuild()

    def save_items(self, items: list[dict]) -> str:
        """Several at once, such as the answers of the interview. The week is made only once."""
        self.study.save_all("routine_items", [(None, self._clean_item(values)) for values in items])
        return self.rebuild()

    def _clean_item(self, values: dict, before: RoutineItem | None = None) -> dict:
        kind = values.get("kind") or (before.kind if before else "other")
        usual = planner.KINDS.get(kind)
        if not usual:
            raise ValidationError("Esse tipo de compromisso não existe.")
        now = asdict(before) if before else {
            "mark": uuid4().hex, "title": usual["name"] if kind != "other" else "", "weekdays": usual["days"],
            "starts": usual["starts"], "ends": usual["ends"],
            # The forms show the usual minutes, and here nobody would see them. Only a sleep has them without being told.
            **{name: usual[name] if kind == "sleep" else 0 for name in ("ready", "going", "coming")},
            "light": 0, "travel_light": 0, "spare": 0, "loose": 0, "day": "", "replaces": "",
            "closes": 0, "usual": -1, "every": 1, "since": "", "cancels": "",
        }  # fmt: skip
        if not before and kind == "sleep" and values.get("loose"):
            now["starts"], now["ends"] = FREE_NIGHT
            now["title"] = "Noite sem hora"
        unknown = set(values) - set(now) - {"kind"}
        if unknown:
            raise ValidationError(f"A rotina não tem o campo {', '.join(sorted(unknown))}.")
        now |= {name: value for name, value in values.items() if value is not None}
        clean = {
            "mark": now["mark"],
            "kind": kind,
            "title": _text(now["title"], "um nome para o compromisso"),
            "weekdays": _weekdays(now["weekdays"]),
            "starts": minutes_of(now["starts"]),
            "ends": minutes_of(now["ends"]),
            "light": int(bool(now["light"])),
            "travel_light": int(bool(now["travel_light"])),
            "loose": int(bool(now["loose"])),
            "closes": int(bool(now["closes"])),
            "usual": _number(now["usual"], "O dia mais comum", -1, 6),
            "every": _number(now["every"], "A cada quantas semanas", 1, MOST_WEEKS),
            "since": "",
            "cancels": str(now["cancels"] or ""),
            "day": now["day"],
            "replaces": now["replaces"],
        }
        for name, title in (("ready", "Se arrumar"), ("going", "Ir"), ("coming", "Voltar"), ("spare", "Folga depois")):
            clean[name] = _number(now[name], title, 0, MOST_WAY)
        if not clean["weekdays"] and not clean["day"]:
            raise ValidationError("Escolha pelo menos um dia da semana.")
        days = days_of(clean["weekdays"])
        if len(days) < 2 or kind == "sleep":
            clean["usual"] = -1
        elif clean["usual"] >= 0 and clean["usual"] not in days and "usual" not in values:
            clean["usual"] = days[0]  # Only the days changed.
        if clean["usual"] >= 0 and clean["usual"] not in days:
            raise ValidationError("O dia mais comum precisa ser um dos dias marcados.")
        if clean["every"] > 1:
            first = _day_of(str(now["since"] or local_today().isoformat()))
            if not first:
                raise ValidationError("Diga uma data em que isso acontece.")
            clean["since"] = first.isoformat()
        if clean["cancels"] and (
            clean["cancels"] == clean["mark"] or not any(o.mark == clean["cancels"] for o in self._items(weekly=True))
        ):
            raise ValidationError("Escolha da rotina o compromisso que não acontece nesse dia.")
        if clean["starts"] == clean["ends"] and not clean["day"] and not clean["cancels"]:
            raise ValidationError("O começo e o fim não podem ser iguais.")
        return clean

    def remove_item(self, item_id: int) -> str:
        item = self.item(item_id)
        for other in self._items():
            if other.replaces == item.mark or (other.cancels == item.mark and other.starts == other.ends):
                self.study.delete("routine_items", other.id)  # Also a day off from something that is not there anymore.
            elif other.cancels == item.mark:
                self.study.save("routine_items", other.id, cancels="")
        self.study.delete("routine_items", item_id)
        if not item.day and not any(other.kind == item.kind for other in self.items()):
            self.answer_no(item.kind)
        return self.rebuild()

    # One date that is different

    def change_date(self, item_id: int, day: date, starts=None, ends=None) -> list[str]:
        """Moves a commitment only on one date. Without times, it does not happen on it. Tells what else moved."""
        item = self.item(item_id)
        base = next((other for other in self._items() if other.mark == item.replaces), item)
        if starts is None:
            starts = ends = base.starts
        else:
            starts = minutes_of(starts)
            length = (base.ends - base.starts) % DAY
            ends = (starts + length) % DAY if ends is None else minutes_of(ends)
            if starts == ends:
                raise ValidationError("O começo e o fim não podem ser iguais.")
        self._keep_date(base, day, starts, ends)
        return self.refit(day)

    def _keep_date(self, base: RoutineItem, day: date, starts: int, ends: int) -> None:
        before = next((o for o in self._items() if o.day == day.isoformat() and o.replaces == base.mark), None)
        values = {name: getattr(base, name) for name in ("kind", "title", "ready", "going", "coming", "spare", "closes")}
        values |= {"weekdays": "", "starts": starts, "ends": ends, "day": day.isoformat(), "replaces": base.mark}
        if before:
            self.study.save("routine_items", before.id, **values)
        else:
            self.study.save("routine_items", None, mark=f"{base.mark}|{day.isoformat()}", **values)

    def follow_workout(self, day: date, happens: bool | None) -> list[str]:
        """The time of the gym in one date goes with its workout. None is the usual. Tells what changed.

        What the person changed by hand on that date stays, and so do the studies that they put at a time.
        """
        gym = [item for item in self.items() if item.kind == "gym"]
        if not gym or day < local_today():
            return []
        marks, text = {item.mark for item in gym}, day.isoformat()
        dated = [item for item in self._items() if item.day == text and item.replaces in marks]
        mine = [item for item in dated if item.mark.startswith(WITH_WORKOUT)]
        weekly = [asdict(item) for item in self._items(weekly=True)]
        usual = [item for item in planner.on_day(weekly, day.weekday(), text) if item["kind"] == "gym"]
        need = None if len(dated) > len(mine) or bool(usual) == happens else happens
        if mine and need is not None and all((item.starts != item.ends) == need for item in mine):
            return []
        for item in mine:
            self.study.delete("routine_items", item.id)
        if need is None:
            return self.refit(day, held=self._by_hand(day)) if mine else []
        if not need:
            for item in usual:
                self._add_workout(next(one for one in gym if one.mark == item["mark"]), day, item["starts"], item["starts"])
            self.refresh()
            return [f"{usual[0]['title']} saiu de {format_day(day)} no cronograma"]
        base, held = gym[0], self._by_hand(day)
        before, length = base.ready + base.going, (base.ends - base.starts) % DAY
        wanted, size = base.starts - before, before + length + base.coming
        now = local_now()
        after = now.hour * 60 + now.minute if day == now.date() and text not in self.activity()["gym"] else 0
        free = tight = self._windows(day, margin=False)
        for item in self.agenda(day):
            if item.mark in held:
                free = planner.subtract(free, item.start, item.start + item.minutes)
        spot = planner.nearest(free, wanted, size, after)
        spot = planner.nearest(tight, wanted, size, after) if spot is None else spot
        first = wanted if spot is None else spot
        # The other studies give way, so they are not in the way.
        there = [*self._crossing_items(day, first, size), *self._crossing_studies(day, first, size, held)]
        instead = self._crossing_items(day, wanted, size) + self._crossing_studies(day, wanted, size, held)
        starts = first + before
        self._add_workout(base, day, starts % DAY, (starts + length) % DAY)
        said = f"{base.title} entrou no cronograma de {format_day(day)}, às {clock(starts % DAY)}"
        if there:
            said += f", no mesmo horário de {', '.join(there)}. Mude um dos dois no Cronograma"
        elif first != wanted and instead:
            said += f", porque às {clock(base.starts)} tem {', '.join(instead)}"
        return [said, *self.refit(day, held=held)]

    def _add_workout(self, base: RoutineItem, day: date, starts: int, ends: int) -> None:
        values = {name: getattr(base, name) for name in ("kind", "title", "ready", "going", "coming", "spare", "closes")}
        values |= {"weekdays": "", "starts": starts, "ends": ends, "day": day.isoformat(), "replaces": base.mark}
        self.study.save("routine_items", None, mark=f"{WITH_WORKOUT}{base.mark}|{day.isoformat()}", **values)

    def _by_hand(self, day: date) -> set[str]:
        """The studies of a date whose time the person chose."""
        fixed = {block.mark for block in self.week_blocks(day) if block.fixed}
        return {item.mark for item in self.agenda(day) if _open(item) and (item.moved or item.mark.rpartition("|")[0] in fixed)}

    def either(self, day: date) -> list[Either]:
        """What is on one day or another in the week of a date, and the day it is on. First the usual one."""
        items, monday = self._items(), day - timedelta(days=day.weekday())
        changed = {(item.replaces, item.day): item.starts != item.ends for item in items if item.replaces}
        found = []
        for item in items:
            if item.day or item.usual < 0 or not planner.is_turn(asdict(item), day.isoformat()):
                continue
            days = [monday + timedelta(days=one) for one in days_of(item.weekdays)]
            usual = monday + timedelta(days=item.usual)
            other = next((one for one in days if one != usual and changed.get((item.mark, one.isoformat()))), None)
            chosen = other or (usual if changed.get((item.mark, usual.isoformat()), True) else None)
            found.append(Either(item, days, chosen))
        return found

    def choose(self, item_id: int, day: date, happens: bool = True) -> list[str]:
        """In the week of `day`, it is on that day and not on the others. Without `happens`, on none of them."""
        one = next((one for one in self.either(day) if one.item.id == item_id), None)
        if not one or day not in one.days:
            raise ValidationError("Esse compromisso não cai nesse dia.")
        if happens and day == one.chosen:
            return []
        item = one.item
        changed = {other.day: other for other in self._items() if other.replaces == item.mark}
        for other in one.days:
            here, before = happens and other == day, changed.get(other.isoformat())
            if other.weekday() == item.usual and not here:
                self._keep_date(item, other, item.starts, item.starts)
            elif here and other.weekday() != item.usual:
                self._keep_date(item, other, item.starts, item.ends)
            elif before:
                self.study.delete("routine_items", before.id)
        told, free = [], next((other for other in one.days if other == one.chosen and other != day), None)
        for other in sorted(one.days, key=lambda other: other != day):
            if other >= local_today():
                told += self.refit(other, first=free)  # The study goes to the day that became free.
        return told

    def days_off(self, day: date) -> list[tuple[str, str]]:
        """The days off of a date, each one with what it takes the place of."""
        items = self._items()
        names = {item.mark: item.title for item in items}
        here = planner.on_day([asdict(item) for item in items], day.weekday(), day.isoformat())
        return [(item["title"], names.get(item["cancels"], "")) for item in here if item["starts"] == item["ends"]]

    def rhythm(self, item: RoutineItem) -> list[str]:
        """In words, what makes something of the routine not be on all its days, and what it does to them."""
        about = []
        if item.usual >= 0:
            about.append(f"em um só desses dias, quase sempre {DAY_NAMES[item.usual].lower()}")
        if item.every > 1 and item.since:
            about.append(f"a cada {item.every} semanas, contando da semana de {_day_of(item.since):%d/%m/%Y}")
        if item.cancels:
            other = next((one.title for one in self._items(weekly=True) if one.mark == item.cancels), "")
            about.append(f"no lugar de {other}")
        if item.closes:
            about.append("sem estudo depois")
        return about

    def special(self, day: date) -> list[str]:
        """What makes the week of a date different from the usual one."""
        return [
            item.title
            for item in self._items(weekly=True)
            if item.every > 1 and planner.is_turn(asdict(item), day.isoformat())
        ]

    def began_today(self) -> list[DayItem]:
        """What already began today and may have gone on for longer. First the most likely one: the last work or class."""
        now = local_now()
        minute = now.hour * 60 + now.minute
        found = [one for one in self.day_items(now.date()) if one.kind != "sleep" and 0 <= one.first <= minute]
        return sorted(found, key=lambda one: (not planner.is_heavy(one.kind), -one.last))

    def leave_late(self, item_id: int, at) -> list[str]:
        """Something of today went on until later. The studies in its way go to after it, or to another day."""
        part = next((one for one in self.began_today() if one.item.id == item_id), None)
        if not part:
            raise ValidationError("Esse compromisso não começou hoje.")
        base = next((other for other in self._items() if other.mark == part.item.replaces), part.item)
        starts, ends, usual = part.first % DAY, minutes_of(at), (base.ends - base.starts) % DAY
        if (ends - starts) % DAY <= usual:
            raise ValidationError(f"Escolha uma hora depois das {clock(starts + usual)}.")
        if part.item.day and not part.item.replaces:
            self.study.save("routine_items", part.item.id, ends=ends)
        else:
            self._keep_date(base, local_today(), starts, ends)
        return self.refit(local_today(), late=part.first)

    def add_date(self, title: str, day: date, starts, ends) -> list[str]:
        """Something that happens only once, such as a dentist."""
        values = {"kind": "other", "title": title, "weekdays": "", "starts": starts, "ends": ends, "ready": 0}
        clean = self._clean_item(values | {"going": 0, "coming": 0, "day": day.isoformat()})
        if clean["starts"] == clean["ends"]:
            raise ValidationError("O começo e o fim não podem ser iguais.")
        self.study.save("routine_items", None, **clean)
        return self.refit(day)

    def undo_date(self, item_id: int) -> list[str]:
        item = self.item(item_id)
        if not item.day:
            raise ValidationError("Esse compromisso é de toda semana.")
        self.study.delete("routine_items", item_id)
        return self.refit(date.fromisoformat(item.day))

    def day_items(self, day: date) -> list[DayItem]:
        """What the routine has on a date, in order, with what changed only on it."""
        items = self._items()
        by_mark = {item.mark: item for item in items}
        found = []
        for part in planner.spans([asdict(item) for item in items], planner.around(day.weekday(), _dates(day))):
            item = by_mark.get(part["mark"])
            if not item or part["end"] <= 0 or part["start"] >= DAY:
                continue
            found.append(
                DayItem(
                    item, item.title, item.kind, part["start"], part["end"], part["from"], part["to"], bool(item.day)
                )
            )
        return sorted(found, key=lambda one: (one.first, one.last))

    def called_off(self, day: date) -> list[RoutineItem]:
        """What the person took from this date."""
        return [item for item in self._items() if item.day == day.isoformat() and item.starts == item.ends]

    # Subjects

    def subjects(self, *, archived: bool = False) -> list[StudySubject]:
        found = [item for item in self.study.rows("study_subjects") if bool(item.archived_at) == archived]
        for item in found:
            item.focus = item.focus if item.focus in FOCUS else 2
            item.weekly_minutes = max(0, min(5000, item.weekly_minutes))
            item.minutes = max(10, min(240, item.minutes)) if item.minutes else 0
        return sorted(found, key=lambda item: (item.position, item.id))

    def subject(self, subject_id: int) -> StudySubject:
        found = next(iter(self.study.rows("study_subjects", "WHERE id = ?", subject_id)), None)
        if not found:
            raise NotFoundError("Essa matéria não existe mais.")
        return found

    def save_subject(self, values: dict, subject_id: int | None = None) -> str:
        self._keep_subject(values, subject_id)
        return self.rebuild()

    def save_subjects(self, subjects: list[dict]) -> str:
        """Each one is new, or changes the one with the same name."""
        for values in subjects:
            same = next((o for o in self.subjects() if fold(o.name) == fold(str(values.get("name", "")).strip())), None)
            self._keep_subject(values, same.id if same else None)
        return self.rebuild()

    def _keep_subject(self, values: dict, subject_id: int | None) -> int:
        everyone = self.study.rows("study_subjects")
        before = self.subject(subject_id) if subject_id else None
        name = _text(values.get("name", before.name if before else ""), "o nome da matéria")
        other = next((item for item in everyone if fold(item.name) == fold(name) and item.id != subject_id), None)
        if other and (before or not other.archived_at):
            raise ValidationError("Já existe uma matéria com esse nome.")
        before = before or other  # One that was put away comes back with its history.
        now = asdict(before) if before else {
            "color": COLORS[len(everyone) % len(COLORS)], "focus": 2, "weekly_minutes": 0, "minutes": 0,
            "weekdays": EVERY_DAY, "notebook_id": None, "deck_id": None, "position": len(everyone),
        }  # fmt: skip
        unknown = set(values) - set(now) - {"name"}
        if unknown:
            raise ValidationError(f"A matéria não tem o campo {', '.join(sorted(unknown))}.")
        now |= values
        focus = _number(now["focus"], "Foco", 0, 4)
        if focus not in FOCUS:
            raise ValidationError("O foco é 4 (foco), 2 (normal), 1 (só manter) ou 0 (pausada).")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(now["color"])):
            raise ValidationError("Escolha uma cor.")
        minutes = _number(now["minutes"], "Tempo de cada estudo", 0, 240)
        clean = {
            "name": name,
            "color": now["color"],
            "focus": focus,
            "weekly_minutes": _number(now["weekly_minutes"], "Tempo por semana", 0, 5000),
            "minutes": max(10, minutes) if minutes else 0,
            "weekdays": _weekdays(now["weekdays"]),
            "notebook_id": now["notebook_id"] or None,
            "deck_id": now["deck_id"] or None,
            "position": _number(now["position"], "Posição", 0, 10_000),
            "archived_at": None,
        }
        if not clean["weekdays"]:
            raise ValidationError("Escolha pelo menos um dia da semana.")
        if before:
            return self.study.save("study_subjects", before.id, **clean)
        # The same name gives the same mark on every device, and the streak of the subject is found by it.
        mark, taken, number = fold(name), {item.mark for item in everyone}, 2
        while mark in taken:
            mark, number = f"{fold(name)} {number}", number + 1
        return self.study.save("study_subjects", None, mark=mark, **clean)

    def remove_subject(self, subject_id: int) -> str:
        """Leaves the schedule, and keeps its history for if it comes back."""
        self.subject(subject_id)
        self.study.save("study_subjects", subject_id, archived_at=utc_now_iso())
        return self.rebuild()

    # The week

    def blocks(self) -> list[StudyBlock]:
        found = [item for item in self.study.rows("study_blocks", "WHERE gone = 0") if _is_block(item)]
        return sorted(found, key=lambda item: (item.weekday, item.start, item.mark))

    def block(self, block_id: int) -> StudyBlock:
        found = next((item for item in self.blocks() if item.id == block_id), None)
        if not found:
            raise NotFoundError("Esse horário não está mais no cronograma.")
        return found

    def week_blocks(self, day: date) -> list[StudyBlock]:
        """The studies of the week of a date. One with something of every so many weeks is planned apart."""
        items, blocks = self._items(weekly=True), self.blocks()
        if all(item.every <= 1 for item in items):
            return blocks
        subjects = self.subjects()
        marks = {item.id: item.mark for item in subjects}
        rows = [item for item in self.study.rows("study_blocks") if AUTO.fullmatch(item.mark)]
        monday = day - timedelta(days=day.weekday())
        plain = [asdict(item) for item in items]
        given = (
            asdict(self.routine()), plain, [asdict(item) for item in subjects],
            [asdict(item) | {"subject": marks.get(item.subject_id, "")} for item in blocks],
            max((int(item.mark[1:]) for item in rows), default=0),
            [(monday + timedelta(days=step)).isoformat() for step in range(7)],
        )  # fmt: skip
        key = repr(given)
        if key not in self._weeks:
            if len(self._weeks) > 12:
                self._weeks.clear()
            self._weeks[key] = planner.week_of(*given)
        if self._weeks[key] is None:
            return blocks
        ids, by_mark = {mark: subject_id for subject_id, mark in marks.items()}, {item.mark: item for item in blocks}
        changed = max(item.updated_at for item in items)
        found = []
        for block in self._weeks[key]:
            before = by_mark.get(block["mark"])
            values = {name: block[name] for name in ("weekday", "start", "minutes", "kind")}
            values["subject_id"] = before.subject_id if before and before.fixed else ids.get(block["subject"])
            if before:
                found.append(replace(before, **values, updated_at=max(before.updated_at, changed)))
            else:
                found.append(StudyBlock(id=None, mark=block["mark"], fixed=0, gone=0, created_at=changed, updated_at=changed, **values))
        return found

    def rebuild(self, *, everything: bool = False) -> str:
        """Makes the week again around what the person put by hand. With `everything`, not even that stays.

        Tells in one line how it ended.
        """
        subjects = self.subjects()
        marks = {item.id: item.mark for item in subjects}
        ids = {mark: subject_id for subject_id, mark in marks.items()}
        rows = [item for item in self.study.rows("study_blocks") if _is_block(item) or item.gone]
        kept, old, changes = [], [], []
        for item in rows:
            alive = not item.gone and (item.kind == "free" or item.subject_id in marks)
            if item.fixed and alive and not everything:
                kept.append(item)
            elif AUTO.fullmatch(item.mark):
                old.append(item if alive else replace(item, gone=1))
            elif not item.gone:
                changes.append((item.id, {"gone": 1}))
        plain = [asdict(item) | {"subject": marks.get(item.subject_id, "")} for item in old]
        week = planner.plan(
            asdict(self.routine()),
            [asdict(item) for item in self._items(weekly=True)],
            [asdict(item) for item in subjects],
            [asdict(item) | {"subject": marks.get(item.subject_id, "")} for item in kept],
        )
        last = max((int(item.mark[1:]) for item in rows if AUTO.fullmatch(item.mark)), default=0)
        by_mark = {item.mark: item for item in rows}
        used = set()
        for block in planner.settle(plain, week, last):
            used.add(block["mark"])
            values = {name: block[name] for name in ("weekday", "start", "minutes", "kind")}
            values |= {"subject_id": ids[block["subject"]], "fixed": 0, "gone": 0}
            before = by_mark.get(block["mark"])
            if not before:
                changes.append((None, {"mark": block["mark"], **values}))
            elif any(getattr(before, name) != value for name, value in values.items()):
                changes.append((before.id, values))
        changes += [
            (item.id, {"gone": 1, "fixed": 0}) for item in old if item.mark not in used and not by_mark[item.mark].gone
        ]
        self.study.save_all("study_blocks", changes)
        self.sync_rules()
        self.refresh()
        return self.summary()

    def save_block(self, values: dict, block_id: int | None = None) -> str:
        """Puts or changes a study of every week by hand. It stays where it was put when the week is made again."""
        before = self.block(block_id) if block_id else None
        now = asdict(before) if before else {"kind": "study", "minutes": self.routine().block_minutes}
        now |= values
        if now["kind"] not in ("study", "cards"):
            now["kind"] = "study"
        subject = self.subject(now.get("subject_id") or 0)
        start = minutes_of(now.get("start"))
        clean = {
            "weekday": _number(now.get("weekday"), "Dia da semana", 0, 6),
            "start": start,
            "minutes": _fits(start, _number(now["minutes"], "Duração", 5, 720)),
            "subject_id": subject.id,
            "kind": now["kind"],
            "fixed": 1,
        }
        for other in self.blocks():
            if (
                other.id != block_id
                and other.fixed
                and other.kind != "free"
                and other.weekday == clean["weekday"]
                and other.start < start + clean["minutes"]
                and start < other.start + other.minutes
            ):
                raise ValidationError(f"Já tem um estudo posto por você às {clock(other.start)} nesse dia.")
        if before:
            self.study.save("study_blocks", before.id, **clean)
        else:
            self.study.save("study_blocks", None, mark=f"m{uuid4().hex}", **clean)
        return self.rebuild()

    def free_block(self, block_id: int) -> str:
        """Takes a study from the week. Its time stays free, so the next week does not fill it again."""
        before = self.block(block_id)
        if AUTO.fullmatch(before.mark):
            self.study.save("study_blocks", block_id, kind="free", fixed=1)
        else:
            self.study.save("study_blocks", block_id, gone=1)
        return self.rebuild()

    def release_block(self, block_id: int) -> str:
        """The schedule may move it again."""
        before = self.block(block_id)
        self.study.save("study_blocks", block_id, **({"fixed": 0} if AUTO.fullmatch(before.mark) else {"gone": 1}))
        return self.rebuild()

    def balance(self) -> list[tuple[StudySubject, int, int]]:
        """Each subject with its minutes and its studies in a week."""
        blocks = [item for item in self.blocks() if item.kind == "study"]
        found = []
        for subject in self.subjects():
            mine = [item.minutes for item in blocks if item.subject_id == subject.id]
            found.append((subject, sum(mine), len(mine)))
        return found

    def summary(self) -> str:
        balance = self.balance()
        if not balance:
            return "Falta dizer o que você estuda."
        total = sum(minutes for _subject, minutes, _count in balance)
        if not total:
            return "Não sobrou tempo para estudar com essa rotina. Diminua o tempo livre guardado ou o tempo de cada estudo."
        out = [subject.name for subject, minutes, _count in balance if subject.focus and not minutes]
        text = f"A semana ficou com {duration(total)} de estudo."
        return f"{text} Não coube: {', '.join(out)}." if out else text

    def crossing(self, day: date, start: int, minutes: int, but: str = "") -> list[str]:
        """What is already at that time. It is only a warning: the person decides."""
        marks = {item.mark for item in self.agenda(day) if item.mark != but}
        return self._crossing_items(day, start, minutes) + self._crossing_studies(day, start, minutes, marks)

    def _crossing_items(self, day: date, start: int, minutes: int) -> list[str]:
        return [
            f"{one.title} ({clock(one.first)} às {clock(one.last)})"
            for one in self.day_items(day)
            if one.start < start + minutes and start < one.end
        ]

    def _crossing_studies(self, day: date, start: int, minutes: int, marks: set[str]) -> list[str]:
        return [
            f"{self.title_of(item)} ({clock(item.start)})"
            for item in self.agenda(day)
            if item.mark in marks and _open(item) and item.start < start + minutes and start < item.start + item.minutes
        ]

    # The days

    def agenda(self, day: date, now: datetime | None = None) -> list[StudySession]:
        """The studies of a date, in order. The ones that nobody touched yet are made on the fly, without an id."""
        return self._agenda(day, now or local_now(), self._sessions(), self.week_blocks(day))

    def _sessions(self) -> list[StudySession]:
        found = []
        for item in self.study.rows("study_sessions"):
            if _day_of(item.day) and _day_of(item.planned_day):
                item.start = max(0, min(DAY - 5, item.start))
                item.minutes = max(0, min(DAY, item.minutes))
                found.append(item)
        return found

    def _agenda(self, day, now, sessions, blocks) -> list[StudySession]:
        text = day.isoformat()
        found = [item for item in sessions if item.day == text and not item.gone]
        if day >= now.date() and not self.paused(day):
            known = {item.mark for item in sessions if not item.gone}
            found += [item for item in self._planned(day, now, sessions, blocks) if item.mark not in known]
        return sorted(found, key=lambda item: (item.start, item.mark))

    def _planned(self, day, now, sessions, blocks) -> list[StudySession]:
        """The blocks of a date. One made today for a time that already passed waits for the next week."""
        text = day.isoformat()
        mine = [item for item in blocks if item.weekday == day.weekday() and item.kind != "free"]
        marks = {f"{item.mark}|{text}" for item in mine}
        # After the week is made again, what was already studied today takes the place of one of the new ones.
        spare = [
            (item.subject_id, item.kind)
            for item in sessions
            if item.planned_day == text and not item.gone and item.mark not in marks and AUTO.match(item.mark)
            and (item.moved or not _open(item))
        ]
        known = {item.mark for item in sessions if not item.gone}
        found = []
        for block in mine:
            mark = f"{block.mark}|{text}"
            if mark not in known:
                minute = now.hour * 60 + now.minute
                fresh = local_day(block.updated_at) == now.date()
                if day == now.date() and fresh and block.start + block.minutes <= minute:
                    continue
                if (block.subject_id, block.kind) in spare:
                    spare.remove((block.subject_id, block.kind))
                    continue
            found.append(
                StudySession(
                    None, mark, block.subject_id, None, block.kind, "", text, text, block.start, block.minutes
                )
            )
        return found

    def title_of(self, session: StudySession) -> str:
        if session.title:
            return session.title
        if session.kind == "gym":
            return "Treino"
        subject = next((s for s in self.study.rows("study_subjects", "WHERE id = ?", session.subject_id or 0)), None)
        name = subject.name if subject else "a matéria"
        return f"Revisar cartões de {name}" if session.kind == "cards" else f"Estudar {name}"

    def refresh(self, now: datetime | None = None) -> bool:
        """Puts the tasks and the schedule in agreement. Called often, and most times there is nothing to do.

        True when a task or a session changed.
        """
        now = now or local_now()
        changed = self._follow_tasks(now)
        sessions = self._sessions()
        today = now.date()
        weeks = {day: self.week_blocks(day) for day in (today, today + timedelta(days=7))}
        by_mark = {item.mark: item for item in sessions}
        planned = {}
        routine = self.routine()
        ahead = routine.days_ahead if routine.make_tasks else 0
        for step in range(8):
            day = today + timedelta(days=step)
            if not self.paused(day):
                blocks = weeks[today if day - timedelta(days=day.weekday()) <= today else today + timedelta(days=7)]
                planned |= {item.mark: item for item in self._planned(day, now, sessions, blocks)}
        # What nobody touched follows the week.
        for item in sessions:
            if item.gone or not AUTO.match(item.mark) and not item.mark.startswith("m"):
                continue
            if not today <= _day_of(item.planned_day) <= today + timedelta(days=7) or not _open(item) or item.moved:
                continue
            wanted = planned.get(item.mark)
            if wanted is None:
                changed = self._put_away(item) or changed
            elif any(getattr(item, name) != getattr(wanted, name) for name in ("subject_id", "kind", "start", "minutes")):
                self._follow_week(item, wanted)
                changed = True
        if routine.make_tasks:
            last = (today + timedelta(days=ahead)).isoformat()
            for mark, wanted in planned.items():
                if wanted.kind == "study" and wanted.day <= last:
                    changed = self._make(wanted, by_mark.get(mark)) or changed
        return changed

    def _make(self, wanted: StudySession, before: StudySession | None) -> bool:
        """The task of a study. Only the one that managed to write the session makes it."""
        if before and not before.gone:
            if before.tasked or not _open(before):
                return False
            self.study.save("study_sessions", before.id, tasked=1)
            session = replace(before, tasked=1)
        else:
            values = {
                name: getattr(wanted, name) for name in ("subject_id", "kind", "planned_day", "day", "start", "minutes")
            }
            values |= {"tasked": 1, "moved": 0, "gone": 0}
            if before:
                self.study.save("study_sessions", before.id, **values, skipped_at=None)
                session = replace(wanted, id=before.id)
            else:
                session_id = self.study.save("study_sessions", None, mark=wanted.mark, **values)
                if not session_id:
                    return False
                session = replace(wanted, id=session_id)
        self._create_task(session)
        return True

    def _create_task(self, session: StudySession) -> int:
        category = next((c.id for c in self.tasks.categories.list_all() if c.name == CATEGORY), None)
        task = self.tasks.create_task(
            {"title": self.title_of(session), "category_id": category, "icon_name": "book"} | _times(session)
        )
        self.study.save("study_sessions", session.id, task_id=task.id, tasked=1)
        return task.id

    def _follow_week(self, session: StudySession, wanted: StudySession) -> None:
        title = self.title_of(session)
        changes = {name: getattr(wanted, name) for name in ("subject_id", "kind", "start", "minutes")}
        self.study.save("study_sessions", session.id, **changes)
        task = self._task(session)
        if task and not task.deleted_at:
            moved = replace(session, **changes)
            named = {"title": self.title_of(moved)} if task.title == title else {}  # A name given by the person stays.
            self.tasks.update_task(task.id, _times(moved) | named)

    def _put_away(self, session: StudySession) -> bool:
        """The week changed. A task in which the person wrote something is theirs now, and stays."""
        task = self._task(session)
        if task and not task.deleted_at:
            mine = task.title == self.title_of(session) and not (task.notes or task.description or task.subtask_count)
            if not mine or task.actual_minutes or task.status != "todo":
                return False
            self.tasks.permanently_delete_task(task.id)
        self.study.save("study_sessions", session.id, gone=1, tasked=0, task_id=None)
        return True

    def task_ids(self) -> set[int]:
        return {item.task_id for item in self.study.rows("study_sessions", "WHERE task_id IS NOT NULL")}

    def _task(self, session: StudySession) -> Task | None:
        return self.tasks.tasks.get(session.task_id) if session.task_id else None

    def _follow_tasks(self, now: datetime) -> bool:
        """What the person did in the task, in any page or device, is also of the schedule."""
        changed = False
        for session in self._sessions():
            if session.gone or not session.task_id:
                continue
            if _day_of(session.day) < now.date() - timedelta(days=30):
                continue
            task = self._task(session)
            if not task:
                continue
            values: dict = {}
            if task.status == "done":
                if not session.done_at:
                    values = {
                        "done_at": task.completed_at or utc_now_iso(),
                        "done_minutes": session.minutes,
                        "skipped_at": None,
                    }
            elif session.done_at:
                values = {"done_at": None, "done_minutes": 0}
            elif task.deleted_at:
                if not session.skipped_at:
                    values = {"skipped_at": task.deleted_at}
            else:
                values = self._moved_in_task(session, task)
                wait = 1 if task.status == "todo" else 2
                limit = datetime.combine(_day_of(session.day) + timedelta(days=wait), time(LATE_HOURS)).astimezone()
                if not values and task.status != "archived" and now >= limit:
                    self.tasks.archive_task(task.id)  # Studies that passed do not pile up as late tasks.
                    changed = True
                elif session.skipped_at and task.status in ("todo", "in_progress"):
                    values = {"skipped_at": None}
                elif task.status == "archived" and _day_of(session.day) >= now.date() and not session.skipped_at:
                    values = {"skipped_at": utc_now_iso()}
            if values:
                self.study.save("study_sessions", session.id, **values)
                changed = True
        return changed

    def _moved_in_task(self, session: StudySession, task: Task) -> dict:
        """A task dragged to another day in the calendar moves its study."""
        due = to_local(task.due_datetime or task.end_datetime)
        if not due or task.status == "archived":
            return {}
        begin = to_local(task.start_datetime)
        start = session.start
        if not is_whole_day(due):
            start = max(0, due.hour * 60 + due.minute - session.minutes)
        elif begin and begin.date() == due.date():
            start = begin.hour * 60 + begin.minute
        if (due.date().isoformat(), start) == (session.day, session.start) and is_whole_day(due):
            return {}
        moved = replace(session, day=due.date().isoformat(), start=min(start, DAY - 5))
        moved.minutes = min(moved.minutes, DAY - moved.start)
        self.tasks.update_task(task.id, _times(moved))
        return {"day": moved.day, "start": moved.start, "minutes": moved.minutes, "moved": 1}

    # What the person does with a study

    def find(self, mark: str) -> StudySession:
        """The session of a mark, even when it only exists in the plan."""
        found = next((item for item in self._sessions() if item.mark == mark and not item.gone), None)
        if found:
            return found
        day = _day_of(mark.rpartition("|")[2])
        found = next((item for item in self.agenda(day) if item.mark == mark), None) if day else None
        if not found:
            raise NotFoundError("Esse estudo não está mais no cronograma.")
        return found

    def _write(self, session: StudySession, **changes) -> StudySession:
        if session.id is None:
            values = asdict(session)
            for name in ("id", "created_at", "updated_at"):
                values.pop(name)
            before = next(iter(self.study.rows("study_sessions", "WHERE mark = ?", session.mark)), None)
            row_id = self.study.save("study_sessions", before.id if before else None, **values | changes)
            if not row_id:
                raise ValidationError("Esse estudo acabou de mudar em outro lugar. Tente de novo.")
            return replace(session, id=row_id, **changes)
        self.study.save("study_sessions", session.id, **changes)
        return replace(session, **changes)

    def move(self, mark: str, day: date, start=None, minutes=None) -> list[str]:
        """Takes a study to another time, only this once. Without a time, it goes to the first place that fits.

        Tells what else had to move.
        """
        session = self.find(mark)
        if session.done_at:
            raise ValidationError("Esse estudo já foi feito.")
        if day < local_today():
            raise ValidationError("Escolha um dia de hoje em diante.")
        size = session.minutes if minutes is None else _number(minutes, "Duração", 5, 720)
        if start is None:
            spot = self._place(day, size, but=mark)
            if not spot:
                raise ValidationError(f"Não há lugar livre {format_day(day)}. Escolha um horário ou outro dia.")
            start, size = spot
        else:
            start = minutes_of(start)
            size = _fits(start, size)
        moved = self._shift(session, day, start, size)
        return self.refit(day, keep=moved.mark)

    def delay(self, mark: str, minutes: int) -> list[str]:
        """Later on the same day, or earlier with a negative number. What comes after gives way."""
        session = self.find(mark)
        return self.move(mark, _day_of(session.day), session.start + _number(minutes, "Atraso", -720, 720))

    def _shift(self, session: StudySession, day: date, start: int, minutes: int) -> StudySession:
        moved = self._write(session, day=day.isoformat(), start=start, minutes=minutes, skipped_at=None, moved=1)
        task = self._task(moved)
        if task and not task.deleted_at:
            if task.status == "archived":
                self.tasks.reopen_task(task.id)
            self.tasks.update_task(task.id, _times(moved))
        return moved

    def _place(self, day: date, minutes: int, *, but: str = "") -> list[int] | None:
        now, routine = local_now(), self.routine()
        after = now.hour * 60 + now.minute if day == now.date() else 0
        windows, close = self._windows(day), self._windows(day, margin=False)
        for item in self.agenda(day):
            if item.mark != but and _open(item):
                taken = (item.start - routine.break_minutes, item.start + item.minutes + routine.break_minutes)
                windows, close = planner.subtract(windows, *taken), planner.subtract(close, *taken)
        return planner.find_place(windows, close, minutes, min(planner.SHORTEST, minutes), routine.best_time, after)

    def _windows(self, day: date, *, margin: bool = True) -> list[list[int]]:
        return planner.date_windows([asdict(item) for item in self._items()], day.weekday(), _dates(day), margin)

    def refit(self, day: date, *, keep: str = "", late: int | None = None, first: date | None = None, held=()) -> list[str]:
        """After something changed on a date, each study that lost its place finds another. Tells what moved.

        `keep` was put there by the person, so it stays even over something else, and so do the ones in `held`. With `late`, something that began at
        that minute took longer, so a study after it did not begin, whatever the clock says. `first`
        is the first date where a study without a place looks for one.
        """
        now = local_now()
        minute = now.hour * 60 + now.minute if day == now.date() else -1  # What already began stays.
        windows = self._windows(day, margin=False)
        roomy, close, pause = self._windows(day), windows, self.routine().break_minutes
        waiting, told = [], []
        items = [item for item in self.agenda(day) if _open(item) and item.kind == "study"]
        # In the order of the day, so that each one gives way to the one before it.
        for item in sorted(items, key=lambda one: (one.mark != keep, one.mark not in held, one.start)):
            start, minutes = item.start, item.minutes
            inside = any(first <= start and start + minutes <= last for first, last in windows)
            began = start <= minute and (late is None or start < late)
            if not (item.mark == keep or item.mark in held or inside or began):
                spot = planner.find_place(roomy, close, minutes, min(planner.SHORTEST, minutes), "any", max(start, minute))
                if not spot:
                    waiting.append(item)
                    continue
                start, minutes = spot
                self._shift(item, day, start, minutes)
                told.append(f"{self.title_of(item)} foi para {clock(start)}")
            windows = planner.subtract(windows, start, start + minutes)
            roomy = planner.subtract(roomy, start - pause, start + minutes + pause)
            close = planner.subtract(close, start - pause, start + minutes + pause)
        for item in waiting:
            nearby = [day + timedelta(days=step) for step in range(AHEAD + 1)]
            for other in [first, *nearby] if first and first >= now.date() else nearby:
                if self.paused(other) or (other != day and other.weekday() in days_of(self.routine().rest_days)):
                    continue
                spot = self._place(other, item.minutes, but=item.mark)
                if spot:
                    self._shift(item, other, *spot)
                    when = "" if other == day else f"{format_day(other)}, "
                    told.append(f"{self.title_of(item)} foi para {when}{clock(spot[0])}")
                    break
            else:
                told.append(f"{self.title_of(item)} ficou sem lugar nos próximos dias")
        self.refresh()
        return told

    def finish(self, mark: str, minutes: int | None = None) -> StudySession:
        session = self.find(mark)
        size = session.minutes if minutes is None else _number(minutes, "Tempo estudado", 1, 1440)
        day = _day_of(session.day)
        if day > local_today():
            session = self._write(session, day=local_today().isoformat(), moved=1)
            day = local_today()
        # One of the past counts on its own day: the person is only telling it later.
        ended = datetime.combine(day, time()).astimezone() + timedelta(minutes=min(session.start + size, DAY - 1))
        moment = utc_now_iso() if day == local_today() else ended.isoformat(timespec="seconds")
        session = self._write(session, done_at=moment, done_minutes=size, skipped_at=None)
        task = self._task(session)
        if task and not task.deleted_at:
            self.tasks.complete_task(task.id)
        return session

    def task_for(self, mark: str) -> int:
        """The task of a study, for the focus. It is made now when the schedule does not make tasks by itself."""
        session = self.find(mark)
        task = self._task(session)
        if task and not task.deleted_at:
            return task.id
        return self._create_task(self._write(session, tasked=1) if session.id is None else session)

    def reopen(self, mark: str) -> None:
        """Not done after all, or not skipped."""
        session = self.find(mark)
        if session.mark.startswith(("x", "gym|")):
            self.study.save("study_sessions", session.id, gone=1, done_at=None, done_minutes=0)
            return
        session = self._write(session, done_at=None, done_minutes=0, skipped_at=None)
        if task := self._task(session):
            if task.deleted_at:
                self.tasks.restore_task(task.id)
            self.tasks.reopen_task(task.id)

    def skip(self, mark: str) -> None:
        session = self.find(mark)
        if session.done_at:
            raise ValidationError("Esse estudo já foi feito.")
        session = self._write(session, skipped_at=utc_now_iso())
        task = self._task(session)
        if task and not task.deleted_at:
            self.tasks.archive_task(task.id)

    def record(self, subject_id: int, minutes: int, day: date | None = None) -> None:
        """Something studied out of the plan."""
        day = day or local_today()
        self._past(day)
        subject = self.subject(subject_id)
        self._record(f"x{uuid4().hex}|{day.isoformat()}", "study", day, _number(minutes, "Tempo estudado", 1, 1440), subject.id)

    def record_gym(self, day: date | None = None) -> None:
        """Trained, for who does not write each set in the gym page."""
        day = day or local_today()
        self._past(day)
        self._record(f"gym|{day.isoformat()}", "gym", day, 60, None)

    def _past(self, day: date) -> None:
        if not local_today() - timedelta(days=366) <= day <= local_today():
            raise ValidationError("Escolha um dia de hoje para trás.")

    def _record(self, mark: str, kind: str, day: date, minutes: int, subject_id: int | None) -> None:
        now = local_now()
        start = max(0, now.hour * 60 + now.minute - minutes) if day == now.date() else 12 * 60
        moment = datetime.combine(day, time(hour=12)).astimezone() if day != now.date() else now
        self._write(
            StudySession(None, mark, subject_id, None, kind, "", day.isoformat(), day.isoformat(), start, minutes),
            done_at=moment.isoformat(timespec="seconds"),
            done_minutes=minutes,
        )

    # Free time

    def free_slots(self, day: date) -> list[FreeSlot]:
        """The free times of a date, without the routine, the studies and the tasks that have a time.

        Empty until the person tells the routine: before it, nobody knows what is free.
        """
        if not self.items():
            return []
        windows = self._windows(day)
        light = []
        minutes = self.routine().light_minutes
        for one in self.day_items(day):
            if one.item and planner.KINDS.get(one.kind, {}).get("light") and one.last - one.first >= minutes + 10:
                start = one.first + (one.last - one.first - minutes) // 10 * 5
                if start >= 0 and start + minutes <= DAY:
                    light.append((start, start + minutes, one.title))
        taken = [(item.start, item.start + item.minutes) for item in self.agenda(day) if _open(item)]
        for task in self.tasks.list_tasks():
            begin = to_local(task.start_datetime)
            if task.status in ("done", "archived") or not begin or begin.date() != day:
                continue
            first = begin.hour * 60 + begin.minute
            finish = to_local(task.end_datetime or task.due_datetime)
            if finish and finish.date() == day and finish > begin and not is_whole_day(finish):
                taken.append((first, finish.hour * 60 + finish.minute))
            else:
                taken.append((first, first + (task.estimated_minutes or 30)))
        for first, last in taken:
            windows = planner.subtract(windows, first, last)
            light = [item for item in light if last <= item[0] or first >= item[1]]
        midnight = datetime.combine(day, time())
        now = local_now()
        found = [(first, last, "Livre", False) for first, last in windows if last - first >= LEAST_SLOT]
        found += [(first, last, title, True) for first, last, title in light]
        slots = []
        for first, last, title, quick in sorted(found):
            start = (midnight + timedelta(minutes=first)).astimezone()
            end = (midnight + timedelta(minutes=last)).astimezone()
            if end > now:
                slots.append(FreeSlot(start, end, title, quick))
        return slots

    def reminders(self, before: datetime, now: datetime) -> list[tuple[str, str]]:
        """What to tell the person of what began after `before`, as title and text. At night, also the fire."""
        found = []
        for item in self.agenda(now.date(), now):
            begins = datetime.combine(now.date(), time()).astimezone() + timedelta(minutes=item.start)
            if _open(item) and before < begins <= now:
                found.append((self.title_of(item), f"Agora, por {duration(item.minutes)}."))
        warn = datetime.combine(now.date(), time(REMIND_AT)).astimezone()
        if before < warn <= now and (fire := self.fire_reminder(now.date())):
            found.append(fire)
        return found

    def fire_reminder(self, day: date) -> tuple[str, str] | None:
        """What to say at night of the longest streak that still waits for this day."""
        waiting = [item for item in self.streaks(day) if item.today == "due" and item.count > 1]
        if not waiting:
            return None
        best = max(waiting, key=lambda item: item.count)
        return f"{best.title}: {best.count} dias seguidos", "Falta o de hoje para o foguinho não apagar."

    # Holidays and illness

    def pauses(self) -> list[StudyPause]:
        return [
            item
            for item in self.study.rows("study_pauses", "ORDER BY first_day")
            if _day_of(item.first_day) and _day_of(item.last_day)
        ]

    def paused(self, day: date) -> bool:
        return any(item.first_day <= day.isoformat() <= item.last_day for item in self.pauses())

    def add_pause(self, first: date, last: date, reason: str = "") -> None:
        if last < first or (last - first).days > 366:
            raise ValidationError("O último dia precisa vir depois do primeiro.")
        reason = _text(reason, "o motivo") if str(reason).strip() else ""
        self.study.save(
            "study_pauses", None, mark=uuid4().hex, first_day=first.isoformat(), last_day=last.isoformat(), reason=reason
        )
        self.refresh()

    def remove_pause(self, pause_id: int) -> None:
        self.study.delete("study_pauses", pause_id)
        self.refresh()

    # Streaks

    def rules(self, key: str = "") -> list[StreakRule]:
        found = [item for item in self.study.rows("streak_rules", "ORDER BY since, id") if _day_of(item.since)]
        return [item for item in found if not key or item.streak == key]

    def _wanted_days(self, day: date) -> dict[str, str]:
        """The days that each streak asks for in the week of a date, from the schedule."""
        blocks = [item for item in self.week_blocks(day) if item.kind == "study"]
        found = {"study": _weekdays({item.weekday for item in blocks})}
        for subject in self.subjects():
            days = {item.weekday for item in blocks if item.subject_id == subject.id}
            found[f"subject:{subject.mark}"] = _weekdays(days)
        items, monday = [asdict(item) for item in self._items(weekly=True)], day - timedelta(days=day.weekday())
        dates = [(monday + timedelta(days=step)).isoformat() for step in range(7)]
        days = {day for item in planner.in_week(items, dates) if item["kind"] == "gym" for day in days_of(item["weekdays"])}
        if not any(item["kind"] == "gym" for item in items):
            days = {day for workout in self.gym.workouts() for day in workout.days}
        found["gym"] = _weekdays(days)
        return found

    def sync_rules(self, today: date | None = None) -> None:
        """The streaks follow the schedule from today on. What already happened keeps the rule it had."""
        today = today or local_today()
        for day in [*self._turns(today), today]:
            rules = self.rules()
            for key, days in self._wanted_days(day).items():
                mine = [item for item in rules if item.streak == key]
                last = mine[-1] if mine else None
                if day < today and (not last or last.since >= day.isoformat()):
                    continue
                if (last is None and days) or (last and last.follows and last.weekdays != days):
                    self._put_rule(key, mine, day, weekdays=days)

    def _turns(self, today: date) -> list[date]:
        """The Mondays when a week of another kind began and nobody opened Taskfy, if the schedule did not change since."""
        items = self._items(weekly=True)
        if all(item.every <= 1 for item in items):
            return []
        changed = max(local_day(item.updated_at) for item in [*items, *self.blocks()])
        monday = today - timedelta(days=today.weekday())
        return [day for day in (monday - timedelta(days=7), monday) if changed < day < today]

    def _put_rule(self, key: str, rules: list[StreakRule], today: date, **changes) -> None:
        last = rules[-1] if rules else None
        now = {name: getattr(last, name) for name in ("weekdays", "follows", "grace", "minutes", "makeup", "active")} if last else {
            "weekdays": self._wanted_days(today).get(key, ""), "follows": 1, "grace": 1, "minutes": 0, "makeup": 1, "active": 1,
        }  # fmt: skip
        now |= changes
        since = today
        before = next((item for item in reversed(rules) if item.since < today.isoformat()), None)
        if before and today.weekday() in set(days_of(now["weekdays"])) - set(days_of(before.weekdays)):
            since += timedelta(days=1)  # A day that was free does not start to be asked for in the middle of it.
        text = since.isoformat()
        rows = [(item.id, now) for item in rules if item.since >= text]
        if not any(item.since == text for item in rules):
            rows.append((None, {"mark": f"{key}|{text}", "streak": key, "since": text, **now}))
        self.study.save_all("streak_rules", rows)

    def set_streak(self, key: str, **changes) -> None:
        """`weekdays` chosen by hand stop following the schedule, and `follows=True` goes back to it."""
        if key not in ("study", "gym") and key not in {f"subject:{item.mark}" for item in self.subjects()}:
            raise NotFoundError("Essa sequência não existe.")
        clean = {}
        if changes.get("weekdays") is not None:
            clean = {"weekdays": _weekdays(changes["weekdays"]), "follows": 0}
            if not clean["weekdays"]:
                raise ValidationError("Escolha pelo menos um dia da semana.")
        if changes.get("follows"):
            clean = {"weekdays": self._wanted_days(local_today()).get(key, ""), "follows": 1}
        if changes.get("grace") is not None:
            clean["grace"] = _number(changes["grace"], "Faltas perdoadas por semana", 0, 6)
        if changes.get("minutes") is not None:
            clean["minutes"] = _number(changes["minutes"], "Mínimo por dia", 0, 600)
        for name in ("makeup", "active"):
            if changes.get(name) is not None:
                clean[name] = int(bool(changes[name]))
        self._put_rule(key, self.rules(key), local_today(), **clean)

    def activity(self) -> dict[str, dict[str, int]]:
        """The minutes of each day by streak. A day with anything has at least one."""
        sessions = [item for item in self._sessions() if not item.gone]
        marks = {item.id: f"subject:{item.mark}" for item in self.study.rows("study_subjects")}
        decks, books = {}, {}
        for item in self.subjects():
            decks.setdefault(item.deck_id, marks[item.id])
            books.setdefault(item.notebook_id, marks[item.id])
        by_task = {item.task_id: item for item in sessions if item.task_id}
        # Told by the person, measured by the focus, cards told and cards reviewed.
        parts: dict[tuple[str, str], list[int]] = {}

        def add(key: str, day: str, place: int, seconds: int) -> None:
            parts.setdefault((key, day), [0, 0, 0, 0])[place] += seconds

        gym = {day: 1 for day in self.study.gym_days()}
        for item in sessions:
            if item.done_at and (day := local_day(item.done_at)):
                seconds = max(1, item.done_minutes) * 60
                if item.kind == "gym":
                    gym[day.isoformat()] = max(1, item.done_minutes)
                else:
                    add(marks.get(item.subject_id, ""), day.isoformat(), 2 if item.kind == "cards" else 0, seconds)
        for day, task_id, category, seconds in self.study.focus():
            session = by_task.get(task_id)
            if seconds >= LEAST_FOCUS and (session or category == CATEGORY):
                add(marks.get(session.subject_id, "") if session else "", day, 1, seconds)
        for day, deck, count in self.study.reviews():
            add(decks.get(deck, ""), day, 3, count * CARD_SECONDS)
        if studied := getattr(self.notebooks, "study_days", None):
            for notebook in self.notebooks.list_notebooks():
                for day in studied(notebook.id):
                    add(books.get(notebook.id, ""), day.isoformat(), 0, 0)
        found: dict[str, dict[str, int]] = {"study": {}, "gym": gym}
        for (key, day), (told, focus, cards, reviewed) in parts.items():
            minutes = max(1, (max(told, focus) + max(cards, reviewed)) // 60)
            found["study"][day] = found["study"].get(day, 0) + minutes
            if key:
                found.setdefault(key, {})[day] = minutes
        return found

    def gym_rows(self) -> list[dict]:
        """The dates of the gym that are different, for the planner."""
        return [
            {"day": item.day, "workout": item.workout_id, "rest": item.rest, "makes_up": item.makes_up, "dismissed": item.dismissed}
            for item in self.gym.gym.days()
            if _day_of(item.day) and (not item.makes_up or _day_of(item.makes_up))
        ]

    def open_workouts(self, today: date | None = None) -> list[tuple[date, int]]:
        """The workouts that lost their day and were neither made up for nor let go, each with the date it was of."""
        today = today or local_today()
        self.sync_rules(today)
        workouts = self.gym.workouts()
        usual = {str(day): next((item.id for item in workouts if day in item.days), None) for day in range(7)}
        since = {item.id: str(local_day(item.created_at)) for item in workouts}
        trained = {day: [] for day in self.activity()["gym"]}
        for item in self.gym.gym.sets_since((today - timedelta(days=30)).isoformat()):
            if item.workout_id:
                trained.setdefault(str(local_day(item.done_at)), []).append(item.workout_id)
        monday = today - timedelta(days=today.weekday())
        off = [day.isoformat() for step in range(-14, 21) if self.paused(day := monday + timedelta(days=step))]
        rules = self.rules("gym")
        follows = rules and rules[-1].follows and not any(item.kind == "gym" for item in self._items(weekly=True))
        found = planner.open_workouts(
            today.isoformat(), usual, since, self.gym_rows(), trained, off, [asdict(item) for item in rules] if follows else []
        )
        return [(date.fromisoformat(day), workout) for day, workout in found]

    def streaks(self, today: date | None = None, *, hidden: bool = False) -> list[Streak]:
        """The general one, one for each subject and the gym, in this order. Only the ones that are on."""
        today = today or local_today()
        self.sync_rules(today)
        rules, activity = self.rules(), self.activity()
        sessions = [item for item in self._sessions() if not item.gone and item.kind == "study"]
        subjects = self.subjects()
        wanted = [("study", "Estudo", "", None)]
        wanted += [(f"subject:{item.mark}", item.name, item.color, item.id) for item in subjects]
        wanted.append(("gym", "Academia", "", None))
        pauses = self.pauses()
        found = []
        for key, title, color, subject_id in wanted:
            mine = [item for item in rules if item.streak == key]
            if not mine or (not mine[-1].active and not hidden):
                continue
            first = max(_day_of(mine[0].since), today - timedelta(days=OLDEST))
            calendar = [_calendar_day(first + timedelta(days=step)) for step in range(max(0, (today - first).days) + 1)]
            days = activity.get(key, {})
            done = [
                day["date"]
                for day in calendar
                if days.get(day["date"], 0) >= max(1, _rule_of(mine, day["date"]).minutes)
            ]
            excused, extra = [], []
            for item in sessions if key != "gym" else []:
                if subject_id and item.subject_id != subject_id:
                    continue
                if item.day != item.planned_day:
                    excused.append(item.planned_day)
                    extra.append(item.day)
                elif item.done_at and str(local_day(item.done_at)) != item.day:
                    excused.append(item.day)  # Done later, and it counts there.
            waived, reserved = [], 0
            if key == "gym":
                excused, extra, waived = planner.gym_moves([asdict(item) for item in mine], self.gym_rows())
                sunday = (today + timedelta(days=6 - today.weekday())).isoformat()
                reserved = sum(today.isoformat() < day <= sunday for day in extra)
            off = {day["date"] for day in calendar for p in pauses if p.first_day <= day["date"] <= p.last_day}
            result = planner.streak(
                [asdict(item) | ({} if key == "gym" else {"makeup": 0}) for item in mine], done, [*excused, *off], [day for day in extra if day not in off], calendar, waived, reserved
            )
            found.append(Streak(key, title, color, rule=mine[-1], **result))
        return found


def minutes_of(value: object) -> int:
    """From 07:30, 7h30, 7h or the minutes of the day."""
    if isinstance(value, time):
        return value.hour * 60 + value.minute
    if isinstance(value, int) and not isinstance(value, bool):
        if 0 <= value < DAY:
            return value
    elif match := re.fullmatch(r"\s*(\d{1,2})\s*(?:[:hH]\s*(\d{2})?)?\s*", str(value or "")):
        hour, minute = int(match[1]), int(match[2] or 0)
        if hour < 24 and minute < 60:
            return hour * 60 + minute
    raise ValidationError("Escreva a hora como 07:30.")


def duration(minutes: int) -> str:
    hours, rest = divmod(int(minutes), 60)
    return f"{hours}h {rest}min" if hours and rest else f"{hours}h" if hours else f"{rest}min"


def _number(value: object, name: str, least: int, most: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name}: escreva um número.") from None
    if not least <= number <= most:
        raise ValidationError(f"{name}: use de {least} a {most}.")
    return number


def _text(value: object, what: str) -> str:
    text = " ".join(str(value or "").split())
    if not text or len(text) > 60:
        raise ValidationError(f"Escreva {what}, com até 60 letras.")
    return text


def _weekdays(value: object) -> str:
    return ",".join(map(str, days_of(value if isinstance(value, str) else ",".join(map(str, value or ())))))


def _fits(start: int, minutes: int) -> int:
    if start + minutes > DAY:
        raise ValidationError("O estudo precisa acabar antes da meia-noite. Comece mais cedo ou diminua o tempo.")
    return minutes


def _day_of(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _dates(day: date) -> list[str]:
    return [(day + timedelta(days=step)).isoformat() for step in (-1, 0, 1)]


def _is_block(item: StudyBlock) -> bool:
    """Another device may send anything."""
    return not item.gone and 0 <= item.weekday <= 6 and 0 <= item.start < DAY and 5 <= item.minutes <= DAY - item.start


def _open(item: StudySession) -> bool:
    return not item.done_at and not item.skipped_at


def _times(session: StudySession) -> dict:
    """The deadline is the whole day, so a study that starts late is not a late task."""
    day = _day_of(session.day)
    start = datetime.combine(day, time()) + timedelta(minutes=session.start)
    end = min(start + timedelta(minutes=session.minutes), datetime.combine(day, time(23, 59)))
    return {
        "due_type": "datetime",
        "start_datetime": start.astimezone().isoformat(timespec="seconds"),
        "end_datetime": end.astimezone().isoformat(timespec="seconds"),
        "due_datetime": end_of_day(day).isoformat(timespec="seconds"),
        "estimated_minutes": session.minutes,
    }


def _rule_of(rules: list[StreakRule], day: str) -> StreakRule:
    return next((item for item in reversed(rules) if item.since <= day), rules[0])


def _calendar_day(day: date) -> dict:
    monday = day - timedelta(days=day.weekday())
    return {"date": day.isoformat(), "weekday": day.weekday(), "week": monday.isoformat()}


