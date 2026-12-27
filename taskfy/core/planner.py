"""How the week of study is made from the routine. Only numbers here: no database, no clock and no AI.

The phone has the same rules in `celular/src/planejador.js`, and a test compares the two. Everything is a plain dict
and a whole number, so that both give exactly the same week. Times are minutes of the day and 0 is Monday.
"""

from __future__ import annotations

import json

from taskfy.app.config import project_root

DATA = json.loads((project_root() / "taskfy" / "resources" / "cronograma.json").read_text(encoding="utf-8"))
KINDS = {item["key"]: item for item in DATA["kinds"]}
DAY = 1440
WEEK = 7 * DAY
SHORTEST = 25  # A study shorter than this is only made when the person asked for short ones.
LONG_BREAK = 30
IN_A_ROW = 3
MOST_LIGHT = 2
QUIET = (22 * 60, 8 * 60)  # Nights without a sleep in the routine.
BANDS = {
    "any": ((300, DAY), (0, 300)),
    "morning": ((300, 720), (720, 1080), (1080, DAY), (0, 300)),
    "afternoon": ((720, 1080), (1080, DAY), (300, 720), (0, 300)),
    "night": ((1080, DAY), (720, 1080), (300, 720), (0, 300)),
}


def days_of(text: str) -> list[int]:
    return sorted({int(day) for day in str(text).split(",") if day in set("0123456")})


def clock(minutes: int) -> str:
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def is_heavy(kind: str) -> bool:
    return bool(KINDS.get(kind, {}).get("heavy"))


# Where the time goes


def spans(items: list[dict], days: list[tuple[int, int, str]]) -> list[dict]:
    """What takes time in some days, each one as (place, weekday, date). The minutes count from the place 0.

    `start` and `end` have the way and the getting ready; `from` and `to` are the thing itself.
    An item with a date is only of that date, and takes the place of the one in `replaces`.
    """
    found = []
    for place, weekday, date in days:
        changed = {item["replaces"] for item in items if date and item["day"] == date and item["replaces"]}
        slept = False
        for item in items:
            if item["day"]:
                if item["day"] != date:
                    continue
            elif weekday not in days_of(item["weekdays"]) or item["mark"] in changed:
                continue
            length = (item["ends"] - item["starts"]) % DAY
            slept = slept or item["kind"] == "sleep"
            if not length:
                continue  # On that date it does not happen.
            if item["kind"] == "sleep":  # The day of a sleep is the one when the person wakes up.
                last = place * DAY + item["ends"]
                first = last - length
            else:
                first = place * DAY + item["starts"]
                last = first + length
            found.append(
                {
                    "start": first - item["ready"] - item["going"],
                    "end": last + item["coming"],
                    "from": first,
                    "to": last,
                    "mark": item["mark"],
                }
            )
        if not slept:
            last = place * DAY + QUIET[1]
            first = last - (QUIET[1] - QUIET[0]) % DAY
            found.append({"start": first, "end": last, "from": first, "to": last, "mark": ""})
    return found


def subtract(windows: list[list[int]], start: int, end: int) -> list[list[int]]:
    left = []
    for first, last in windows:
        if end <= first or start >= last:
            left.append([first, last])
            continue
        if first < start:
            left.append([first, start])
        if end < last:
            left.append([end, last])
    return left


def week_windows(items: list[dict]) -> list[list[list[int]]]:
    """The free time of each weekday. What passes the end of Sunday comes back on Monday."""
    busy = spans(items, [(day, day, "") for day in range(7)])
    found = []
    for day in range(7):
        windows = [[day * DAY, (day + 1) * DAY]]
        for item in busy:
            for turn in (-WEEK, 0, WEEK):
                windows = subtract(windows, item["start"] + turn, item["end"] + turn)
        found.append([[first - day * DAY, last - day * DAY] for first, last in windows])
    return found


def around(weekday: int, dates: list[str]) -> list[tuple[int, int, str]]:
    """The day before, the day and the day after, for `spans`."""
    return [(step, (weekday + step) % 7, dates[step + 1]) for step in (-1, 0, 1)]


def date_windows(items: list[dict], weekday: int, dates: list[str]) -> list[list[int]]:
    """The free time of one date, with what changed only in it. `dates` are the day before, the day and the next."""
    windows = [[0, DAY]]
    for item in spans(items, around(weekday, dates)):
        windows = subtract(windows, item["start"], item["end"])
    return windows


