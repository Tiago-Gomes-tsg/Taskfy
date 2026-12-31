"""How the week of study is made from the routine. Only numbers here: no database, no clock and no AI.

The phone has the same rules in `celular/src/planejador.js`, and a test compares the two. Everything is a plain dict
and a whole number, so that both give exactly the same week. Times are minutes of the day and 0 is Monday.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from taskfy.app.config import project_root

DATA = json.loads((project_root() / "taskfy" / "resources" / "cronograma.json").read_text(encoding="utf-8"))
KINDS = {item["key"]: item for item in DATA["kinds"]}
DAY = 1440
WEEK = 7 * DAY
SHORTEST = 25  # A study shorter than this is only made when the person asked for short ones.
LONG_BREAK = 30
IN_A_ROW = 3
MOST_LIGHT = 2
MARGIN = 15  # Before something without an exact time, such as a lunch at some time from 11:30 to 13:00.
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


def is_turn(item: dict, when: str) -> bool:
    """Whether something of every so many weeks is in the week of a date. Without a date, it is not of the usual week."""
    if item["every"] <= 1:
        return True
    if not when or not item["since"]:
        return False
    weeks = (_monday(when) - _monday(item["since"])) // 7
    return weeks >= 0 and weeks % item["every"] == 0


def _monday(text: str) -> int:
    day = date.fromisoformat(text)
    return day.toordinal() - day.weekday()


def is_free_night(item: dict) -> bool:
    """A sleep without a time. Its days are the ones of the night, and the person wakes up on the next one."""
    return item["kind"] == "sleep" and bool(item["loose"])


def on_day(items: list[dict], weekday: int, when: str) -> list[dict]:
    """What is of every week and happens on a weekday, or on a date when `when` has one.

    What falls on one day or another is on the most common one. What another thing cancels is not there, and the
    usual sleep gives way to a night without a time. That night is of the day before, and here it is where it ends.
    """
    own = {item["replaces"]: item for item in items if when and item["day"] == when and item["replaces"]}
    mine = []
    eve = (date.fromisoformat(when) - timedelta(days=1)).isoformat() if when else ""
    for item in items:
        days, turn = days_of(item["weekdays"]), when
        if item["usual"] in days:
            days = [item["usual"]]
        if is_free_night(item):
            days, turn = [(day + 1) % 7 for day in days], eve
        if not item["day"] and weekday in days and is_turn(item, turn):
            mine.append(item)
    gone = set()
    for item in mine:
        changed = own.get(item["mark"])
        if item["cancels"] and (not changed or changed["starts"] != changed["ends"]):
            gone.add(item["cancels"])
    free = any(is_free_night(item) for item in mine)
    return [
        item
        for item in mine
        if item["mark"] not in own
        and item["mark"] not in gone
        and not (free and item["kind"] == "sleep" and not item["loose"])
    ]


def in_week(items: list[dict], dates: list[str] | None = None) -> list[dict]:
    """The routine of the usual week, or of the week of these seven dates, each thing with the days it really has.

    What changed only on a date is left out: it moves the studies of that date, and not the ones of the week.
    """
    weekly = [item for item in items if not item["day"]]
    days: dict[str, list[int]] = {}
    for day in range(7):
        for item in on_day(weekly, day, dates[day] if dates else ""):
            days.setdefault(item["mark"], []).append((day - 1) % 7 if is_free_night(item) else day)
    return [
        item | {"weekdays": ",".join(map(str, sorted(days[item["mark"]]))), "usual": -1, "every": 1, "since": "", "cancels": ""}
        for item in weekly
        if item["mark"] in days and item["starts"] != item["ends"]
    ]


def spans(items: list[dict], days: list[tuple[int, int, str]]) -> list[dict]:
    """What takes time in some days, each one as (place, weekday, date). The minutes count from the place 0.

    `start` and `end` have the way and the getting ready; `from` and `to` are the thing itself. No study is made from
    `before` to `after`. What is `loose` happens at some time from `from` to `to`, and a loose sleep has no time at all.
    An item with a date is only of that date, and takes the place of the one in `replaces`.
    """
    found = []
    for place, weekday, when in days:
        slept = False
        for item in [*on_day(items, weekday, when), *(item for item in items if when and item["day"] == when)]:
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
            exact = not (item["loose"] and item["kind"] == "sleep")
            start = first - item["ready"] - item["going"] if exact else first
            end = last + item["coming"] if exact else last
            after = end + item["spare"]
            if item["closes"]:  # No study until the end of that day.
                after = max(after, (place + 1) * DAY)
            found.append(
                {
                    "start": start,
                    "end": end,
                    "before": start - (MARGIN if item["loose"] and exact else 0),
                    "after": after,
                    "from": first,
                    "to": last,
                    "mark": item["mark"],
                }
            )
        if not slept:
            last = place * DAY + QUIET[1]
            first = last - (QUIET[1] - QUIET[0]) % DAY
            found.append(
                {"start": first, "end": last, "before": first, "after": last, "from": first, "to": last, "mark": ""}
            )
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


def week_windows(items: list[dict], margin: bool = True) -> list[list[list[int]]]:
    """The free time of each weekday. What passes the end of Sunday comes back on Monday.

    Without `margin`, it goes until the first minute when something without an exact time may happen.
    """
    busy = spans(items, [(day, day, "") for day in range(7)])
    found = []
    for day in range(7):
        windows = [[day * DAY, (day + 1) * DAY]]
        for item in busy:
            for turn in (-WEEK, 0, WEEK):
                windows = subtract(windows, item["before" if margin else "start"] + turn, item["after"] + turn)
        found.append([[first - day * DAY, last - day * DAY] for first, last in windows])
    return found


def around(weekday: int, dates: list[str]) -> list[tuple[int, int, str]]:
    """The day before, the day and the day after, for `spans`."""
    return [(step, (weekday + step) % 7, dates[step + 1]) for step in (-1, 0, 1)]


def date_windows(items: list[dict], weekday: int, dates: list[str], margin: bool = True) -> list[list[int]]:
    """The free time of one date, with what changed only in it. `dates` are the day before, the day and the next."""
    windows = [[0, DAY]]
    for item in spans(items, around(weekday, dates)):
        windows = subtract(windows, item["before" if margin else "start"], item["after"])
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


def nearest(windows: list[list[int]], start: int, minutes: int, after: int = 0) -> int | None:
    """The free place closest to a wanted time, for something that keeps its size."""
    spots = [max(first, after, min(start, last - minutes)) for first, last in windows if max(first, after) + minutes <= last]
    return min(spots, key=lambda spot: (abs(spot - start), spot), default=None)


def find_place(
    windows: list[list[int]], close: list[list[int]], minutes: int, shortest: int, best: str = "any", after: int = 0
) -> list[int] | None:
    """Like `place`, but a study that does not fit whole in `windows` may use the margin that `close` still has."""
    return place(windows, minutes, minutes, best, after) or place(close, minutes, shortest, best, after)


# The week


def plan(
    routine: dict, items: list[dict], subjects: list[dict], kept: list[dict], dates: list[str] | None = None
) -> list[dict]:
    """The studies of the week around `kept`, which are the ones the person put by hand.

    With seven `dates`, from Monday, it is the week of them, with what happens only every so many weeks.
    """
    items = in_week(items, dates)
    active = [item for item in subjects if item["focus"] > 0 and days_of(item["weekdays"])]
    windows, close = week_windows(items), week_windows(items, margin=False)
    rest_days = days_of(routine["rest_days"])
    pause = routine["break_minutes"]
    budgets, given = [], {item["mark"]: 0 for item in active}
    for day in range(7):
        studied = 0
        for block in kept:
            if block["weekday"] != day:
                continue
            for free_time in (windows, close):
                free_time[day] = subtract(free_time[day], block["start"] - pause, block["start"] + block["minutes"] + pause)
            if block["kind"] != "cards":  # A time that the person left free also takes from the day.
                studied += block["minutes"]
                if block["kind"] == "study" and block["subject"] in given:
                    given[block["subject"]] += block["minutes"]
        heavy = any(is_heavy(item["kind"]) and not item["day"] and day in days_of(item["weekdays"]) for item in items)
        limit = routine["busy_max"] if heavy else routine["free_max"]
        free = sum(last - first for first, last in close[day])
        leisure = sum(  # The leisure that already has its time in the routine is not kept a second time.
            (item["ends"] - item["starts"]) % DAY
            for item in items
            if item["kind"] == "leisure" and day in days_of(item["weekdays"])
        )
        room = free - max(0, routine["leisure_minutes"] - leisure)
        if not studied:  # A day with little time still has one study.
            room = max(room, min(free, routine["block_minutes"]))
        budget = min(limit - studied, room)
        budgets.append(0 if day in rest_days else max(0, budget))
    targets = _targets(active, sum(budgets) + sum(given.values()))

    # One study at a time, always on the day that has fewer, so that no day fills up while another one is empty.
    found, closed = [], set()
    studies = [[block["subject"] for block in kept if block["weekday"] == day and block["kind"] == "study"] for day in range(7)]
    made = [0] * 7
    while True:
        open_days = {}
        for item in active:
            mark = item["mark"]
            if _wants(item, given[mark], _size(item, routine)):
                open_days[mark] = [
                    day
                    for day in days_of(item["weekdays"])
                    if budgets[day] > 0
                    and (day, mark) not in closed
                    and (mark in studies[day] or len(set(studies[day])) < routine["per_day"])
                ]
        choices = [item for item in active if open_days.get(item["mark"])]
        if not choices:
            break
        chosen = choices[0]
        for item in choices[1:]:
            if _before(item, chosen, given, targets):
                chosen = item
        mark = chosen["mark"]
        mine = [day for day in range(7) if mark in studies[day]]
        day = min(open_days[mark], key=lambda day: (len(studies[day]), -_gap(day, mine), day))
        size = _size(chosen, routine)
        shortest = min(SHORTEST, size)
        # From the second one on, a scrap of time is not worth another study: another day may have a whole one.
        least = max(shortest, size * 3 // 4) if studies[day] else shortest
        wanted = min(size, budgets[day])
        enough = wanted >= least
        if chosen["weekly_minutes"]:
            wanted = min(wanted, max(shortest, chosen["weekly_minutes"] - given[mark]))
        least = min(least, wanted)
        spot = find_place(windows[day], close[day], wanted, least, routine["best_time"]) if enough else None
        if spot is None:
            closed.add((day, mark))
            continue
        start, minutes = spot
        made[day] += 1
        after = max(pause, LONG_BREAK) if made[day] % IN_A_ROW == 0 else pause
        for free_time in (windows, close):
            free_time[day] = subtract(free_time[day], start - pause, start + minutes + after)
        found.append({"weekday": day, "start": start, "minutes": minutes, "subject": mark, "kind": "study"})
        studies[day].append(mark)
        given[mark] += minutes
        budgets[day] -= minutes
    found += _light(routine, items, active, kept, rest_days)
    return sorted(found, key=lambda block: (block["weekday"], block["start"]))


def _gap(day: int, others: list[int]) -> int:
    """How many days from the nearest of the others, in a week that goes around."""
    return min((min((day - other) % 7, (other - day) % 7) for other in others), default=7)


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


def _before(one: dict, other: dict, given: dict, targets: dict) -> bool:
    """The one that is further from what it should have goes first."""
    mine = given[one["mark"]] * targets[other["mark"]]
    theirs = given[other["mark"]] * targets[one["mark"]]
    if mine != theirs:
        return mine < theirs
    first = (len(days_of(one["weekdays"])), -one["focus"], one["position"])
    second = (len(days_of(other["weekdays"])), -other["focus"], other["position"])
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


def week_of(
    routine: dict, items: list[dict], subjects: list[dict], blocks: list[dict], last: int, dates: list[str]
) -> list[dict] | None:
    """The blocks of the week of seven dates, when its routine is not the usual one. None when it is.

    What the person put by hand stays, unless something of this week is in its place.
    """
    usual, here = in_week(items), in_week(items, dates)
    if usual == here:
        return None
    before, now = week_windows(usual, margin=False), week_windows(here, margin=False)

    def fits(block: dict, windows: list) -> bool:
        end = block["start"] + block["minutes"]
        return any(first <= block["start"] and end <= last for first, last in windows[block["weekday"]])

    fixed = [block for block in blocks if block["fixed"]]
    kept = [block for block in fixed if block["kind"] == "free" or fits(block, now) or not fits(block, before)]
    old = [block for block in blocks if not block["fixed"]]
    return kept + settle(old, plan(routine, here, subjects, kept), last)


# The workouts on other dates

WINDOW = 6  # Days that a missed workout waits. On the next one, the same weekday comes again.


def _shift(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def _rule_at(rules: list[dict], day: str) -> dict:
    return next((item for item in reversed(rules) if item["since"] <= day), rules[0])


def gym_moves(rules: list[dict], rows: list[dict]) -> list[list[str]]:
    """What the dates that are different change in the streak: the excused days, the extra ones and the waived ones.

    A workout moved to a free day of the same week is asked for there. When it takes the place of another, the debt is of
    that other one, and it goes on until a free day or a workout that was let go. The number of days asked for never grows.
    """
    excused, waived = {item["day"] for item in rows if item["rest"]}, set()
    extra, dismissed = set(), {item["day"] for item in rows if item["dismissed"]}
    goes = {item["makes_up"]: item["day"] for item in rows if item["makes_up"] and item["workout"]}
    receives = set(goes.values())
    for origin in goes:
        place = origin
        for _step in range(7):  # A week has no longer chain.
            if place not in goes or _monday(goes[place]) != _monday(origin):
                break
            place = goes[place]
        rule = _rule_at(rules, place)
        if origin in receives or not rule["makeup"]:
            continue
        if place != origin and date.fromisoformat(place).weekday() not in days_of(rule["weekdays"]):
            excused.add(origin)
            extra.add(place)
        elif place in dismissed:
            waived.add(origin)
    waived |= {day for day in dismissed if day not in receives and day not in goes}
    return [sorted(excused), sorted(extra), sorted(waived)]


def open_workouts(today: str, usual: dict[str, object], since: dict, rows: list[dict], trained: dict[str, list], off: list[str], rules: list[dict]) -> list[list]:
    """The workouts without a day: missed in the last days, or whose date received another one. Each with its own date.

    `usual` is by weekday, `since` says from when each workout exists, and `trained` has the workouts of the sets of each
    date. `rules` comes only when the streak follows the workouts, to know the weekdays that they had before a change.
    """
    first, last = _shift(today, -WINDOW), _shift(today, 6 - date.fromisoformat(today).weekday())
    swaps = {item["day"]: item for item in rows if item["rest"] or item["workout"]}
    dismissed = {item["day"] for item in rows if item["dismissed"]}
    moved = [item for item in swaps.values() if item["makes_up"] and item["day"] >= first]
    placed = {item["makes_up"] for item in moved if item["day"] >= today or item["day"] in trained}

    def plan(day: str):
        weekday = date.fromisoformat(day).weekday()
        found = usual.get(str(weekday))
        if found is None or day < since.get(found, ""):
            return None
        if rules and day < today and (day < rules[0]["since"] or weekday not in days_of(_rule_at(rules, day)["weekdays"])):
            return None
        return found

    def current(day: str):
        return (None if swaps[day]["rest"] else swaps[day]["workout"]) if day in swaps else plan(day)

    days = {_shift(first, step) for step in range(14)}
    days = {day for day in days if day <= last} | {day for day in swaps if day >= first} | {item["makes_up"] for item in moved}
    free = {day: list(trained[day]) for day in sorted(trained) if first <= day <= today and current(day) is None}
    found = []
    for day in sorted(days):
        if day in placed or day in dismissed or day in off:
            continue
        own, now = plan(day), current(day)
        if day in swaps and own is not None and own != now:
            lost = None if own in trained.get(day, []) else own
        elif day in swaps and swaps[day]["makes_up"]:
            continue  # It is told by the date that it came from.
        else:
            lost = now if day < today and day not in trained else None
        if lost is None:
            continue
        # Done on a day without a workout, it is no longer missing.
        done = next((other for other in free if lost in free[other] and _shift(day, -WINDOW) <= other <= _shift(day, WINDOW)), None)
        if done:
            del free[done]
        else:
            found.append([day, lost])
    return found


# The fire


def streak(
    rules: list[dict], done: list[str], excused: list[str], extra: list[str], calendar: list[dict], waived: list[str] = (), reserved: int = 0
) -> dict:
    """How many days in a row. `calendar` goes from the first rule until today, with date, weekday and week.

    A day that the rule does not ask for never breaks it, and one studied anyway counts. `excused` are the days that
    were moved or paused, and `extra` the ones that received something moved. Rules are in the order of their dates.
    With `makeup`, something done on a day that was not asked for covers a miss of the same week, before or after it.
    A miss in `waived` will not be covered, and `reserved` days still to come are already taken by something moved.
    """
    count = best = index = owed = 0
    misses: dict[str, int] = {}
    recent, state, left = [], "free", 0
    done, excused, extra = set(done), set(excused), set(extra)
    asked, spare = [], {}
    for day in calendar:
        while index + 1 < len(rules) and rules[index + 1]["since"] <= day["date"]:
            index += 1
        rule = rules[index]
        planned = day["weekday"] in days_of(rule["weekdays"])
        planned = (planned and day["date"] not in excused) or day["date"] in extra
        asked.append((rule, planned))
        if day["date"] in done and not planned and rule["makeup"]:
            spare[day["week"]] = spare.get(day["week"], 0) + 1
    # The days of this week, from today on, that can still cover a miss.
    room = 0
    if calendar:
        now, (rule, planned) = calendar[-1], asked[-1]
        room = sum(day not in days_of(rule["weekdays"]) for day in range(now["weekday"] + 1, 7))
        room += (not planned and now["date"] not in done) - reserved
    for position, day in enumerate(calendar):
        rule, planned = asked[position]
        week = day["week"]
        if day["date"] in done:
            count += 1
            state = "done"
        elif not planned:
            state = "free"
        elif position == len(calendar) - 1:
            state = "due"
        elif count and rule["makeup"] and spare.get(week, 0):
            spare[week] -= 1
            state = "made"
        elif count and rule["makeup"] and week == calendar[-1]["week"] and owed < room and day["date"] not in waived:
            owed += 1
            state = "owed"
        elif count and misses.get(week, 0) < rule["grace"]:
            misses[week] = misses.get(week, 0) + 1
            state = "saved"
        else:
            count = 0
            state = "missed"
        best = max(best, count)
        left = max(0, rule["grace"] - misses.get(day["week"], 0))
        recent.append({"date": day["date"], "state": state})
    if owed and owed == room and state == "free":  # The last chance to cover the miss.
        state = recent[-1]["state"] = "due"
    return {"count": count, "best": best, "today": state, "recent": recent[-14:], "grace": left, "owed": owed}
