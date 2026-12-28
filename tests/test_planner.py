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
    values |= {"going": 0, "coming": 0, "light": 0, "travel_light": 0, "spare": 0, "loose": 0, "day": "", "replaces": ""}
    values |= {"closes": 0, "usual": -1, "every": 1, "since": "", "cancels": ""}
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


def test_studies_spread_before_a_day_gets_a_second_one():
    # Only 50 minutes are free on some nights, less than the leisure time that is kept for each day.
    items = [
        item("sleep", 22, 7),
        item("work", 7, 16, "0,1,2,3,4"),
        item("other", 16, 22, "0,2,3"),
        item("family", 16, 18, "1,4"),
        item("leisure", 19, 22, "1,4") | {"starts": 18 * 60 + 50},
    ]
    week = plan(ROUTINE, items, [subject("a", 4, weekly_minutes=200)], [])
    assert [(block["weekday"], block["start"], block["minutes"]) for block in week] == [
        (1, 18 * 60, 50), (4, 18 * 60, 50), (5, 7 * 60, 50), (6, 7 * 60, 50),
    ]  # fmt: skip
    # With fewer studies than days, they stay far from each other.
    free = plan(ROUTINE, [item("sleep", 22, 7)], [subject("a", 4, weekly_minutes=150)], [])
    assert [block["weekday"] for block in free] == [0, 3, 5]
    # A day of rest and a limit of zero keep having nothing.
    none = plan(ROUTINE | {"rest_days": "5,6", "busy_max": 0}, items, [subject("a", 4)], [])
    assert none == []


def test_leisure_with_its_own_time_and_a_dinner_that_varies_do_not_send_the_week_to_the_weekend():
    items = [
        item("sleep", 22, 6),
        item("work", 6, 15, "0,1,2,3,4", coming=45),
        item("dinner", 17, 19, loose=1) | {"starts": 17 * 60 + 30},
        item("leisure", 19, 20),
        item("other", 20, 22),
    ]
    routine = ROUTINE | {"leisure_minutes": 60, "block_minutes": 50, "break_minutes": 10}
    week = plan(routine, items, [subject("a", 4, weekly_minutes=450)], [])
    # Whole on every day, and the second one goes to the first days before any day has a third.
    assert minutes_by(week, "weekday") == {0: 95, 1: 95, 2: 50, 3: 50, 4: 50, 5: 50, 6: 50}
    assert [(block["start"], block["minutes"]) for block in week if block["weekday"] == 0] == [(945, 50), (1005, 45)]
    # Without a time for leisure in the routine, that hour is still kept.
    alone = plan(routine, [one for one in items if one["kind"] != "leisure"], [subject("a", 4, weekly_minutes=450)], [])
    assert minutes_by(alone, "weekday")[0] > 0
    # A scrap of the evening does not become a second study.
    short = [*items, item("family", 16, 17) | {"starts": 16 * 60 + 35, "ends": 17 * 60}]
    assert minutes_by(plan(routine, short, [subject("a", 4)], []), "weekday")[0] == 50


def test_a_time_that_varies_keeps_studies_away_from_it():
    items = [item("sleep", 23, 7), item("lunch", 11, 13, loose=1), item("work", 15, 18, coming=30, spare=40)]
    assert week_windows(items)[0] == [[7 * 60, 10 * 60 + 45], [13 * 60, 15 * 60], [19 * 60 + 10, 23 * 60]]


def test_a_night_without_a_time_replaces_the_usual_sleep_only_on_its_days():
    items = [item("sleep", 23, 6, ready=30, coming=45), item("sleep", 22, 10, "0,1", mark="free", loose=1, ready=30, coming=45)]
    windows = week_windows(items)  # The nights of Monday and of Tuesday, and it wakes up on Tuesday and on Wednesday.
    assert windows[6] == [[6 * 60 + 45, 22 * 60 + 30]]
    assert windows[0] == [[6 * 60 + 45, 22 * 60]]
    assert windows[1] == [[10 * 60, 22 * 60]]
    assert windows[2] == [[10 * 60, 22 * 60 + 30]]
    # The same on the dates, and the night of Sunday ends on Monday.
    assert date_windows(items, 2, ["2026-01-06", "2026-01-07", "2026-01-08"]) == windows[2]
    sunday = [items[0], items[1] | {"weekdays": "6"}]
    assert week_windows(sunday)[0][0][0] == 10 * 60 and week_windows(sunday)[6] == [[6 * 60 + 45, 22 * 60]]
    assert planner.in_week(sunday)[1]["weekdays"] == "6"
    # After midnight it is still the night of the day before.
    late = [items[0], items[1] | {"starts": 60}]
    assert week_windows(late)[1] == [[0, 60], [10 * 60, planner.DAY]]
    # Once in two weeks, by the week of the night and not by the one of the morning.
    turn = [items[0], items[1] | {"weekdays": "6", "every": 2, "since": "2026-01-05"}]
    assert date_windows(turn, 0, ["2026-01-11", "2026-01-12", "2026-01-13"])[0][0] == 10 * 60
    assert date_windows(turn, 0, ["2026-01-04", "2026-01-05", "2026-01-06"])[0][0] == 6 * 60 + 45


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


def rule(weekdays, since="2026-01-05", grace=0, makeup=0):
    return {"since": since, "weekdays": weekdays, "grace": grace, "makeup": makeup}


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


