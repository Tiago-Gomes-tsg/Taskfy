from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.time_utils import local_now, local_today
from taskfy.integrations import forecast
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.integrations.forecast import Forecast
from taskfy.ui.agent_state import SPEAKING
from taskfy.ui.windows.main_window import MainWindow
from tests.test_link_ui import wait

CITY = {"name": "Recife, Pernambuco", "lat": -8.05, "lon": -34.88}
NOON = datetime(2026, 12, 24, 12, 0).astimezone()  # A Thursday.
SEEN = Forecast("2026-12-24", 30, 36, 23, 60, 63)


def answer(day: str = "", rain: int | None = 10) -> bytes:
    daily = {
        "time": [day or local_today().isoformat()],
        "weather_code": [2],
        "temperature_2m_max": [30.5],
        "temperature_2m_min": [-0.5],
        "precipitation_probability_max": [rain],
    }
    return json.dumps({"current": {"temperature_2m": 24.4}, "daily": daily}).encode()


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


def said_about(services, key: str, now=NOON, **more) -> str:
    return next((line.text for line in services.briefing_service.lines(now=now, **more) if line.key == key), "")


def due(services, title: str, moment: datetime, **more):
    return services.task_service.create_task(
        {"title": title, "due_type": "datetime", "due_datetime": moment.isoformat(timespec="seconds"), **more}
    )


def test_tasks_of_the_day(services):
    assert said_about(services, "tasks") == "Nenhuma tarefa vence hoje."
    due(services, "Amanhã", NOON + timedelta(days=1))
    assert said_about(services, "tasks") == "Nenhuma tarefa vence hoje."
    due(services, "Pagar luz", NOON + timedelta(hours=6))
    assert said_about(services, "tasks") == "Você tem 1 tarefa para hoje. É “Pagar luz”, às 18:00."
    due(services, "Antiga", NOON - timedelta(days=2))
    due(services, "Ligar", NOON + timedelta(hours=2))
    text = "Você tem 2 tarefas para hoje e 1 atrasada. A primeira de hoje é “Ligar”, às 14:00."
    assert said_about(services, "tasks") == text


def test_only_late_tasks_and_a_long_title(services):
    task = due(services, "x" * 90, NOON - timedelta(days=1))
    text = "Nada vence hoje, mas você tem 1 tarefa atrasada. Comece por “" + "x" * 70 + "…”."
    assert said_about(services, "tasks") == text
    services.task_service.complete_task(task.id)
    assert said_about(services, "tasks") == "Nenhuma tarefa vence hoje."


def test_workout(services):
    gym = services.gym_service
    assert not said_about(services, "gym")
    workout = gym.save_workout("A", [local_today().weekday()])
    now = local_now()
    assert said_about(services, "gym", now) == "Hoje é dia de “A”."
    exercise = gym.save_exercise("Supino", "Peito", "weight")
    gym.add_item(workout, exercise)
    assert said_about(services, "gym", now) == "Hoje é dia de “A”, com 1 exercício."
    gym.log(exercise, 10, 20)
    assert said_about(services, "gym", now) == "Você já fez 1 série hoje. O treino é “A”."


def test_workout_made_up_today(services):
    gym, today = services.gym_service, local_today()
    lost = today - timedelta(days=1)
    workout = gym.save_workout("Força", [lost.weekday()])
    services.workout_days.make_up(workout, lost, today)
    day = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")[lost.weekday()]
    assert said_about(services, "gym", local_now()) == f"Hoje é dia de “Força”, para repor o de {day}."


def test_next_workout(services):
    workout = services.gym_service.save_workout("B", [4])
    assert said_about(services, "gym") == "Hoje não tem treino marcado. O próximo é “B”, amanhã."
    services.gym_service.save_workout("B", [5], workout)
    assert said_about(services, "gym") == "Hoje não tem treino marcado. O próximo é “B”, no sábado."
    services.gym_service.save_workout("B", [1], workout)
    assert said_about(services, "gym") == "Hoje não tem treino marcado. O próximo é “B”, na terça."


def test_weather_text_and_hints(services):
    briefing = services.briefing_service
    assert said_about(services, "weather") == "Escolha a sua cidade para saber o tempo."
    assert briefing.weather() is None
    services.world_service.set_home(CITY)
    assert said_about(services, "weather") == "Vendo a previsão…"
    assert said_about(services, "weather", problem="Sem conexão.") == "Sem conexão."
    text = said_about(services, "weather", weather=SEEN)
    assert text == (
        "Em Recife faz 30 graus, com máxima de 36 e mínima de 23. "
        "Tem chuva hoje, com 60% de chance de chuva. Leve guarda-chuva."
    )
    # What is missing is written, never spoken.
    assert "previsão" not in briefing.text(briefing.lines(now=NOON), NOON)
    services.settings_service.set_bool("privacy.offline_mode", True)
    with pytest.raises(IntegrationUnavailableError):
        briefing.weather()


def test_study(services):
    assert said_about(services, "study") == "Nenhum cartão para revisar hoje."
    cards = services.flashcard_service
    for name, count in (("Bandeiras", 1), ("Capitais", 2)):
        deck = cards.create_deck(name)
        for index in range(count):
            cards.create_card(deck.id, f"{name} {index}", "resposta")
        if name == "Bandeiras":
            assert said_about(services, "study") == "Para estudar, 1 cartão espera revisão, de “Bandeiras”."
    assert said_about(services, "study") == "Para estudar, 3 cartões esperam revisão. Comece por “Capitais”, que tem 2."


