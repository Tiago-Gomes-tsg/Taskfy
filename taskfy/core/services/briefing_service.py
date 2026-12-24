"""What the assistant tells when the day starts: tasks, workout, weather and what to study.

It is made of plain rules, without any AI. celular/src/resumo.js says the same words on the phone, and
celular/testes/resumo.test.js compares both.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from taskfy.core.cyber.lessons import LESSONS
from taskfy.core.errors import IntegrationUnavailableError
from taskfy.core.persona import NAME_SETTING, clean_name
from taskfy.core.text import fold
from taskfy.core.time_utils import WEEKDAYS, is_whole_day, local_now, to_local
from taskfy.integrations.forecast import Forecast

LONGEST_NAME = 70


@dataclass(frozen=True, slots=True)
class Line:
    key: str  # tasks, gym, weather or study
    text: str
    spoken: bool = True  # A hint about what is missing is only written.


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _name(text: str) -> str:
    text = " ".join(text.split())
    return f"“{text if len(text) <= LONGEST_NAME else text[:LONGEST_NAME].rstrip() + '…'}”"


def _degrees(value: int) -> str:
    return f"{value} grau" if abs(value) == 1 else f"{value} graus"


def _sky(code: int) -> str:
    for limit, text in (
        (0, "Céu limpo"),
        (2, "Sol com algumas nuvens"),
        (3, "Tempo nublado"),
        (48, "Tem neblina"),
        (57, "Tem garoa"),
        (67, "Tem chuva"),
        (77, "Tem neve"),
        (82, "Tem pancadas de chuva"),
        (86, "Tem neve"),
    ):
        if code <= limit:
            return text
    return "Tem tempestade"


def weather_text(place: str, seen: Forecast) -> str:
    rain = f"{seen.rain}% de chance de chuva"
    ending = f", com {rain}. Leve guarda-chuva." if seen.rain >= 50 else f", com {rain}." if seen.rain >= 20 else "."
    return (
        f"Em {place.split(',')[0]} faz {_degrees(seen.now)}, com máxima de {seen.high} e mínima de {seen.low}. "
        f"{_sky(seen.code)} hoje{ending}"
    )


class BriefingService:
    def __init__(self, *, tasks, gym, cards, books, security, profile, world, settings):
        self.tasks, self.gym, self.cards, self.books = tasks, gym, cards, books
        self.security, self.profile, self.world, self.settings = security, profile, world, settings

    def greeting(self, now: datetime | None = None) -> str:
        now = now or local_now()
        part = "Bom dia" if 5 <= now.hour < 12 else "Boa tarde" if 12 <= now.hour < 18 else "Boa noite"
        profile = self.profile.get_profile()
        name = "" if profile.privacy_mode else profile.name.strip().split(" ")[0]
        return f"{part}, {name}." if name else f"{part}."

    def weather(self) -> Forecast | None:
        """The forecast for the city of the person. None without a city. It may take seconds."""
        place = self.world.home()
        if not place:
            return None
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError("As conexões externas estão desligadas em Configurações.")
        return self.world.forecast(place)

    def lines(self, weather: Forecast | None = None, problem: str = "", now: datetime | None = None) -> list[Line]:
        now = now or local_now()
        makers: tuple[Callable[[], Line | None], ...] = (
            lambda: self._tasks(now),
            lambda: self._gym(now),
            lambda: self._weather(weather, problem),
            self._study,
        )
        return [line for make in makers if (line := make())]

    def text(self, lines: list[Line], now: datetime | None = None) -> str:
        who = f"Aqui é a {clean_name(self.settings.get(NAME_SETTING))}."
        return " ".join([self.greeting(now), who, *(line.text for line in lines if line.spoken)])

    def _tasks(self, now: datetime) -> Line:
        late, today = [], []
        for task in self.tasks.list_tasks(sort_by="due"):
            due = to_local(task.due_datetime or task.end_datetime)
            if not due or task.status in {"done", "archived"}:
                continue
            if due < now:
                late.append(task)
            elif due.date() == now.date():
                today.append((task, due))
        if not late and not today:
            return Line("tasks", "Nenhuma tarefa vence hoje.")
        behind = _count(len(late), "atrasada", "atrasadas")
        if not today:
            total = _count(len(late), "tarefa atrasada", "tarefas atrasadas")
            return Line("tasks", f"Nada vence hoje, mas você tem {total}. Comece por {_name(late[0].title)}.")
        text = f"Você tem {_count(len(today), 'tarefa', 'tarefas')} para hoje" + (f" e {behind}" if late else "")
        first, due = today[0]
        hour = "" if is_whole_day(due) else f", às {due:%H:%M}"
        which = "É" if len(today) == 1 and not late else "A primeira de hoje é"
        return Line("tasks", f"{text}. {which} {_name(first.title)}{hour}.")

    def _gym(self, now: datetime) -> Line | None:
        if not any(workout.days for workout in self.gym.workouts()):
            return None
        done = sum(len(sets) for sets in self.gym.today().values())
        if workout := self.gym.workout_for(now.date()):
            if done:
                return Line("gym", f"Você já fez {_count(done, 'série', 'séries')} hoje. O treino é {_name(workout.name)}.")
            size = len(self.gym.items(workout.id))
            return Line("gym", f"Hoje é dia de {_name(workout.name)}" + (f", com {_count(size, 'exercício', 'exercícios')}." if size else "."))
        for ahead in range(1, 8):
            day = now.date() + timedelta(days=ahead)
            if workout := self.gym.workout_for(day):
                name = WEEKDAYS[day.weekday()]
                when = "amanhã" if ahead == 1 else f"{'no' if day.weekday() > 4 else 'na'} {name}"
                return Line("gym", f"Hoje não tem treino marcado. O próximo é {_name(workout.name)}, {when}.")
        return None

    def _weather(self, seen: Forecast | None, problem: str) -> Line:
        place = self.world.home()
        if not place:
            return Line("weather", "Escolha a sua cidade para saber o tempo.", spoken=False)
        if not seen:
            return Line("weather", problem or "Vendo a previsão…", spoken=False)
        return Line("weather", weather_text(place["name"], seen))

    def _study(self) -> Line:
        decks = sorted(
            (deck for deck in self.cards.list_decks() if deck.due_count), key=lambda deck: (-deck.due_count, fold(deck.name))
        )
        if decks:
            due = sum(deck.due_count for deck in decks)
            waiting = "espera" if due == 1 else "esperam"
            text = f"{_count(due, 'cartão', 'cartões')} {waiting} revisão"
            if len(decks) == 1:
                return Line("study", f"Para estudar, {text}, de {_name(decks[0].name)}.")
            return Line("study", f"Para estudar, {text}. Comece por {_name(decks[0].name)}, que tem {decks[0].due_count}.")
        if book := self.books.last_read():
            return Line("study", f"Para estudar, continue {_name(book.title)}. Você parou em {book.progress_percent}%.")
        learned = self.security.learned()
        following = next((lesson for lesson in LESSONS if lesson.key not in learned), None)
        if learned and following:
            return Line("study", f"Para estudar, a próxima etapa de Segurança é {_name(following.title.split('. ', 1)[-1])}.")
        return Line("study", "Nenhum cartão para revisar hoje.")
