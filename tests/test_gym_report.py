"""The report of the gym and the assessment of the body. Every number is invented."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services import gym_report
from taskfy.core.services.gym_report import beside, period, period_title
from taskfy.core.time_utils import local_today
from taskfy.integrations.agents.tools_server import ToolBox


@pytest.fixture
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


def _set(services, exercise: int, day: date, clock: time, reps: int = 10, weight: float = 20) -> None:
    moment = datetime.combine(day, clock).astimezone().isoformat(timespec="seconds")
    services.gym_service.gym.save_set(None, exercise_id=exercise, workout_id=None, reps=reps, weight=weight, drops="", done_at=moment)


def test_periods():
    assert period("week", date(2027, 1, 3)) == (date(2026, 12, 28), date(2027, 1, 3))
    assert period("month", date(2024, 2, 10)) == (date(2024, 2, 1), date(2024, 2, 29))
    assert period("year", date(2026, 5, 5)) == (date(2026, 1, 1), date(2026, 12, 31))
    assert beside("month", date(2026, 1, 31), 1) == date(2026, 2, 1)
    assert beside("week", date(2027, 1, 3), -1) == date(2026, 12, 27)
    assert period_title("month", date(2026, 3, 1)) == "março de 2026"
    assert period_title("day", date(2026, 12, 30)) == "quarta, 30/12/2026"


def test_the_period_before_is_counted_up_to_the_same_point(services, monkeypatch):
    today = date(2026, 6, 10)  # A Wednesday.
    monkeypatch.setattr(gym_report, "local_today", lambda: today)
    bench = services.gym_service.save_exercise("Aparelho azul", "Peito")
    for day, weight in ((date(2026, 6, 2), 20), (date(2026, 6, 5), 25), (date(2026, 6, 9), 30)):
        _set(services, bench, day, time(9), weight=weight)
        _set(services, bench, day, time(9, 30), weight=weight)
    report = services.gym_report.report("week")
    assert (report.totals.days, report.totals.sets, report.totals.volume, report.totals.minutes) == (1, 2, 600, 30)
    assert (report.before.sets, report.partial) == (2, True)  # The one on Friday would not be fair.
    assert services.gym_report.report("week", date(2026, 6, 3)).totals.sets == 4
    month = services.gym_report.report("month")
    assert month.totals.sets == 6 and dict(month.bars)["9"] == 2 and len(month.bars) == 30
    assert [title for _day, title in month.records] == ["Aparelho azul: 30 kg"]
    assert dict(services.gym_report.report("year").bars)["jun"] == 6
    assert "Nenhuma série neste período." in services.gym_report.report("day").lines()


def test_an_assessment(services):
    body, today = services.body_service, local_today()
    before = today - timedelta(days=40)
    body.save({"height": 170, "weight": 80, "fat": 20}, before, " Nota de teste ")
    body.save({"weight": 78, "fat": 19, "fold_belly": 20, "fold_thigh": 15})
    assert body.days() == [today, before] and body.notes() == {before: "Nota de teste"}
    assert body.calculated(today) == [("IMC", "27"), ("Massa de gordura", "14,8 kg"), ("Massa magra", "63,2 kg"), ("Soma de 2 dobras", "35 mm")]
    assert f"Peso: 78 kg (−2 kg desde {before:%d/%m/%Y})" in body.day_lines(today)
    body.save({"fat": None}, before, "")
    assert body.sheet(before) == {"height": 170, "weight": 80} and not body.notes()
    with pytest.raises(ValidationError):
        body.save({}, before)
    body.remove_day(before)
    assert body.days() == [today]


def test_the_agent_reads_and_writes_the_body(services):
    tools = ToolBox(services)
    said = tools.anotar_corpo([{"medida": "peso", "valor": 71.5}, {"medida": "VO₂ máximo", "valor": 40}], "2026-01-05", "Laudo inventado")
    assert "Peso: 71,5 kg" in said and "Observações: Laudo inventado" in said
    with pytest.raises(ValidationError, match="Dobras cutâneas: Dobra do tríceps"):
        tools.anotar_corpo([{"medida": "Aura", "valor": 1}])
    assert "71,5 kg" in tools.ver_relatorio("corpo", dia="2026-01-05")
    assert tools.ver_relatorio("corpo", medida="Peso") == "Peso\n05/01/2026: 71,5 kg"
    assert "Peso: 71,5 kg" in tools.ver_relatorio("academia", "mes", "2026-01-20")
    tools.anotar_corpo([{"medida": "Peso"}], "2026-01-05")
    assert "Peso" not in tools.ver_relatorio("corpo")


def test_the_screens(services):
    from taskfy.ui.components.body_view import BodyView
    from taskfy.ui.pages.gym_page import GymPage
    from taskfy.ui.pages.reports_page import ReportsPage

    app = QApplication.instance() or QApplication([])
    today = local_today()
    bench = services.gym_service.save_exercise("Aparelho azul", "Peito")
    page = GymPage(services)
    page.open_view("report")  # Without anything yet.
    for days in range(0, 80, 8):
        _set(services, bench, today - timedelta(days=days), time(9), weight=20 + days % 3)
        services.body_service.save({"weight": 70 + days % 5}, today - timedelta(days=days), "Nota" if days else None)
    for kind, _title in gym_report.KINDS:
        page._see_report(kind, None)
        page._see_report(kind, today - timedelta(days=30))
    page.open_view("body")
    [view] = page.findChildren(BodyView)[-1:]
    view.see_day(today)
    view.edit(today)
    asked = []
    reports = ReportsPage(services)
    reports.gym_requested.connect(lambda: asked.append(True))
    reports.refresh()
    assert "1 dia treinado" in reports.gym.text() or "2 dias treinados" in reports.gym.text()
    reports.gym_requested.emit()
    assert asked
    page.close()
    app.processEvents()