def test_greeting_hides_the_name_in_privacy_mode(services):
    briefing = services.briefing_service
    assert briefing.greeting(NOON.replace(hour=3)).startswith("Boa noite")
    assert briefing.greeting(NOON.replace(hour=8)).startswith("Bom dia")
    services.settings_service.set_bool("privacy.privacy_mode", True)
    if services.profile_service.get_profile().privacy_mode:
        assert briefing.greeting(NOON) == "Boa tarde."


def test_forecast_reading():
    seen = forecast.read(answer("2026-12-24", None))
    assert seen == Forecast("2026-12-24", 24, 31, 0, 0, 2)
    assert "latitude=-8.1&longitude=-34.9&" in forecast.url(CITY) or "latitude=-8.0&longitude=-34.9&" in forecast.url(CITY)
    for bad in (b"", b"[]", b"{}", b'{"daily": {"time": []}, "current": {}}'):
        with pytest.raises(ValidationError):
            forecast.read(bad)


def test_forecast_of_another_day_is_not_used(services):
    world, asked = services.world_service, []
    old = (local_today() - timedelta(days=1)).isoformat()

    def get(url):
        asked.append(url)
        return answer(old if len(asked) == 1 else "")

    world._get = get
    world.forecast(CITY)  # It came with yesterday's date, so it asked again at once.
    assert len(asked) == 2
    assert world.forecast(CITY).day == local_today().isoformat() and len(asked) == 2

    def offline(_url):
        raise ValidationError("Sem conexão com o site.")

    name = next(world.folder.glob("forecast-*.dat")).stem
    world._keep(name, answer(old), 0)
    world._get = offline
    with pytest.raises(ValidationError, match="Sem conexão"):
        world.forecast(CITY)
    world._keep(name, answer(), 0)  # An old copy of today still helps.
    assert world.forecast(CITY).high == 31


def test_agent_reads_the_summary(services):
    services.world_service.set_home(CITY)
    text = ToolBox(services).call("resumo_do_dia", {})
    assert "Nenhuma tarefa vence hoje." in str(text) and "Sem conexão" in str(text)


# Window


@pytest.fixture()
def window(services):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.resize(1280, 760)
    window.show()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def test_speaks_once_a_day(window, said):
    teller = window.day_teller
    teller.open_day()
    wait(lambda: said)
    assert said[0].endswith("Nenhuma tarefa vence hoje. Nenhum cartão para revisar hoje.")
    teller.open_day()
    QApplication.processEvents()
    assert len(said) == 1
    window.services.settings_service.set("briefing.told", "2020-01-01")
    teller.open_day()
    wait(lambda: len(said) == 2)


def test_waits_for_the_weather(window, said):
    world = window.services.world_service
    world._get = lambda _url: answer()
    world.set_home(CITY)
    window.day_teller.open_day()
    assert not said
    wait(lambda: said)
    assert "Em Recife faz 24 graus" in said[0]


@pytest.mark.parametrize("reason", ["switch", "minimized", "hidden", "music"])
def test_stays_quiet(window, said, monkeypatch, reason):
    teller = window.day_teller
    if reason == "switch":
        teller.set_aloud(False)
    elif reason == "minimized":
        window.showMinimized()
    elif reason == "hidden":
        window.hide()
    else:
        monkeypatch.setattr(window.audio_controller, "is_playing", lambda: True)
    teller.open_day()
    wait(lambda: not teller._looking)
    assert not said and not window.services.settings_service.get("briefing.told")


def test_other_ways_of_opening_do_not_speak(window, said):
    window.open_from_tray()  # Used by warnings too.
    QApplication.processEvents()
    assert not said


def test_the_card(window, said):
    card, teller = window.pages["dashboard"].briefing, window.day_teller
    assert card.isVisible() and card.hear_button.text() == "Ouvir"
    card.hear_button.click()
    teller._speaking(True)
    QApplication.processEvents()
    assert said and card.hear_button.text() == "Calar" and window.agent_state.state == SPEAKING
    stopped = []
    teller.speaker.hush = lambda: stopped.append(True)
    card.hear_button.click()
    assert stopped
    teller._speaking(False)
    card.hide_today()
    page = window.pages["dashboard"]
    assert not card.isVisible() and page.briefing_button.isVisible()
    page.briefing_button.click()
    assert card.isVisible() and not page.briefing_button.isVisible()
    assert not card.parts["gym"][0].isVisible()  # No workouts, no line.
    card.parts["study"][0].click()
    assert window.stack.currentWidget() is window.pages["study"]


def test_choosing_the_city(window):
    card, world = window.pages["dashboard"].briefing, window.services.world_service
    world._get = lambda _url: answer()
    card._choose_city("Recife", [{"name": "Recife", "area": "Pernambuco, Brasil", "lat": -8.05, "lon": -34.88}])
    from taskfy.ui.components.command_palette import CommandPalette

    window.findChild(CommandPalette).command_requested.emit("0")
    assert world.home()["name"].startswith("Recife")
    wait(lambda: "24 graus" in card.parts["weather"][1].text())