def test_another_day_of_the_week_covers_a_miss():
    gym = [rule("0,2,5", makeup=1)]
    first = ["2026-01-05"]  # Monday, and then nothing on Wednesday.
    waiting = streak(gym, first, [], [], days(4))
    assert (waiting["count"], waiting["owed"], waiting["today"]) == (1, 1, "free")
    assert waiting["recent"][2]["state"] == "owed"
    weekend = [*first, "2026-01-10", "2026-01-09"]
    covered = streak(gym, weekend, [], [], days(8))
    assert (covered["count"], covered["owed"]) == (3, 0)
    assert covered["recent"][2]["state"] == "made"
    # Sunday is the last chance, and on Monday it is over.
    last = streak(gym, [*first, "2026-01-10"], [], [], days(7))
    assert (last["count"], last["today"]) == (2, "due")
    assert streak(gym, [*first, "2026-01-10"], [], [], days(8))["count"] == 1
    # One training covers one miss, and the other needs its own.
    both = streak(gym, [*first, "2026-01-09"], [], [], days(7))
    assert (both["count"], both["owed"], both["today"]) == (2, 1, "due")
    # One of before also covers, and without the option nothing does.
    assert streak(gym, ["2026-01-05", "2026-01-06"], [], [], days(8))["recent"][2]["state"] == "made"
    assert streak([rule("0,2,5")], weekend, [], [], days(8))["count"] == 2


WEEK_OF_THE_SHIFT = [f"2026-01-{day:02d}" for day in range(5, 12)]
COMMON_WEEK = [f"2026-01-{day:02d}" for day in range(12, 19)]


def shift_routine():
    """Works from Monday to Friday. Once in three weeks also on Sunday, and Tuesday of that week is off."""
    return [
        item("sleep", 23, 7),
        item("work", 8, 20, "0,1,2,3,4"),
        item("work", 8, 20, "6", mark="extra", every=3, since="2026-01-07"),
        item("other", 0, 0, "1", mark="off", every=3, since="2026-01-07", cancels="work"),
    ]


def test_what_happens_every_so_many_weeks_is_only_in_its_week():
    items = shift_routine()
    assert [planner.is_turn(items[2], day) for day in ("2026-01-05", "2026-01-11", "2026-01-12", "2026-01-26", "2025-12-15")] == [
        True, True, False, True, False,
    ]  # fmt: skip
    days = lambda dates: {one["mark"]: one["weekdays"] for one in planner.in_week(items, dates)}  # noqa: E731
    assert days(None) == days(COMMON_WEEK) == {"sleep": "0,1,2,3,4,5,6", "work": "0,1,2,3,4"}
    assert days(WEEK_OF_THE_SHIFT) == {"sleep": "0,1,2,3,4,5,6", "work": "0,2,3,4", "extra": "6"}
    around = ["2026-01-05", "2026-01-06", "2026-01-07"]
    assert date_windows(items, 1, around) == [[420, 1380]]  # The day off.
    # The person says that this time there is no day off.
    kept = item("other", 0, 0, "", mark="x", day="2026-01-06", replaces="off")
    assert date_windows([*items, kept], 1, around) == [[420, 480], [1200, 1380]]


def test_the_week_of_the_shift_is_planned_apart():
    items, subjects = shift_routine(), [subject("a", 4), subject("b", 2, 1)]
    usual = settle([], plan(ROUTINE, items, subjects, []), 0)
    blocks = [block | {"fixed": 0, "gone": 0} for block in usual]
    by_hand = {"mark": "m1", "weekday": 6, "start": 600, "minutes": 60, "subject": "a", "kind": "study", "fixed": 1, "gone": 0}
    assert planner.week_of(ROUTINE, items, subjects, blocks, 90, COMMON_WEEK) is None
    week = planner.week_of(ROUTINE, items, subjects, [*blocks, by_hand], 90, WEEK_OF_THE_SHIFT)
    spent = minutes_by(week, "weekday")
    assert "m1" not in {block["mark"] for block in week}  # The shift is in its place.
    assert spent[1] > minutes_by(usual, "weekday")[1] and spent[6] < minutes_by(usual, "weekday")[6]
    assert len({(block["mark"], block["weekday"]) for block in week}) == len(week)


def test_one_day_or_another_and_no_study_after_it():
    match = item("sport", 15, 23, "3,4", mark="d", usual=3, closes=1) | {"ends": 18 * 60}
    items = [item("sleep", 23, 7), match]
    windows = week_windows(items)
    assert windows[3] == [[420, 900]] and windows[4] == [[420, 1380]]
    # This time it was on Friday.
    changes = [
        item("sport", 15, 15, "", mark="d|1", day="2026-01-08", replaces="d"),
        item("sport", 15, 18, "", mark="d|2", day="2026-01-09", replaces="d", closes=1),
    ]
    dates = ["2026-01-07", "2026-01-08", "2026-01-09", "2026-01-10"]
    assert date_windows([*items, *changes], 3, dates) == [[420, 1380]]
    assert date_windows([*items, *changes], 4, dates[1:]) == [[420, 900]]
    # What ends after midnight closes its own day, and not the next one.
    late = [item("sleep", 3, 9, "6"), item("sport", 20, 1, "5", closes=1)]
    assert week_windows(late)[6][0] == [60, 180]
