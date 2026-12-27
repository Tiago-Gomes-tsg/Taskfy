from __future__ import annotations

import random

import pytest

from taskfy.core import planner
from taskfy.core.planner import DAY, date_windows, plan, settle, streak, week_windows

ROUTINE = {name: item["default"] for name, item in planner.DATA["routine"].items()} | {
    "best_time": "any",
    "rest_days": "",
}


def item(kind, starts, ends, weekdays="0,1,2,3,4,5,6", **more):
    values = {"mark": kind, "kind": kind, "weekdays": weekdays, "starts": starts * 60, "ends": ends * 60, "ready": 0}
    values |= {"going": 0, "coming": 0, "light": 0, "travel_light": 0, "day": "", "replaces": ""}
    return values | more


def subject(mark, focus=2, position=0, **more):
    values = {"mark": mark, "focus": focus, "position": position, "weekly_minutes": 0, "minutes": 0}
    return values | {"weekdays": "0,1,2,3,4,5,6"} | more


def minutes_by(blocks, name="subject"):
    found = {}
    for block in blocks:
        if block["kind"] == "study":
            found[block[name]] = found.get(block[name], 0) + block["minutes"]
    return found


def test_free_time_leaves_out_the_way_the_sleep_and_what_passes_midnight():
    items = [
        item("sleep", 23, 7, ready=30, coming=45),
        item("work", 9, 18, "0", ready=10, going=30, coming=40),
        item("other", 22, 2, "6"),  # Ends on the first hours of Monday, together with the sleep.
    ]
    monday, tuesday = week_windows(items)[:2]
    assert monday == [[7 * 60 + 45, 8 * 60 + 20], [18 * 60 + 40, 22 * 60 + 30]]
    assert tuesday == [[7 * 60 + 45, 22 * 60 + 30]]


def test_night_shift_and_sleep_after_midnight():
    items = [item("work", 22, 6, "0"), item("sleep", 7, 14, "1"), item("sleep", 1, 8, "0,2,3,4,5,6", mark="s2")]
    windows = week_windows(items)
    assert windows[0] == [[0, 60], [480, 22 * 60]]
    assert windows[1] == [[360, 420], [14 * 60, DAY]]


def test_a_date_can_be_different_from_the_week():
    dates = ["2026-03-01", "2026-03-02", "2026-03-03"]
    base = [item("sleep", 23, 7), item("lunch", 12, 13)]
    later = item("lunch", 13, 14, "", mark="x", day="2026-03-02", replaces="lunch")
    assert date_windows([*base, later], 0, dates) == [[420, 780], [840, 1380]]
    called_off = later | {"starts": 720, "ends": 720}
    assert date_windows([*base, called_off], 0, dates) == [[420, 1380]]
    assert date_windows([*base, later], 1, ["2026-03-02", "2026-03-03", "2026-03-04"])[0] == [420, 720]


def test_the_focus_gets_more_and_the_day_does_not_mix_everything():
    items = [item("sleep", 23, 7), item("work", 9, 18, "0,1,2,3,4", going=30, coming=30)]
    week = plan(ROUTINE, items, [subject("a", 4), subject("b", 2, 1), subject("c", 1, 2)], [])
    spent = minutes_by(week)
    assert spent["a"] > spent["b"] > spent["c"] > 0
    for day in range(7):
        mine = [block for block in week if block["weekday"] == day]
        assert len({block["subject"] for block in mine}) <= 2
        assert sum(block["minutes"] for block in mine) <= (120 if day < 5 else 240)


def test_days_of_a_subject_rest_days_and_weekly_time():
    subjects = [subject("a", 4), subject("b", 2, 1, weekdays="0"), subject("c", 2, 2, weekly_minutes=60, minutes=30)]
    week = plan(ROUTINE | {"rest_days": "6"}, [item("sleep", 23, 7)], subjects, [])
    assert not [block for block in week if block["weekday"] == 6]
    assert {block["weekday"] for block in week if block["subject"] == "b"} == {0}
    assert minutes_by(week)["c"] == 60


def test_what_was_put_by_hand_stays_and_takes_from_the_day():
    kept = [{"weekday": 0, "start": 600, "minutes": 200, "subject": "a", "kind": "study"}]
    week = plan(ROUTINE, [item("sleep", 23, 7)], [subject("a"), subject("b", position=1)], kept)
    monday = [block for block in week if block["weekday"] == 0]
    assert sum(block["minutes"] for block in monday) <= 40
    assert all(block["start"] + block["minutes"] <= 590 or block["start"] >= 810 for block in monday)


