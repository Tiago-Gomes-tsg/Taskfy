from __future__ import annotations

from taskfy.integrations.agents import engines

real_find_program = engines.find_program  # The tests replace it, so that no agent runs.


def test_a_program_is_looked_for_once_for_the_same_screen(monkeypatch):
    looked, now = [], [100.0]
    monkeypatch.setattr(engines, "_found", {})
    monkeypatch.setattr(engines, "_search_program", lambda name: looked.append(name) or "")
    monkeypatch.setattr(engines.time, "monotonic", lambda: now[0])
    assert real_find_program("codex") == real_find_program("codex") == ""
    assert looked == ["codex"]
    now[0] += engines.KEEP_FOUND_SECONDS + 1  # It may have been installed in the meantime.
    real_find_program("codex")
    assert looked == ["codex", "codex"]
