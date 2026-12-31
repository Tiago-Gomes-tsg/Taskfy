from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta

from PySide6.QtCore import QDate, QPoint, QSize, QTime, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QMenu, QWidget

from taskfy.core import planner
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.models.entities import RoutineItem, StudyBlock, StudySession, StudySubject
from taskfy.core.planner import DAY, KINDS, clock, days_of
from taskfy.core.services.schedule_service import (
    EVERY_DAY,
    FOCUS,
    LIMITS,
    TIMES,
    DayItem,
    Either,
    Streak,
    duration,
)
from taskfy.core.time_utils import WEEKDAYS as DAY_NAMES
from taskfy.core.time_utils import format_day, local_today
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import WEEKDAYS, Field, FormDialog, open_form
from taskfy.ui.components.schedule_parts import (
    STATES,
    YES_NO,
    LastDays,
    WeekGrid,
    item_fields,
    night_fields,
    off_fields,
    option_fields,
    time_of,
)
from taskfy.ui.components.widgets import (
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    page_layout,
    refills,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.motion import celebrate
from taskfy.ui.themes import theme

INTERVIEW = (
    "Monte o meu cronograma de estudos no Taskfy. Me entreviste, uma pergunta de cada vez, sobre a minha rotina, "
    "o que eu estudo e o que é o foco agora. Depois monte a semana e as minhas sequências."
)


class SchedulePage(QWidget):
    """The routine, the week of study that comes from it, and the streaks."""

    data_changed = Signal()
    navigate_requested = Signal(str)
    focus_requested = Signal(int)
    review_requested = Signal()
    agent_requested = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.schedule, self.workouts = services.schedule_service, services.workout_days
        self.view = "day"
        self.week = 0  # 0 is what repeats every week, 1 is this week, 2 the next one.
        self.day = local_today()
        self._today = self.day
        self.asking = False  # The interview is open.
        self.later: set[str] = set()  # Questions left for another time.
        self.form: FormDialog | None = None
        self.tabs = tab_bar(
            [
                ("day", "Dia", "list"),
                ("week", "Semana", "calendar"),
                ("routine", "Rotina", "timer"),
                ("subjects", "Matérias", "book"),
                ("streaks", "Sequências", "flame"),
            ],
            self.open_view,
        )
        root = page_layout(self, "Cronograma", *self.tabs.values(), button("Montar com a IA", self.ask_agent, "agent"))
        self.scroll, self.content = scroll_column()
        self.content.setSpacing(10)
        root.addWidget(self.scroll, 1)

    def ask_agent(self) -> None:
        self.agent_requested.emit(INTERVIEW)

    def open_view(self, view: str) -> None:
        self.view, self.asking = view, False
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh()

    def refresh(self) -> None:
        if self._today != local_today():  # The page stayed open during the night.
            self.day = self._today = local_today()
        self.schedule.refresh()
        if self.asking and self.form and self._typing():
            return  # What is being answered does not disappear when another device brings news.
        self._draw()

    def _typing(self) -> bool:
        return self.form.isVisible() and self.form.isAncestorOf(self.focusWidget() or self)

    @refills(lambda page: page.content)
    def _draw(self) -> None:
        place = self.scroll.verticalScrollBar().value()
        self.form = None
        clear_layout(self.content)
        started = bool(self.schedule.items() or self.schedule.subjects())
        for tab in self.tabs.values():
            tab.setVisible(started and not self.asking)
        check_tab(self.tabs, self.view)
        if self.asking:
            self._draw_interview()
        elif not started:
            self._draw_welcome()
        else:
            {
                "day": self._draw_day,
                "week": self._draw_week,
                "routine": self._draw_routine,
                "subjects": self._draw_subjects,
                "streaks": self._draw_streaks,
            }[self.view]()
        self.content.addStretch(1)
        QTimer.singleShot(0, self, lambda: self.scroll.verticalScrollBar().setValue(place))

    def _head(self, text: str, *actions: QWidget) -> None:
        line = row(label(text), *actions)
        line.setStretch(0, 1)
        self.content.addLayout(line)

    def _change(self, action, *values, **named) -> object:
        """Do it and draw again. The answer is told to the person, and so is a refusal."""
        try:
            told = action(*values, **named)
        except TaskfyError as exc:
            toast(self, str(exc))
            return None
        self._saved(told)
        return told

    def _saved(self, told: object = None) -> None:
        if isinstance(told, list):
            told = ". ".join(told)
        if isinstance(told, str) and told:
            toast(self, told)
        self._draw()
        self.data_changed.emit()

    def _form(self, title: str, fields: list[Field], action, confirm_text: str = "Salvar") -> None:
        """A form whose answer goes to `action`. It stays open, with the reason, when it is refused."""
        open_form(self, title, fields, lambda values: self._saved(action(values)), confirm_text)

    # The beginning

    def _draw_welcome(self) -> None:
        empty = EmptyState(
            "O seu tempo, do jeito que ele é",
            "Responda como é a sua rotina e o que você estuda. O cronograma encaixa o estudo no tempo que sobra, cria "
            "as tarefas e acende um foguinho para cada matéria. Tudo pode ser mudado depois.",
            "Começar as perguntas",
        )
        empty.action_requested.connect(self.start_interview)
        self.content.addWidget(empty)

    def start_interview(self) -> None:
        self.asking, self.later = True, set()
        self.scroll.verticalScrollBar().setValue(0)
        self._draw()

    def end_interview(self, view: str = "week") -> None:
        self.asking, self.view = False, view
        self.scroll.verticalScrollBar().setValue(0)
        self._draw()
        if self.schedule.subjects():
            toast(self, self.schedule.summary())

    def _draw_interview(self) -> None:
        waiting = [kind for kind in self.schedule.questions() if kind["key"] not in self.later]
        everyone = [kind for kind in KINDS.values() if kind["base"]]
        leave = button("Terminar depois", lambda: self.end_interview("routine"), "close")
        if waiting:
            kind = waiting[0]
            step = len(everyone) - len(waiting) + 1
            self.content.addLayout(row(label(f"Pergunta {step} de {len(everyone)}", wrap=False), 1, leave))
            self._ask(kind)
        else:
            self.content.addLayout(row(label("Só mais duas coisas", wrap=False), 1, leave))
            self._ask_common()
            self._ask_subjects()

    def _ask(self, kind: dict) -> None:
        always = kind["key"] == "sleep"
        fields = [Field("", "", kind["help"], "note")] if kind["help"] else []
        fields += item_fields(kind["key"])
        form = FormDialog(kind["question"], fields, "Salvar e continuar", "Pular" if always else "Não tenho")
        self.form = form

        def save() -> None:
            try:
                self.schedule.save_item({"kind": kind["key"], **form.values()})
            except TaskfyError as exc:
                form.notice.show_message(str(exc), timeout_ms=0)
                return
            self._draw()

        def refuse() -> None:
            if always:
                self.later.add(kind["key"])
            else:
                self.schedule.answer_no(kind["key"])
            self._draw()

        form.submitted.connect(save)
        form.cancelled.connect(refuse)
        self.content.addLayout(row(1, form, 1))

    def _ask_common(self) -> None:
        frame, layout = card("Tem mais alguma coisa na sua semana?")
        layout.addWidget(label("Escolha o que existe na sua rotina, ou “Outra coisa” para escrever com as suas palavras."))
        self._kind_buttons(layout)
        if items := self.schedule.items():
            layout.addWidget(label("Já está na rotina: " + ", ".join(dict.fromkeys(item.title for item in items)) + "."))
        self.content.addWidget(frame)

    def _kind_buttons(self, layout) -> None:
        kinds = [kind for kind in KINDS.values() if not kind["base"]]
        for first in range(0, len(kinds), 4):
            line = row(spacing=6)
            for kind in kinds[first : first + 4]:
                line.addWidget(button(kind["name"], lambda k=kind["key"]: self.add_item(k), kind["icon"]))
            line.addStretch(1)
            layout.addLayout(line)
        extra = row(button("Noite sem hora para dormir", self.add_night, "lamp"), spacing=6)
        if self.schedule.items():
            extra.addWidget(button("Folga ou escala", self.add_day_off, "calendar"))
        extra.addStretch(1)
        layout.addLayout(extra)

    def _ask_subjects(self) -> None:
        frame, layout = card("O que você estuda?")
        layout.addWidget(
            label("Coloque uma matéria de cada vez. A que estiver em Foco ganha mais tempo, e as outras ficam menores.")
        )
        for subject in self.schedule.subjects():
            layout.addLayout(self._subject_line(subject))
        done = button("Ver o meu cronograma", self.end_interview, "check", primary=True)
        done.setEnabled(bool(self.schedule.subjects()))
        layout.addLayout(row(button("Adicionar matéria", self.edit_subject, "plus"), 1, done))
        self.content.addWidget(frame)

    # A day

    def _draw_day(self) -> None:
        self._draw_fires()
        today = local_today()
        self.content.addLayout(
            row(
                button("", lambda: self.go_to(self.day - timedelta(days=1)), "left", tooltip="Dia anterior"),
                button("", lambda: self.go_to(self.day + timedelta(days=1)), "right", tooltip="Próximo dia"),
                label(self._day_title(), "SectionTitle", wrap=False),
                *([button("Hoje", lambda: self.go_to(today))] if self.day != today else []),
                1,
                *([button("Saí tarde", self.leave_late, "timer")] if self.day == today and self.schedule.began_today() else []),
                *(
                    [button("Surgiu um compromisso", self.add_date, "plus")]
                    if self.day >= today
                    else []
                ),
                *(
                    [button("Estudei fora do plano", self.record, "check")]
                    if self.day <= today and self.schedule.subjects()
                    else []
                ),
            )
        )
        if not self.schedule.subjects():
            self._draw_missing("Falta dizer o que você estuda", "Adicionar matéria", self.edit_subject)
        elif self.schedule.questions():
            self._draw_missing("Ainda há perguntas sobre a sua rotina", "Responder", self.start_interview)
        if self.day >= today and self.schedule.paused(self.day):
            self.content.addWidget(label("Este dia está em pausa: não há estudo e nenhuma sequência se perde."))

        self._draw_either([one for one in self.schedule.either(self.day) if self.day in one.days])
        sessions = self.schedule.agenda(self.day)
        parts = [(item.first, 0, item) for item in self.schedule.day_items(self.day)]
        parts += [(item.start, 1, item) for item in sessions]
        following = next((item.mark for item in sessions if not item.done_at and not item.skipped_at), "")
        for _start, _order, item in sorted(parts, key=lambda part: part[:2]):
            if isinstance(item, StudySession):
                self.content.addWidget(self._session_card(item, item.mark == following))
            else:
                self.content.addWidget(self._item_line(item))
        if not any(part.kind == "gym" for part in self.schedule.day_items(self.day)) and (workout := self.workouts.about(self.day)):
            self.content.addWidget(label(f"Academia: {workout}, sem horário marcado."))
        for title, other in self.schedule.days_off(self.day):
            self.content.addWidget(label(f"{title}: neste dia não tem {other}."))
        for item in self.schedule.called_off(self.day):
            undo = button("Desfazer", lambda i=item.id: self._change(self.schedule.undo_date, i))
            self.content.addLayout(row(label(f"{item.title}: neste dia não tem", wrap=False), undo, 1))
        if not sessions:
            self.content.addWidget(label("Nenhum estudo marcado para este dia. Descansar também faz parte."))

    def _draw_either(self, found: list[Either]) -> None:
        """What is on one day or another asks which one it is, until the week ends."""
        for one in found:
            if one.days[-1] < local_today():
                continue
            line = row(label(f"{one.item.title} nesta semana:", "", wrap=False), spacing=6)
            for day in one.days:
                name = f"{DAY_NAMES[day.weekday()]}, {day:%d/%m}"
                act = lambda d=day, i=one.item.id: self._change(self.schedule.choose, i, d)  # noqa: E731
                line.addWidget(button(name, act, "check" if day == one.chosen else "", primary=day == one.chosen))
            act = lambda d=one.days[0], i=one.item.id: self._change(self.schedule.choose, i, d, False)  # noqa: E731
            line.addWidget(button("Não tem", act, "" if one.chosen else "check", primary=not one.chosen))
            line.addStretch(1)
            frame, _layout = card("", line)
            self.content.addWidget(frame)

    def _day_title(self) -> str:
        near = format_day(self.day)
        full = f"{DAY_NAMES[self.day.weekday()]}, {self.day:%d/%m}"
        return f"{near.capitalize()}, {full}" if near in ("hoje", "amanhã", "ontem") else full.capitalize()

    def _draw_missing(self, text: str, action_text: str, action) -> None:
        frame, _layout = card("", row(label(text, "", wrap=False), 1, button(action_text, action, primary=True)))
        self.content.addWidget(frame)

    def go_to(self, day: date) -> None:
        self.day = day
        self.refresh()

    def _draw_fires(self) -> None:
        found = self.schedule.streaks()
        if not found:
            return
        frame, layout = card()
        for first in range(0, len(found), 5):
            line = row(spacing=18)
            for item in found[first : first + 5]:
                line.addLayout(self._fire(item))
            line.addStretch(1)
            layout.addLayout(line)
        self.content.addWidget(frame)

    def _fire(self, item: Streak, about: str = ""):
        flame = QLabel()
        role = "secondary" if item.today == "done" else "muted" if item.today == "free" or not item.count else "primary"
        flame.setPixmap(icon("flame", role).pixmap(QSize(24, 24)))
        text = f"{item.title}: {STATES[item.today]}"
        count = label(str(item.count), "SectionTitle", wrap=False)
        for part in (flame, count):
            part.setToolTip(text)
            part.setAccessibleName(f"{item.title}, {_days(item.count)} seguidos, {STATES[item.today]}")
        return row(flame, count, label(about or item.title, wrap=False), spacing=5)

    def _item_line(self, part: DayItem) -> QWidget:
        """The routine in one thin line, so that the studies are what one sees."""
        when = f"{clock(part.first % DAY)} às {clock(part.last % DAY)}"
        if part.first < 0:
            when = f"até {clock(part.last)}"
        elif part.last > DAY:
            when = f"desde {clock(part.first)}"
        about = []
        free_night = part.kind == "sleep" and part.item.loose
        if free_night:
            about.append("sem estudo")
        elif part.item.loose:
            when = f"{clock(part.first % DAY)} a {clock(part.last % DAY)}"
            about.append("em algum momento")
        if part.first >= 0 and part.start != part.first:
            verb = "desacelera" if part.kind == "sleep" else "começa a se arrumar" if part.item.ready else "sai"
            about.append(f"{verb} às {clock(part.start % DAY)}")
        if part.item.coming and part.kind != "sleep":
            about.append(f"volta às {clock(part.end % DAY)}")
        if part.item.spare:
            about.append(f"folga de {duration(part.item.spare)}")
        workout = self.workouts.about(self.day) if part.kind == "gym" else ""
        if workout:
            about.insert(0, workout)
        if part.changed and not (workout and self.workouts.mark(self.day)):
            about.append("só neste dia")
        line = QWidget()
        actions = []
        if self.day >= local_today():
            menu = button("", lambda: None, "more", tooltip=f"Mudar {part.title} neste dia")
            menu.clicked.connect(lambda: self._item_menu(part, menu))
            actions = [menu]
        layout = row(label(when, wrap=False), label(part.title, "", wrap=False), label(", ".join(about), wrap=False), 1, *actions)
        layout.itemAt(0).widget().setFixedWidth(104)
        layout.setContentsMargins(16, 0, 12, 0)
        line.setLayout(layout)
        return line

    def _item_menu(self, part: DayItem, source: QWidget) -> None:
        item = part.item
        menu = QMenu(self)
        menu.addAction("Outro horário só neste dia", lambda: self.change_date(part))
        if part.changed:
            menu.addAction("Voltar ao de sempre", lambda: self._change(self.schedule.undo_date, item.id))
        if not item.day or item.replaces:
            menu.addAction("Neste dia não tem", lambda: self._change(self.schedule.change_date, item.id, self.day))
        if not item.day:
            menu.addAction("Mudar em todas as semanas", lambda: self.edit_item(item))
        menu.exec(source.mapToGlobal(QPoint(0, source.height())))

    def change_date(self, part: DayItem) -> None:
        self._form(
            f"{part.title} em {self.day:%d/%m}",
            [
                Field("starts", "Começa às", time_of(part.first), "time"),
                Field("ends", "Termina às", time_of(part.last), "time"),
                Field("", "", "Só este dia muda. Se um estudo ficar no caminho, ele acha outro lugar.", "note"),
            ],
            lambda values: self.schedule.change_date(part.item.id, self.day, values["starts"], values["ends"]),
        )

    def leave_late(self) -> None:
        began = self.schedule.began_today()
        now = QTime.currentTime()
        at = max(now.hour() * 60 + now.minute(), began[0].last % DAY) if began[0].last < DAY else began[0].last % DAY

        def save(values: dict) -> object:
            return self.schedule.leave_late(values["item"], values["at"]) or "Nenhum estudo precisou mudar."

        self._form(
            "Saí tarde",
            [
                Field("item", "De onde", began[0].item.id, "choice", options=tuple((one.title, one.item.id) for one in began)),
                Field("at", "Que horas acabou", time_of(at), "time"),
                Field("", "", "Os estudos de hoje vão para depois. O que não couber acha outro dia.", "note"),
            ],
            save,
        )

    def add_date(self) -> None:
        self._form(
            "Surgiu um compromisso",
            [
                Field("title", "O que é", limit=60, hint="Ex.: dentista"),
                Field("day", "Dia", self.day.isoformat(), "date"),
                Field("starts", "Começa às", time_of(14 * 60), "time"),
                Field("ends", "Termina às", time_of(15 * 60), "time"),
            ],
            lambda values: self.schedule.add_date(
                values["title"], date.fromisoformat(values["day"]), values["starts"], values["ends"]
            ),
            "Adicionar",
        )

    def _session_card(self, item: StudySession, following: bool) -> QWidget:
        title = self.schedule.title_of(item)
        subject = next((s for s in self.schedule.subjects() if s.id == item.subject_id), None)
        late = item.day < local_today().isoformat()
        state = "feito" if item.done_at else "pulado" if item.skipped_at else "não feito" if late else ""
        about = [f"{clock(item.start)} às {clock(item.start + item.minutes)}", duration(item.minutes)]
        if item.done_at and item.done_minutes and item.done_minutes != item.minutes:
            about[1] = f"{duration(item.done_minutes)} estudados"
        if item.mark.startswith("x") or item.kind == "gym":
            about = [duration(item.done_minutes)] if item.kind != "gym" else []
        if item.day != item.planned_day:
            about.append(f"era {format_day(date.fromisoformat(item.planned_day))}")
        if state:
            about.append(state)
        heading = label(title, "SectionTitle", wrap=False)
        actions = []
        if item.done_at or item.skipped_at:
            actions.append(button("Desfazer", lambda: self._change(self.schedule.reopen, item.mark)))
        else:
            if item.day == local_today().isoformat():
                if item.kind == "cards":
                    actions.append(button("Revisar", self.review_requested.emit, "cards"))
                else:
                    actions.append(button("Focar", lambda: self.start_focus(item.mark), "play"))
            if item.day <= local_today().isoformat():
                done = button("Feito", lambda: self.finish(item.mark, done), "check", primary=following and not late)
                actions.append(done)
            more = button("", lambda: None, "more", tooltip=f"Mais ações de {title}")
            more.clicked.connect(lambda: self._session_menu(item, more))
            actions.append(more)
        frame, layout = card("", row(_dot(subject), heading, label(", ".join(about), wrap=False), 1, *actions))
        layout.setContentsMargins(14, 8, 10, 8)
        return frame

    def start_focus(self, mark: str) -> None:
        try:
            task = self.schedule.task_for(mark)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.data_changed.emit()
        self.focus_requested.emit(task)

    def finish(self, mark: str, source: QWidget | None = None, minutes: int | None = None) -> None:
        if source:
            celebrate(source)
        self._change(self.schedule.finish, mark, minutes)

    def _session_menu(self, item: StudySession, source: QWidget) -> None:
        change, schedule = self._change, self.schedule
        today, day = local_today(), date.fromisoformat(item.day)
        menu = QMenu(self)
        if day >= today:
            for minutes in (15, 30, 60):
                menu.addAction(f"Atrasar {duration(minutes)}", lambda m=minutes: change(schedule.delay, item.mark, m))
        tomorrow = today + timedelta(days=1)
        if day != today:
            menu.addAction("Passar para hoje", lambda: change(schedule.move, item.mark, today))
        if day != tomorrow:
            menu.addAction("Passar para amanhã", lambda: change(schedule.move, item.mark, tomorrow))
        menu.addAction("Escolher dia e hora", lambda: self.move(item))
        if day <= today:
            menu.addAction("Fiz, mas em outro tempo", lambda: self.finish_other(item))
        menu.addSeparator()
        menu.addAction("Pular", lambda: change(schedule.skip, item.mark))
        menu.exec(source.mapToGlobal(QPoint(0, source.height())))

    def move(self, item: StudySession) -> None:
        def save(values: dict) -> list[str]:
            day, start = date.fromisoformat(values["day"]), values["start"]
            begin = start.hour * 60 + start.minute
            over = self.schedule.crossing(day, begin, values["minutes"], item.mark)
            told = self.schedule.move(item.mark, day, begin, values["minutes"])
            routine = [text for text in over if text not in told and " às " in text]
            return [*told, *(f"Ficou por cima de {text}" for text in routine)]

        self._form(
            self.schedule.title_of(item),
            [
                Field("day", "Dia", max(item.day, local_today().isoformat()), "date"),
                Field("start", "Começa às", time_of(item.start), "time"),
                Field("minutes", "Duração (min)", item.minutes, "number", 720),
                Field("", "", "Só esta vez. Para mudar toda semana, use a aba Semana.", "note"),
            ],
            save,
        )

    def finish_other(self, item: StudySession) -> None:
        self._form(
            self.schedule.title_of(item),
            [Field("minutes", "Quanto tempo (min)", item.minutes, "number", 1440)],
            lambda values: self.schedule.finish(item.mark, values["minutes"]) and None,
        )

    def record(self) -> None:
        subjects = tuple((item.name, item.id) for item in self.schedule.subjects())
        self._form(
            "Estudei fora do plano",
            [
                Field("subject", "Matéria", subjects[0][1], "choice", options=subjects),
                Field("minutes", "Quanto tempo (min)", 30, "number", 1440),
                Field("day", "Dia", self.day.isoformat(), "date"),
            ],
            lambda values: self.schedule.record(
                values["subject"], values["minutes"], date.fromisoformat(values["day"])
            ),
        )

    # The week

    def _week_arrows(self) -> list[QWidget]:
        monday = self._monday()
        title = "Toda semana" if not self.week else "Esta semana" if self.week == 1 else f"Semana de {monday:%d/%m}"
        back = button("", lambda: self.see_week(self.week - 1), "left", tooltip="Semana anterior")
        back.setEnabled(self.week > 0)
        ahead = button("", lambda: self.see_week(self.week + 1), "right", tooltip="Próxima semana")
        return [back, ahead, label(title, "SectionTitle", wrap=False)]

    def _monday(self) -> date:
        today = local_today()
        return today + timedelta(days=7 * (self.week - 1) - today.weekday())

    def see_week(self, week: int) -> None:
        self.week = max(0, week)
        self.refresh()

    def _draw_one_week(self) -> None:
        """A week of the calendar, with what is only in it."""
        days = [self._monday() + timedelta(days=step) for step in range(7)]
        subjects = {item.id: item for item in self.schedule.subjects()}
        pieces, total = [], 0
        for index, day in enumerate(days):
            for part in self.schedule.day_items(day):
                first = part.first if part.kind == "sleep" else part.start
                pieces.append((index, max(0, first), min(DAY, part.end), part.title, "", 0))
            for item in self.schedule.agenda(day):
                if item.kind == "gym" or item.skipped_at:
                    continue
                subject = subjects.get(item.subject_id)
                color = subject.color if subject else theme.color("primary")
                pieces.append((index, item.start, min(DAY, item.start + item.minutes), self.schedule.title_of(item), color, index + 1))
                total += item.minutes if item.kind == "study" else 0
        self.content.addLayout(row(*self._week_arrows(), 1, label(f"{duration(total)} de estudo", wrap=False)))
        if special := self.schedule.special(days[0]):
            self.content.addWidget(label(f"Esta semana é diferente das outras: {', '.join(special)}."))
        self._draw_either(self.schedule.either(days[0]))
        grid = WeekGrid()
        grid.show_pieces(pieces, days)
        grid.block_clicked.connect(lambda number: self._open_day(days[number - 1]))
        grid.time_clicked.connect(lambda index, _start: self._open_day(days[index]))
        self.content.addWidget(grid)
        self.content.addWidget(label("Clique em um dia para abrir e mudar só ele. O que é de toda semana muda em “Toda semana”."))

    def _open_day(self, day: date) -> None:
        self.day = day
        self.open_view("day")

    def _draw_week(self) -> None:
        if self.week:
            self._draw_one_week()
            return
        self.content.addLayout(row(*self._week_arrows(), 1))
        self._head(
            self.schedule.summary(),
            button("Ajustes", self.edit_routine, "settings"),
            button("Novo horário", self.edit_block, "plus"),
            button("Montar de novo", self.rebuild, "routine"),
        )
        subjects = {item.id: item for item in self.schedule.subjects()}
        pieces = []
        usual = {item["mark"]: item["weekdays"] for item in planner.in_week([asdict(item) for item in self.schedule.items()])}
        for item in self.schedule.items():
            length = (item.ends - item.starts) % DAY
            for day in days_of(usual.get(item.mark, "")):
                day += planner.is_free_night(asdict(item))  # It is of the night before.
                first = day * DAY + (item.ends - length if item.kind == "sleep" else item.starts)
                start, end = first - item.going, first + length + (0 if item.kind == "sleep" else item.coming)
                while start < end:  # What passes midnight goes on in the next day.
                    stop = min(end, (start // DAY + 1) * DAY)
                    pieces.append((start // DAY % 7, start % DAY, stop - start // DAY * DAY, item.title, "", 0))
                    start = stop
        for block in self.schedule.blocks():
            subject = subjects.get(block.subject_id)
            free = block.kind == "free"
            name = "Livre" if free else f"Cartões: {subject.name}" if block.kind == "cards" else subject.name if subject else ""
            color = theme.color("surface_3") if free else subject.color if subject else theme.color("primary")
            pieces.append((block.weekday, block.start, block.start + block.minutes, name, color, block.id))
        grid = WeekGrid()
        grid.show_pieces(pieces)
        grid.block_clicked.connect(lambda block_id: self.edit_block(self.schedule.block(block_id)))
        grid.time_clicked.connect(lambda day, start: self.edit_block(None, day, start))
        self.content.addWidget(grid)
        self.content.addWidget(
            label("Clique em um estudo para mudar, ou em um horário vazio para pôr um. O que você põe à mão fica onde está.")
        )

    def edit_block(self, block: StudyBlock | None = None, day: int = 0, start: int = 19 * 60) -> None:
        if block and block.kind == "free":
            confirm(
                self,
                "Horário livre",
                f"Você deixou {WEEKDAYS[block.weekday][1].lower()} às {clock(block.start)} sem estudo. "
                "Quer deixar o cronograma usar esse horário de novo?",
                "Usar de novo",
                lambda: self._change(self.schedule.release_block, block.id),
            )
            return
        subjects = tuple((item.name, item.id) for item in self.schedule.subjects())
        if not subjects:
            self.edit_subject()
            return
        usual = self.schedule.routine().block_minutes
        fields = [
            Field("subject_id", "Matéria", block.subject_id if block else subjects[0][1], "choice", options=subjects),
            Field(
                "weekday", "Dia", block.weekday if block else day, "choice",
                options=tuple((name, index) for index, (_short, name) in enumerate(WEEKDAYS)),
            ),
            Field("start", "Começa às", time_of(block.start if block else start), "time"),
            Field("minutes", "Duração (min)", block.minutes if block else usual, "number", 720),
            Field(
                "kind", "O que fazer", block.kind if block else "study", "choice",
                options=(("Estudar", "study"), ("Só revisar cartões", "cards")),
            ),
        ]  # fmt: skip
        dialog = open_form(
            self,
            "Estudo de toda semana",
            fields,
            lambda values: self._saved(self.schedule.save_block(values, block.id if block else None)),
        )
        if not block:
            return

        def leave(action) -> None:
            dialog.cancelled.emit()
            self._change(action, block.id)

        extra = row(button("Tirar da semana", lambda: leave(self.schedule.free_block), "delete", danger=True))
        if block.fixed:
            extra.addWidget(button("Deixar o cronograma escolher", lambda: leave(self.schedule.release_block), "routine"))
        extra.addStretch(1)
        dialog.layout().addLayout(extra)

    def rebuild(self) -> None:
        by_hand = [item for item in self.schedule.blocks() if item.fixed]
        if not by_hand:
            self._change(self.schedule.rebuild)
            return
        self._form(
            "Montar a semana de novo",
            [
                Field(
                    "everything", "O que você mudou à mão", False, "choice",
                    options=((f"Manter ({len(by_hand)})", False), ("Refazer também", True)),
                )
            ],
            lambda values: self.schedule.rebuild(everything=values["everything"]),
            "Montar",
        )  # fmt: skip

    def edit_routine(self) -> None:
        now = self.schedule.routine()
        fields = [
            Field(name, item["name"] + (f" ({item['unit']})" if item["unit"] else ""), getattr(now, name), "number",
                  item["max"], item["help"])
            for name, item in LIMITS.items()
        ]  # fmt: skip
        fields += [
            Field("best_time", "Quando você rende mais", now.best_time, "choice",
                  options=tuple((name, key) for key, name in TIMES.items())),
            Field("rest_days", "Dias de descanso", days_of(now.rest_days), "days"),
            Field("make_tasks", "Criar as tarefas sozinho", now.make_tasks, "choice", options=YES_NO),
        ]  # fmt: skip
        self._form("Como você gosta de estudar", fields, lambda values: self.schedule.save_routine(**values))

    # Routine

    def _draw_routine(self) -> None:
        waiting = self.schedule.questions()
        answer = [button(f"Responder ({len(waiting)})", self.start_interview, "list", primary=True)] if waiting else []
        self._head(
            "O estudo só entra no tempo que sobra daqui.", *answer, button("Pausar para férias", self.add_pause, "pause")
        )
        for pause in self.schedule.pauses():
            if pause.last_day < local_today().isoformat():
                continue
            first, last = date.fromisoformat(pause.first_day), date.fromisoformat(pause.last_day)
            text = f"{pause.reason or 'Pausa'}, de {first:%d/%m} a {last:%d/%m}"
            stop = button("Cancelar pausa", lambda p=pause.id: self._change(self.schedule.remove_pause, p))
            frame, _layout = card("", row(label(text, "", wrap=False), 1, stop))
            self.content.addWidget(frame)
        for item in self.schedule.items():
            self.content.addWidget(self._item_card(item))
        frame, layout = card("Adicionar à rotina")
        known = {item.kind for item in self.schedule.items()}
        base = [kind for kind in KINDS.values() if kind["base"]]
        for first in range(0, len(base), 4):
            line = row(spacing=6)
            for kind in base[first : first + 4]:
                text = f"Outro: {kind['name'].lower()}" if kind["key"] in known else kind["name"]
                line.addWidget(button(text, lambda k=kind["key"]: self.add_item(k), kind["icon"]))
            line.addStretch(1)
            layout.addLayout(line)
        self._kind_buttons(layout)
        self.content.addWidget(frame)

    def _item_card(self, item: RoutineItem) -> QWidget:
        about = [f"{clock(item.starts)} às {clock(item.ends)}", days_text(item.weekdays)]
        if item.loose:
            about[0] = f"entre {clock(item.starts)} e {clock(item.ends)}"
            if item.kind == "sleep":
                about = [f"sem estudo das {clock(item.starts)} às {clock(item.ends)}", f"noites: {days_text(item.weekdays)}"]
        elif item.kind == "sleep":
            about[1] = f"acorda: {days_text(item.weekdays)}"
        off = item.starts == item.ends
        if off:
            about = [days_text(item.weekdays)]
        extra = []
        free_night = item.kind == "sleep" and item.loose
        if item.ready and not free_night:
            extra.append(f"{duration(item.ready)} {'para desacelerar' if item.kind == 'sleep' else 'para se arrumar'}")
        if item.going:
            extra.append(f"{duration(item.going)} de ida")
        if item.coming and not free_night:
            extra.append(f"{duration(item.coming)} {'para começar o dia' if item.kind == 'sleep' else 'de volta'}")
        if item.spare:
            extra.append(f"{duration(item.spare)} de folga depois")
        if item.light or item.travel_light:
            extra.append("com revisão de cartões")
        extra += self.schedule.rhythm(item)
        more = [] if off else [button("", lambda: self.edit_options(item), "settings", tooltip=f"Escala e outras opções de {item.title}")]
        frame, layout = card(
            "",
            row(
                label(item.title, "SectionTitle", wrap=False),
                label(", ".join(about), wrap=False),
                1,
                *more,
                button("", lambda: self.edit_item(item), "edit", tooltip=f"Editar {item.title}"),
                button("", lambda: self.remove_item(item), "delete", tooltip=f"Tirar {item.title}"),
            ),
        )
        if extra:
            layout.addWidget(label(", ".join(extra).capitalize()))
        return frame

    def add_item(self, kind: str) -> None:
        self._form(
            KINDS[kind].get("question") or KINDS[kind]["name"],
            item_fields(kind),
            lambda values: self.schedule.save_item({"kind": kind, **values}),
            "Adicionar",
        )

    def add_night(self) -> None:
        self._form(
            "Noite sem hora para dormir",
            night_fields(),
            lambda values: self.schedule.save_item({"kind": "sleep", "loose": 1, **values}),
            "Adicionar",
        )

    def _others(self, item: RoutineItem | None = None) -> list[RoutineItem]:
        return [one for one in self.schedule.items() if one.starts != one.ends and (not item or one.mark != item.mark)]

    def add_day_off(self) -> None:
        self._form(
            "Folga ou escala",
            off_fields(self._others()),
            lambda values: self.schedule.save_item({"kind": "other", "starts": 0, "ends": 0, **values}),
            "Adicionar",
        )

    def edit_options(self, item: RoutineItem) -> None:
        self._form(
            f"Opções de {item.title}",
            option_fields(item, self._others(item)),
            lambda values: self.schedule.save_item(values, item.id),
        )

    def edit_item(self, item: RoutineItem) -> None:
        if item.starts == item.ends:
            self._form(item.title, off_fields(self._others(item), item), lambda values: self.schedule.save_item(values, item.id))
            return
        self._form(item.title, item_fields(item.kind, item), lambda values: self.schedule.save_item(values, item.id))

    def remove_item(self, item: RoutineItem) -> None:
        confirm(
            self,
            f"Tirar {item.title}?",
            "O horário volta a ficar livre para o estudo.",
            "Tirar",
            lambda: self._change(self.schedule.remove_item, item.id),
        )

    def add_pause(self) -> None:
        today = QDate.currentDate().toString("yyyy-MM-dd")
        self._form(
            "Pausar o cronograma",
            [
                Field("first", "Primeiro dia", today, "date"),
                Field("last", "Último dia", today, "date"),
                Field("reason", "Motivo", limit=60, hint="Férias, doença, feriado"),
                Field("", "", "Nesses dias não há tarefas de estudo e nenhuma sequência se perde.", "note"),
            ],
            lambda values: self.schedule.add_pause(
                date.fromisoformat(values["first"]), date.fromisoformat(values["last"]), values["reason"]
            ),
            "Pausar",
        )

    # Subjects

    def _draw_subjects(self) -> None:
        subjects = self.schedule.subjects()
        if not subjects:
            empty = EmptyState(
                "O que você estuda?",
                "Coloque cada matéria e diga qual é o foco. Ela ganha mais tempo, e as outras diminuem.",
                "Adicionar matéria",
            )
            empty.action_requested.connect(self.edit_subject)
            self.content.addWidget(empty)
            return
        self._head(self.schedule.summary(), button("Nova matéria", self.edit_subject, "plus", primary=True))
        for subject in subjects:
            frame, layout = card("", self._subject_line(subject))
            layout.setContentsMargins(16, 10, 12, 10)
            self.content.addWidget(frame)

    def _subject_line(self, subject: StudySubject):
        minutes, count = next(((m, c) for s, m, c in self.schedule.balance() if s.id == subject.id), (0, 0))
        about = f"{duration(minutes)} por semana, em {count} {'estudo' if count == 1 else 'estudos'}"
        if not subject.focus:
            about = "Fora do cronograma por enquanto"
        elif not minutes:
            about = "Não coube na semana"
        focus = QComboBox()
        focus.setAccessibleName(f"Foco de {subject.name}")
        for value, name in FOCUS.items():
            focus.addItem(name, value)
        focus.setCurrentIndex(focus.findData(subject.focus))
        focus.activated.connect(
            lambda _index: self._change(self.schedule.save_subject, {"focus": focus.currentData()}, subject.id)
        )
        return row(
            _dot(subject),
            label(subject.name, "SectionTitle", wrap=False),
            label(about, wrap=False),
            1,
            focus,
            button("", lambda: self.edit_subject(subject), "edit", tooltip=f"Editar {subject.name}"),
            button("", lambda: self.remove_subject(subject), "delete", tooltip=f"Tirar {subject.name}"),
        )

    def edit_subject(self, subject: StudySubject | None = None) -> None:
        notebooks = tuple((item.name, item.id) for item in self.services.notebook_service.list_notebooks())
        decks = tuple((item.name, item.id) for item in self.services.flashcard_service.list_decks())

        def now(name: str, usual: object) -> object:
            return getattr(subject, name) if subject else usual

        fields = [
            Field("name", "Matéria", now("name", ""), limit=60, hint="Ex.: matemática"),
            Field("focus", "Quanto importa agora", now("focus", 2), "choice",
                  options=tuple((name, value) for value, name in FOCUS.items())),
            Field("weekdays", "Dias em que pode cair", days_of(now("weekdays", EVERY_DAY)), "days"),
            Field("minutes", "Cada estudo (min)", now("minutes", 0), "number", 240, "0 usa o tempo de sempre."),
            Field("weekly_minutes", "Por semana (min)", now("weekly_minutes", 0), "number", 5000,
                  "0 deixa o cronograma dividir pelo foco."),
        ]  # fmt: skip
        if subject:
            fields.append(Field("color", "Cor", subject.color, "color"))
        if notebooks:
            fields.append(Field("notebook_id", "Caderno", now("notebook_id", None), "choice", options=(("Nenhum", None), *notebooks)))
        if decks:
            fields.append(Field("deck_id", "Cartões", now("deck_id", None), "choice", options=(("Nenhum", None), *decks)))
        fields.append(Field("", "", "Com 0 nos dois tempos, o cronograma divide a semana pelo foco.", "note"))
        self._form(
            subject.name if subject else "Nova matéria",
            fields,
            lambda values: self.schedule.save_subject(values, subject.id if subject else None),
        )

    def remove_subject(self, subject: StudySubject) -> None:
        confirm(
            self,
            f"Tirar {subject.name}?",
            "Ela sai do cronograma. O que você já estudou fica guardado, e volta se você a adicionar de novo.",
            "Tirar",
            lambda: self._change(self.schedule.remove_subject, subject.id),
        )

    # Streaks

    def _draw_streaks(self) -> None:
        everyone = self.schedule.streaks(hidden=True)
        shown = [item for item in everyone if item.rule.active]
        off = [item for item in everyone if not item.rule.active]
        self._head(
            "Dia que não é da matéria e dia de descanso nunca apagam o foguinho.",
            button("Treinei hoje", lambda: self._change(self.schedule.record_gym), "dumbbell"),
        )
        if not shown:
            self.content.addWidget(
                label("As sequências aparecem quando o cronograma tiver um estudo, ou quando a academia tiver dias marcados.")
            )
        for item in shown:
            self.content.addWidget(self._streak_card(item))
        if off:
            line = row(label("Desligadas:", wrap=False), spacing=6)
            for item in off:
                line.addWidget(button(item.title, lambda k=item.key: self._change(self.schedule.set_streak, k, active=True), "plus"))
            line.addStretch(1)
            self.content.addLayout(line)

    def _streak_card(self, item: Streak) -> QWidget:
        rule = item.rule
        state = {"done": "Hoje já conta", "due": "Falta o de hoje", "free": "Hoje não é dia"}[item.today]
        about = [state, f"recorde de {_days(item.best)}", days_text(rule.weekdays)]
        if rule.grace:
            about.append(f"perdoa mais {item.grace} nesta semana" if item.grace else "já usou o perdão desta semana")
        if item.key == "gym":
            about.append("treino em outro dia cobre a falta" if rule.makeup else "treino em outro dia não cobre a falta")
        if item.owed:
            about.append(f"falta compensar {item.owed} {'treino' if item.owed == 1 else 'treinos'} até domingo")
        if rule.minutes:
            about.append(f"mínimo de {duration(rule.minutes)}")
        frame, layout = card(
            "",
            row(
                label(item.title, "SectionTitle", wrap=False),
                self._fire(item, "dia seguido" if item.count == 1 else "dias seguidos"),
                1,
                LastDays(item.recent),
                button("", lambda: self.edit_streak(item), "settings", tooltip=f"Ajustar a sequência de {item.title}"),
            ),
        )
        layout.addWidget(label(", ".join(about)))
        return frame

    def edit_streak(self, item: Streak) -> None:
        rule = item.rule
        source = "da academia" if item.key == "gym" else "do cronograma"

        def save(values: dict) -> None:
            follows = values.pop("follows")
            if not follows and not values["weekdays"]:
                raise ValidationError("Escolha pelo menos um dia da semana.")
            days = {"follows": True} if follows else {"weekdays": values["weekdays"]}
            self.schedule.set_streak(item.key, **{k: v for k, v in values.items() if k != "weekdays"}, **days)

        gym = [Field("makeup", "Treino em outro dia cobre a falta", rule.makeup, "choice", options=YES_NO)] if item.key == "gym" else []
        self._form(
            f"Sequência: {item.title}",
            [
                Field("follows", "Dias que contam", rule.follows, "choice",
                      options=((f"Seguir os dias {source}", 1), ("Escolher aqui", 0))),
                Field("weekdays", "Escolher", days_of(rule.weekdays), "days"),
                Field("grace", "Faltas perdoadas por semana", rule.grace, "number", 6),
                *gym,
                Field("minutes", "Mínimo no dia (min)", rule.minutes, "number", 600, "0 aceita qualquer tempo."),
                Field("active", "Mostrar esta sequência", rule.active, "choice", options=YES_NO),
            ],
            save,
        )  # fmt: skip


def days_text(weekdays: str) -> str:
    days = days_of(weekdays)
    known = {(0, 1, 2, 3, 4, 5, 6): "todo dia", (0, 1, 2, 3, 4): "de segunda a sexta", (5, 6): "no fim de semana"}
    return known.get(tuple(days)) or ", ".join(WEEKDAYS[day][0].lower() for day in days) or "nenhum dia"


def _days(count: int) -> str:
    return "1 dia" if count == 1 else f"{count} dias"


def _dot(subject: StudySubject | None) -> QLabel:
    dot = label("●", "", wrap=False)
    dot.setStyleSheet(f"color: {subject.color if subject else theme.color('muted')}")
    return dot