def test_cards_in_the_lunch_are_short_and_not_on_a_day_of_rest():
    items = [item("sleep", 23, 7), item("lunch", 12, 13, light=1)]
    week = plan(ROUTINE | {"rest_days": "6"}, items, [subject("a", 4), subject("b", 2, 1)], [])
    cards = [block for block in week if block["kind"] == "cards"]
    assert [block["weekday"] for block in cards] == [0, 1, 2, 3, 4, 5]
    assert {(block["start"], block["minutes"]) for block in cards} == {(740, 15)}
    assert {block["subject"] for block in cards} == {"a", "b"}


@pytest.mark.parametrize("seed", range(40))
def test_no_week_breaks_the_routine(seed):
    chance = random.Random(seed)
    items = [
        item(kind, 0, 0, ",".join(str(day) for day in range(7) if chance.random() < 0.7), mark=f"{kind}{n}")
        | {name: chance.randrange(0, 90, 5) for name in ("ready", "going", "coming")}
        | {"starts": chance.randrange(0, DAY, 5), "ends": chance.randrange(0, DAY, 5)}
        for n, kind in enumerate(("sleep", "work", "college", "lunch", "gym"))
    ]
    subjects = [subject(f"s{n}", chance.choice((0, 1, 2, 4)), n) for n in range(chance.randrange(1, 6))]
    week = plan(ROUTINE | {"best_time": chance.choice(list(planner.BANDS))}, items, subjects, [])
    windows = week_windows(items)
    study = [block for block in week if block["kind"] == "study"]
    for block in study:
        end = block["start"] + block["minutes"]
        assert any(first <= block["start"] and end <= last for first, last in windows[block["weekday"]])
        assert block["minutes"] >= 25 and block["start"] % 5 == 0
    for one, other in zip(study, study[1:], strict=False):
        assert one["weekday"] != other["weekday"] or one["start"] + one["minutes"] + 10 <= other["start"]


def test_the_same_week_keeps_its_marks():
    subjects = [subject("a", 4), subject("b", 2, 1)]
    first = settle([], plan(ROUTINE, [item("sleep", 23, 7)], subjects, []), 0)
    old = [block | {"gone": 0} for block in first]
    assert settle(old, plan(ROUTINE, [item("sleep", 23, 7)], subjects, []), len(first)) == first
    longer = settle(old, plan(ROUTINE | {"free_max": 400}, [item("sleep", 23, 7)], subjects, []), len(first))
    marks = [block["mark"] for block in longer]
    assert len(set(marks)) == len(marks) and {block["mark"] for block in first} <= set(marks)


def days(text, first=5):
    """A calendar from Monday, 2026-01-05."""
    return [{"date": f"2026-01-{first + n:02d}", "weekday": n % 7, "week": f"w{n // 7}"} for n in range(text)]


def rule(weekdays, since="2026-01-05", grace=0):
    return {"since": since, "weekdays": weekdays, "grace": grace}


def test_a_day_that_is_not_of_the_subject_does_not_break_it():
    done = ["2026-01-05", "2026-01-07", "2026-01-12"]
    result = streak([rule("0,2")], done, [], [], days(9))
    assert (result["count"], result["today"]) == (3, "free")


def test_a_miss_breaks_unless_there_is_grace_and_today_still_waits():
    done = ["2026-01-05", "2026-01-06", "2026-01-08"]
    assert streak([rule("0,1,2,3,4")], done, [], [], days(5))["count"] == 1
    saved = streak([rule("0,1,2,3,4", grace=1)], done, [], [], days(5))
    assert (saved["count"], saved["best"], saved["today"], saved["grace"]) == (3, 3, "due", 0)
    assert [day["state"] for day in saved["recent"]] == ["done", "done", "saved", "done", "due"]


def test_moved_paused_and_changed_schedule():
    # Tuesday was moved to Wednesday, and done there.
    result = streak([rule("0,1")], ["2026-01-05", "2026-01-07"], ["2026-01-06"], ["2026-01-07"], days(4))
    assert result["count"] == 2
    # Moved, and not done there either.
    assert streak([rule("0,1")], ["2026-01-05"], ["2026-01-06"], ["2026-01-07"], days(4))["count"] == 0
    # From Wednesday on nothing is asked for on Thursday, and the Monday of before still counts.
    rules = [rule("0"), rule("4", "2026-01-07")]
    assert streak(rules, ["2026-01-05"], [], [], days(4))["count"] == 1
