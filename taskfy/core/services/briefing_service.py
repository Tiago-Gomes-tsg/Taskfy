"""What the assistant tells when the day starts: tasks, appointments, mail, bills, workout, weather and what to study.

It is made of plain rules, without any AI. celular/src/resumo.js says the same words on the phone, and
celular/testes/resumo.test.js compares both.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from taskfy.core.cyber.lessons import LESSONS
from taskfy.core.errors import IntegrationUnavailableError, TaskfyError
from taskfy.core.persona import NAME_SETTING, clean_name
from taskfy.core.text import fold
from taskfy.core.time_utils import WEEKDAYS, is_whole_day, local_now, to_local, when_of
from taskfy.integrations.forecast import Forecast

if TYPE_CHECKING:
    from taskfy.integrations.google.calendar_service import Event
    from taskfy.integrations.google.gmail_service import Mail

LONGEST_NAME = 70
BILLS_AHEAD = 3  # Days.


@dataclass(frozen=True, slots=True)
class Line:
    key: str  # tasks, agenda, mail, bills, gym, weather or study
    text: str
    spoken: bool = True  # A hint about what is missing is only written.


@dataclass(frozen=True, slots=True)
class GoogleDay:
    """What came from the Google account. In the place of what did not come there is a problem to show."""

    events: list[Event] | None = None
    mails: list[Mail] | None = None
    agenda_problem: str = ""
    mail_problem: str = ""


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _when(day: date, today: date) -> str:
    """The weekday when it is near, or the date."""
    return WEEKDAYS[day.weekday()] if abs((today - day).days) < 7 else f"{day:%d/%m}"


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


def agenda_text(events: list[Event], now: datetime) -> str:
    today = [event for event in events if event.on(now.date())]
    if not today:
        return "Nenhum compromisso na agenda hoje."
    whole = [event for event in today if event.all_day]
    timed = [event for event in today if not event.all_day]
    left = [event for event in timed if event.end > now]
    parts = []
    if left:
        still = "ainda tem" if len(left) < len(timed) else "tem"
        parts.append(f"Você {still} {_count(len(left), 'compromisso', 'compromissos')} hoje.")
        running = next((event for event in left if event.start <= now), None)
        following = next((event for event in left if event.start > now), None)
        if running:
            until = f", até as {running.end:%H:%M}" if running.end.date() == now.date() else ""
            parts.append(f"{_name(running.title)} está acontecendo{until}.")
        if following:
            which = "Depois vem" if running else "É" if len(left) == 1 else "O próximo é"
            parts.append(f"{which} {_name(following.title)}, às {following.start:%H:%M}.")
    elif timed:
        parts.append("O compromisso de hoje já passou." if len(timed) == 1 else "Os compromissos de hoje já passaram.")
    if whole:
        more = f" e mais {len(whole) - 1}" if len(whole) > 1 else ""
        parts.append(f"Hoje o dia todo: {_name(whole[0].title)}{more}.")
    return " ".join(parts)


def mail_text(mails: list[Mail]) -> str:
    if not mails:
        return "Nenhum e-mail importante sem ler."
    first = f"{_name(mails[0].sender)}: {_name(mails[0].subject)}."
    if len(mails) == 1:
        return f"Você tem 1 e-mail importante sem ler, de {first}"
    return f"Você tem {len(mails)} e-mails importantes sem ler. O mais novo é de {first}"


class BriefingService:
    def __init__(self, *, tasks, money, money_lock, gym, cards, books, security, profile, world, settings, google_calendar, gmail):
        self.google_calendar, self.gmail = google_calendar, gmail
        self.tasks, self.money, self.gym, self.cards, self.books = tasks, money, gym, cards, books
        self.money_lock = money_lock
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

    def google_day(self) -> GoogleDay:
        """The appointments and the important mail, of what is connected. It may take seconds and never fails."""
        found = {}
        for part, key, look in (
            ("calendar", "events", self.google_calendar.events),
            ("mail", "mails", self.gmail.important),
        ):
            if not self.gmail.auth.can(part):
                continue
            try:
                found[key] = look()
            except TaskfyError as exc:
                found["agenda_problem" if part == "calendar" else "mail_problem"] = str(exc)
        return GoogleDay(**found)

    def lines(
        self,
        weather: Forecast | None = None,
        problem: str = "",
        now: datetime | None = None,
        google: GoogleDay | None = None,
    ) -> list[Line]:
        now = now or local_now()
        makers: tuple[Callable[[], Line | None], ...] = (
            lambda: self._tasks(now),
            lambda: self._agenda(google, now),
            lambda: self._mail(google),
            lambda: self._bills(now),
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
                today.append((task, to_local(when_of(task))))
        if not late and not today:
            return Line("tasks", "Nenhuma tarefa vence hoje.")
        behind = _count(len(late), "atrasada", "atrasadas")
        if not today:
            total = _count(len(late), "tarefa atrasada", "tarefas atrasadas")
            return Line("tasks", f"Nada vence hoje, mas você tem {total}. Comece por {_name(late[0].title)}.")
        text = f"Você tem {_count(len(today), 'tarefa', 'tarefas')} para hoje" + (f" e {behind}" if late else "")
        first, due = next((item for item in today if item[1] >= now), today[0])
        hour = "" if is_whole_day(due) else f", às {due:%H:%M}"
        which = "É" if len(today) == 1 and not late else "A primeira de hoje é" if first is today[0][0] else "A próxima é"
        return Line("tasks", f"{text}. {which} {_name(first.title)}{hour}.")

    def _agenda(self, google: GoogleDay | None, now: datetime) -> Line | None:
        if google and google.events is not None:
            return Line("agenda", agenda_text(google.events, now))
        if google and google.agenda_problem:
            return Line("agenda", google.agenda_problem, spoken=False)
        return Line("agenda", "Vendo a agenda…", spoken=False) if self.gmail.auth.can("calendar") else None

    def _mail(self, google: GoogleDay | None) -> Line | None:
        if google and google.mails is not None:
            return Line("mail", mail_text(google.mails))
        if google and google.mail_problem:
            return Line("mail", google.mail_problem, spoken=False)
        return Line("mail", "Vendo os e-mails…", spoken=False) if self.gmail.auth.can("mail") else None

    def _bills(self, now: datetime) -> Line | None:
        """Only names: the amounts are not said aloud."""
        today, waiting = now.date(), self.money.bills()
        if self.money_lock.on():
            near = waiting and (date.fromisoformat(waiting[0].due) - today).days <= BILLS_AHEAD
            return Line("bills", "Você tem contas para ver em Finanças.") if near else None
        late = [bill for bill in waiting if bill.due < today.isoformat()]
        due = [bill for bill in waiting if bill.due == today.isoformat()]
        if late:
            text = f"Você tem {_count(len(late), 'conta atrasada', 'contas atrasadas')}"
            if due:
                text += f" e {_count(len(due), 'que vence', 'que vencem')} hoje"
            return Line("bills", f"{text}. Comece por {_name(late[0].title)}.")
        if due:
            if len(due) == 1:
                return Line("bills", f"A conta {_name(due[0].title)} vence hoje.")
            return Line("bills", f"{len(due)} contas vencem hoje. A primeira é {_name(due[0].title)}.")
        if not waiting or (days := (date.fromisoformat(waiting[0].due) - today).days) > BILLS_AHEAD:
            return None
        return Line("bills", f"A próxima conta é {_name(waiting[0].title)}, {'amanhã' if days == 1 else f'em {days} dias'}.")

    def _gym(self, now: datetime) -> Line | None:
        if not any(workout.days for workout in self.gym.workouts()):
            return None
        done = sum(len(sets) for sets in self.gym.today().values())
        if end := self.gym.end_of(now.date()):
            name = next((_name(item.name) for item in self.gym.workouts() if item.id == end.workout_id), "o treino")
            return Line("gym", f"Você finalizou {name} hoje, com {_count(done, 'série', 'séries')}.")
        swap = self.gym.swap_of(now.date())
        again = f", para repor o de {_when(date.fromisoformat(swap.makes_up), now.date())}" if swap and swap.makes_up else ""
        if workout := self.gym.workout_for(now.date()):
            if done:
                return Line("gym", f"Você já fez {_count(done, 'série', 'séries')} hoje. O treino é {_name(workout.name)}{again}.")
            size = len(self.gym.items(workout.id))
            return Line("gym", f"Hoje é dia de {_name(workout.name)}" + (f", com {_count(size, 'exercício', 'exercícios')}" if size else "") + f"{again}.")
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
