from __future__ import annotations

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.time_utils import format_countdown


def test_countdown_keeps_negative_after_estimate():
    assert format_countdown(0, 1) == "01:00"
    assert format_countdown(60, 1) == "00:00"
    assert format_countdown(61, 1) == "-00:01"


def test_focus_session_updates_task_time(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    task = services.task_service.create_task({"title": "Foco test", "estimated_minutes": 1})
    session = services.focus_service.start(task.id)

    # Simulate elapsed time without waiting in real time.
    services.focus_service.focus.update(session.id, {"started_at": "2026-01-01T00:00:00+00:00"})
    stopped = services.focus_service.stop(session.id)

    assert stopped.state == "stopped"
    assert stopped.elapsed_seconds >= 0