def place(windows: list[list[int]], minutes: int, shortest: int, best: str = "any", after: int = 0) -> list[int] | None:
    """Where a study fits, as [start, minutes]. It only gets shorter when there is no room for it whole."""
    for whole in (True, False):
        for first_of_band, last_of_band in BANDS.get(best, BANDS["any"]):
            for first, last in windows:
                start = -(-max(first, first_of_band, after) // 5) * 5
                room = (min(last, last_of_band) - start) // 5 * 5
                if room >= minutes:
                    return [start, minutes]
                if not whole and room >= shortest:
                    return [start, room]
    return None


# The week


def plan(routine: dict, items: list[dict], subjects: list[dict], kept: list[dict]) -> list[dict]:
    """The studies of the week around `kept`, which are the ones the person put by hand."""
    active = [item for item in subjects if item["focus"] > 0 and days_of(item["weekdays"])]
    windows = week_windows(items)
    rest_days = days_of(routine["rest_days"])
    pause = routine["break_minutes"]
    budgets, given = [], {item["mark"]: 0 for item in active}
    for day in range(7):
        studied = 0
        for block in kept:
            if block["weekday"] != day:
                continue
            windows[day] = subtract(windows[day], block["start"] - pause, block["start"] + block["minutes"] + pause)
            if block["kind"] != "cards":  # A time that the person left free also takes from the day.
                studied += block["minutes"]
                if block["kind"] == "study" and block["subject"] in given:
                    given[block["subject"]] += block["minutes"]
        heavy = any(is_heavy(item["kind"]) and not item["day"] and day in days_of(item["weekdays"]) for item in items)
        limit = routine["busy_max"] if heavy else routine["free_max"]
        free = sum(last - first for first, last in windows[day])
        budget = min(limit - studied, free - routine["leisure_minutes"])
        budgets.append(0 if day in rest_days else max(0, budget))
    targets = _targets(active, sum(budgets) + sum(given.values()))

    found = []
    for day in range(7):
        today = {block["subject"] for block in kept if block["weekday"] == day and block["kind"] == "study"}
        previous, count, budget = "", 0, budgets[day]
        while budget > 0:
            choices = [
                item
                for item in active
                if day in days_of(item["weekdays"])
                and (item["mark"] in today or len(today) < routine["per_day"])
                and _wants(item, given[item["mark"]], _size(item, routine))
            ]
            if not choices:
                break
            chosen = choices[0]
            for item in choices[1:]:
                if _before(item, chosen, given, targets, previous):
                    chosen = item
            size = _size(chosen, routine)
            shortest = min(SHORTEST, size)
            wanted = min(size, budget)
            if chosen["weekly_minutes"]:
                wanted = min(wanted, max(shortest, chosen["weekly_minutes"] - given[chosen["mark"]]))
            spot = place(windows[day], wanted, shortest, routine["best_time"]) if wanted >= shortest else None
            if spot is None:
                break
            start, minutes = spot
            count += 1
            after = max(pause, LONG_BREAK) if count % IN_A_ROW == 0 else pause
            windows[day] = subtract(windows[day], start - pause, start + minutes + after)
            found.append(
                {"weekday": day, "start": start, "minutes": minutes, "subject": chosen["mark"], "kind": "study"}
            )
            given[chosen["mark"]] += minutes
            today.add(chosen["mark"])
            previous = chosen["mark"]
            budget -= minutes
    found += _light(routine, items, active, kept, rest_days)
    return sorted(found, key=lambda block: (block["weekday"], block["start"]))


def _size(subject: dict, routine: dict) -> int:
    return subject["minutes"] or routine["block_minutes"]


def _wants(subject: dict, given: int, size: int) -> bool:
    weekly = subject["weekly_minutes"]
    return not weekly or not given or weekly - given >= min(SHORTEST, size)


def _targets(active: list[dict], capacity: int) -> dict[str, int]:
    """How much of the week each one should have. The ones with hours set by hand come first."""
    left = max(0, capacity - sum(item["weekly_minutes"] for item in active))
    weights = sum(item["focus"] for item in active if not item["weekly_minutes"])
    return {
        item["mark"]: max(1, item["weekly_minutes"] or left * item["focus"] // weights)
        for item in active
    }


def _before(one: dict, other: dict, given: dict, targets: dict, previous: str) -> bool:
    """The one that is further from what it should have goes first."""
    mine = given[one["mark"]] * targets[other["mark"]]
    theirs = given[other["mark"]] * targets[one["mark"]]
    if mine != theirs:
        return mine < theirs
    first = (len(days_of(one["weekdays"])), -one["focus"], one["mark"] == previous, one["position"])
    second = (len(days_of(other["weekdays"])), -other["focus"], other["mark"] == previous, other["position"])
    return first < second


def _light(routine: dict, items: list[dict], active: list[dict], kept: list[dict], rest_days: list[int]) -> list[dict]:
    """A few cards in the middle of a meal or on the way, never on a day of rest."""
    minutes = routine["light_minutes"]
    spots = []
    for item in items:
        if item["day"] or item["kind"] == "sleep":
            continue
        length = (item["ends"] - item["starts"]) % DAY
        for day in days_of(item["weekdays"]):
            if item["light"] and length >= minutes + 10:
                spots.append([day * DAY + item["starts"] + (length - minutes) // 10 * 5, minutes])
            if item["travel_light"] and item["going"] >= 10:
                start = day * DAY + item["starts"] - item["going"]
                spots.append([-(-start // 5) * 5, min(minutes, item["going"])])
    spots = sorted([start % WEEK, length] for start, length in spots)
    given = {item["mark"]: 0 for item in active}
    found = []
    for day in range(7):
        already = sum(block["weekday"] == day and block["kind"] == "cards" for block in kept)
        if day in rest_days:
            continue
        for start, length in spots:
            choices = [item for item in active if day in days_of(item["weekdays"])]
            if start // DAY != day or already >= MOST_LIGHT or not choices:
                continue
            chosen = choices[0]
            for item in choices[1:]:
                if given[item["mark"]] * chosen["focus"] < given[chosen["mark"]] * item["focus"]:
                    chosen = item
            given[chosen["mark"]] += 1
            already += 1
            found.append(
                {"weekday": day, "start": start % DAY, "minutes": length, "subject": chosen["mark"], "kind": "cards"}
            )
    return found


def settle(old: list[dict], new: list[dict], last: int) -> list[dict]:
    """Give the marks of the last week to the new one, so that what did not change keeps being the same block.

    The marks are a1, a2 and so on: two devices that make the week apart end with one week, and not with two.
    `last` is the greatest number in use, also in the blocks that the person changed by hand.
    """
    waiting = sorted(old, key=lambda block: (block["gone"], int(block["mark"][1:])))
    settled = [None] * len(new)
    for names in (("weekday", "start", "subject", "kind"), ("weekday", "subject", "kind"), ("subject", "kind"), ()):
        for index, block in enumerate(new):
            if settled[index] is not None:
                continue
            for before in waiting:
                if names and before["gone"]:
                    continue
                if all(before[name] == block[name] for name in names):
                    settled[index] = {**block, "mark": before["mark"]}
                    waiting.remove(before)
                    break
    for index, block in enumerate(new):
        if settled[index] is None:
            last += 1
            settled[index] = {**block, "mark": f"a{last}"}
    return settled


# The fire


def streak(rules: list[dict], done: list[str], excused: list[str], extra: list[str], calendar: list[dict]) -> dict:
    """How many days in a row. `calendar` goes from the first rule until today, with date, weekday and week.

    A day that the rule does not ask for never breaks it, and one studied anyway counts. `excused` are the days that
    were moved or paused, and `extra` the ones that received something moved. Rules are in the order of their dates.
    """
    count = best = rule_index = 0
    misses: dict[str, int] = {}
    recent, state, left = [], "free", 0
    done, excused, extra = set(done), set(excused), set(extra)
    for position, day in enumerate(calendar):
        while rule_index + 1 < len(rules) and rules[rule_index + 1]["since"] <= day["date"]:
            rule_index += 1
        rule = rules[rule_index]
        today = position == len(calendar) - 1
        planned = day["weekday"] in days_of(rule["weekdays"])
        planned = (planned and day["date"] not in excused) or day["date"] in extra
        if day["date"] in done:
            count += 1
            state = "done"
        elif not planned:
            state = "free"
        elif today:
            state = "due"
        elif count and misses.get(day["week"], 0) < rule["grace"]:
            misses[day["week"]] = misses.get(day["week"], 0) + 1
            state = "saved"
        else:
            count = 0
            state = "missed"
        best = max(best, count)
        left = max(0, rule["grace"] - misses.get(day["week"], 0))
        recent.append({"date": day["date"], "state": state})
    return {"count": count, "best": best, "today": state, "recent": recent[-14:], "grace": left}
