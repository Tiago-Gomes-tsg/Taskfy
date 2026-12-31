from __future__ import annotations

from datetime import date, timedelta
from itertools import groupby

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateEdit, QGridLayout, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import GymExercise, GymItem, GymSet, GymWorkout
from taskfy.core.services.cardio_service import clock, goal_note
from taskfy.core.services.gym_service import (
    ASSIST,
    COUNTS,
    COUNTS_HELP,
    KINDS,
    MAX_OPTIONS,
    MAX_REPS,
    MAX_REST,
    MAX_WEIGHT,
    MOST,
    MUSCLES,
    RELIABLE_REPS,
    Best,
    Day,
    as_option,
    done_text,
    drawing_of,
    goal_text,
    is_cardio,
    plan_text,
    range_text,
    rest_text,
    sets_text,
    time_text,
    weight_text,
)
from taskfy.core.services.workout_days import NAMES, Missing
from taskfy.core.services.workout_end import Training
from taskfy.core.time_utils import local_today
from taskfy.ui.components.achievements import AchievementList, news
from taskfy.ui.components.big_timer import BigTimer
from taskfy.ui.components.body_view import BodyView
from taskfy.ui.components.chart_widgets import BarList, LineChart
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.exercise_drawing import DrawingView
from taskfy.ui.components.form_dialog import WEEKDAYS, Field, open_form
from taskfy.ui.components.gym_report_view import GymReportView
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.photo_picker import photo_button
from taskfy.ui.components.set_input import UNITS, SetInput
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import (
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    open_modal,
    page_layout,
    row,
    scroll_column,
    tab_bar,
    toast,
)

FREE = 0  # Training without a workout.
REST = -1  # No workout on that date.
CHART_DAYS = 30


class GymPage(QWidget):
    data_changed = Signal()
    time_up = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.gym, self.body = services.gym_service, services.body_service
        self.schedule, self.tasks, self.days = services.schedule_service, services.workout_tasks, services.workout_days
        self.end, self.cardio = services.workout_end, services.cardio_service
        self.achievements = self.gym.achievements
        self.won = []  # Just won, in the notice at the top.
        self.body_shown = ""
        self.reports, self.report_of = services.gym_report, ("week", None)  # Without a date it follows today.
        self.view = "train"
        self.chosen: int | None = None  # Workout picked by hand. None follows the day of the week.
        self.chosen_on: date | None = None
        self.extras: list[int] = []  # Exercises added to today outside of the workout.
        self.instead: dict[int, int] = {}  # The option chosen in the place of a planned exercise.
        self.progress_of: int | None = None
        self.ticking = QTimer(self)
        self.ticking.setInterval(500)
        self.ticking.timeout.connect(self._tick)
        self.time_labels, self.big, self.seen = None, None, 0
        self.inputs: dict[int, SetInput] = {}
        # Without icons, since seven of them do not fit in the smallest window.
        self.tabs = tab_bar(
            [
                ("train", "Treinar", ""),
                ("workouts", "Treinos", ""),
                ("exercises", "Exercícios", ""),
                ("progress", "Evolução", ""),
                ("report", "Relatório", ""),
                ("body", "Corpo", ""),
                ("achievements", "Conquistas", ""),
            ],
            self.open_view,
        )
        root = page_layout(self, "Academia")
        root.addLayout(row(*self.tabs.values(), 1))  # Beside the title they do not fit in a small window.
        self.scroll, self.content = scroll_column()
        self.content.setSpacing(12)
        root.addWidget(self.scroll, 1)

    def open_view(self, view: str) -> None:
        self.view = view
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh()

    def refresh(self) -> None:
        check_tab(self.tabs, self.view)
        place = self.scroll.verticalScrollBar().value()
        typed = {key: item.values() for key, item in self.inputs.items() if item.changed()}
        self.inputs, self.time_labels = {}, None
        clear_layout(self.content)
        self.achievements.fresh("gym")  # What another device brought is not news.
        self.photos = self.gym.photos()
        self._draw_news()
        {
            "train": self._draw_train,
            "workouts": self._draw_workouts,
            "exercises": self._draw_exercises,
            "progress": self._draw_progress,
            "report": self._draw_report,
            "body": self._draw_body,
            "achievements": self._draw_achievements,
        }[self.view]()
        self.content.addStretch(1)
        self._follow_timer()
        for key, values in typed.items():
            if key in self.inputs:
                self.inputs[key].set_values(**values)
        QTimer.singleShot(0, self, lambda: self.scroll.verticalScrollBar().setValue(place))

    def _change(self, action, *values, **named):
        """Do it and draw again. A refusal is shown instead of raised."""
        try:
            result = action(*values, **named)
        except TaskfyError as exc:
            toast(self, str(exc))
            return None
        self._saved()
        return result

    def _saved(self) -> None:
        self.won = self.achievements.fresh("gym") or self.won
        self.refresh()
        self.data_changed.emit()

    def _draw_news(self) -> None:
        if self.won:
            still = {item.mark: item for item in self.achievements.earned("gym")}
            self.won = [still[item.mark] for item in self.won if item.mark in still]
        if self.won:
            self.content.addWidget(news(self, self.achievements, self.won, self._saved, self._close_news))

    def _close_news(self) -> None:
        self.won = []
        self.refresh()

    def _draw_report(self) -> None:
        self.content.addWidget(GymReportView(self.reports, *self.report_of, self._see_report, lambda: self.open_view("body")))

    def _see_report(self, kind: str, day: date | None) -> None:
        self.report_of = (kind, day)
        self.refresh()

    def _draw_body(self) -> None:
        self.content.addWidget(BodyView(self.body, self.body_shown, self._saved, self._see_measure))

    def _see_measure(self, key: str) -> None:
        self.body_shown = key
        self.refresh()

    def _draw_achievements(self) -> None:
        self.content.addWidget(AchievementList(self.achievements, "gym", self._saved))

    def _empty(self, title: str, text: str, action_text: str, action) -> None:
        empty = EmptyState(title, text, action_text)
        empty.action_requested.connect(action)
        self.content.addWidget(empty)

    # Training

    def _draw_train(self) -> None:
        exercises = {item.id: item for item in self.gym.exercises()}
        if not exercises:
            self._empty(
                "Comece pelos seus exercícios",
                "Escolha os que você faz em uma lista pronta ou crie os seus. Depois monte os treinos da semana.",
                "Escolher exercícios",
                self.pick_ready,
            )
            self._draw_cardio(None)
            return
        if self.chosen_on != local_today():
            self.chosen, self.chosen_on, self.extras, self.instead = None, local_today(), [], {}
        workouts = self.gym.workouts()
        today = self.gym.workout_for()
        workout_id = self.chosen if self.chosen is not None else today.id if today else FREE
        if workout_id not in {item.id for item in workouts}:
            workout_id = FREE

        chosen = next((item for item in workouts if item.id == workout_id), None)
        self._draw_timer()
        self._draw_missing()
        picker = QComboBox()
        picker.setAccessibleName("Treino")
        picker.setMinimumWidth(240)
        for workout in workouts:
            picker.addItem(workout.name + (" (hoje)" if today and workout.id == today.id else ""), workout.id)
        picker.addItem("Treino livre", FREE)
        picker.setCurrentIndex(picker.findData(workout_id))
        picker.activated.connect(lambda _index: self._pick_workout(picker.currentData()))
        add = button("Outro exercício", self.add_extra, "plus")
        change = button("Trocar treino de hoje", lambda: self.change_day(local_today()), "calendar")
        self.content.addLayout(row(picker, *([change] if workouts else []), add, 1))
        self.content.addWidget(label(". ".join(text for text in (self.days.mark(), self._week_text()) if text)))
        training = self.end.training(workout_id=workout_id or None)
        if training and training.said:
            self._draw_finished(training)
            self._draw_cardio(chosen)
            return
        if not training and (before := self.end.training(local_today() - timedelta(days=1))) and not before.said:
            see = button("Ver o resumo", lambda: self.see_training(before.day), "reports")
            self.content.addLayout(row(label(f"{before.title} de ontem está salvo, com {_sets_count(before.sets)}.", wrap=False), see, 1))
        if chosen:
            if text := self._task_text(chosen.id):
                self.content.addWidget(label(text))
            self._add_about(self.content, chosen)

        done = self.gym.done_in(workout_id, self.gym.today())
        planned = {item.exercise_id: item for item, _exercise in self.gym.items(workout_id)}
        options = self.gym.options(workout_id)
        shown = [*planned, *(key for key in (*done, *self.extras) if key not in planned)]
        for exercise_id in dict.fromkeys(shown):
            exercise = exercises.get(exercise_id)
            if exercise:
                choices = [exercise, *options.get(exercise_id, [])]
                self.content.addWidget(self._train_card(choices, planned.get(exercise_id), done.get(exercise_id, []), workout_id))
        self._draw_cardio(chosen)
        if training:
            self._draw_finish(training, workout_id)
        if not shown:
            self._empty(
                "Nenhum exercício aqui ainda",
                "Adicione um exercício para registrar as séries, ou monte os treinos da semana na aba Treinos.",
                "Adicionar exercício",
                self.add_extra,
            )

    # The end of the training

    def _draw_finish(self, training: Training, workout_id: int) -> None:
        text = f"Ainda falta: {training.missing_text}." if training.missing_text else "Você completou tudo o que estava planejado." if training.workout else ""
        about = label(text or "As séries já estão salvas.")
        line = row(about, button("Finalizar treino", lambda: self.finish(workout_id), "check", primary=not training.missing_text))
        line.setStretch(0, 1)
        self.content.addLayout(line)

    def finish(self, workout_id: int) -> None:
        training = self.end.training(workout_id=workout_id or None)
        if not training:
            return
        if self.cardio.now():
            toast(self, "Termine ou descarte o cronômetro antes de finalizar o treino.")
            return
        parts = self._training_parts(training)
        dialog, _notice, close = self._dialog(f"Finalizar {training.title}?", *parts)

        def save() -> None:
            close()
            self._change(self.end.finish, workout_id or None)

        dialog.layout().addWidget(label("A tarefa de hoje deste treino é concluída junto. Dá para reabrir depois."))
        dialog.layout().addLayout(row(1, button("Continuar treinando", close), button("Finalizar", save, "check", primary=True)))

    def _draw_finished(self, training: Training) -> None:
        frame, layout = card(f"{training.title} finalizado")
        for part in self._training_parts(training):
            layout.addWidget(part)
        layout.addLayout(row(label("Toque em uma série para corrigir.", wrap=False), 1, button("Ver relatório", lambda: self.open_view("report")), button("Reabrir treino", lambda: self._change(self.end.reopen), "restore")))
        self.content.addWidget(frame)

    def see_training(self, day: date) -> None:
        training = self.end.training(day)
        dialog, _notice, close = self._dialog(f"{training.title}, {day:%d/%m}", *self._training_parts(training, lambda: close()))
        dialog.layout().addLayout(row(1, button("Fechar", close)))

    def _training_parts(self, training: Training, before=lambda: None) -> list[QWidget]:
        """The numbers, the records, what was missing and each set, to correct."""
        def fix(exercise: GymExercise, item: GymSet) -> None:
            before()
            self.edit_set(exercise, item)

        parts = [label(", ".join(" ".join(pair) for pair in training.numbers), "")]
        if training.records:
            parts.append(label(f"Recordes: {'; '.join(item.title for item in training.records)}", ""))
        if training.missing:
            parts.append(label(f"Ficou faltando: {training.missing_text}"))
        scroll, column = scroll_column()
        for exercise, sets in training.done:
            column.addWidget(label(exercise.name, ""))
            chips = QGridLayout()
            chips.setSpacing(6)
            for index, item in enumerate(sets):
                text = done_text(exercise.kind, item)
                tip = f"Corrigir ou apagar a {index + 1}ª série de {exercise.name}: {text}"
                chips.addWidget(button(f"{index + 1}ª  {text}", lambda e=exercise, s=item: fix(e, s), tooltip=tip), index // 2, index % 2)
            chips.setColumnStretch(2, 1)
            column.addLayout(chips)
        column.addStretch(1)
        scroll.setFixedHeight(min(360, 80 * len(training.done) + 40 * sum((len(sets) - 1) // 2 for _exercise, sets in training.done)))
        return [*parts, scroll]

    def _draw_missing(self) -> None:
        """The workouts that lost their day, to do on another date or to let go."""
        missing, today = self.days.missing(), local_today()
        streak = next((item for item in self.schedule.streaks() if item.key == "gym"), None)
        owed = bool(streak and streak.owed)
        if not missing:
            if owed:
                self.content.addWidget(label("Um treino em um dia livre até domingo ainda cobre a falta desta semana na sequência."))
            return
        frame, layout = card("Treinos pendentes" if len(missing) > 1 else "")
        for item in missing:
            layout.addWidget(label(item.title, "SectionTitle" if len(missing) == 1 else ""))
            soon = [(text, day) for text, day in (("Repor hoje", today), ("Repor amanhã", today + timedelta(days=1))) if self._can_receive(item.workout, day)]
            layout.addLayout(
                row(
                    *(button(text, lambda i=item, d=day: self._make_up(i, d), "dumbbell" if day == today else "calendar") for text, day in soon),
                    button("Outra data", lambda i=item: self.choose_date(i), "calendar"),
                    1,
                    button("Dispensar", lambda i=item: self._let_go(i), "close", tooltip=f"Não repor {item.workout.name}. A falta conta na sequência"),
                )
            )
        if owed:
            layout.addWidget(label("Repondo até domingo, a falta não conta na sequência."))
        self.content.addWidget(frame)

    def _can_receive(self, workout: GymWorkout, day: date) -> bool:
        """The date does not have this workout already."""
        return all(found is None or found.id != workout.id for found in (self.gym.workout_for(day), self.gym.usual_workout(day)))

    def _make_up(self, item: Missing, day: date) -> None:
        self._change_days(self.days.make_up, item.workout.id, item.day, day)

    def _let_go(self, item: Missing) -> None:
        self._change_days(self.days.dismiss, item.day)

    def choose_date(self, item: Missing) -> None:
        def save(values: dict) -> None:
            self.days.make_up(item.workout.id, item.day, date.fromisoformat(str(values["day"])))
            self._days_changed()
            self._tell_schedule()

        tomorrow = local_today() + timedelta(days=1)
        open_form(self, f"Repor {item.workout.name}", [Field("day", "Fazer em", tomorrow.isoformat(), "date")], save, "Repor")

    def _change_days(self, action, *values) -> None:
        try:
            action(*values)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self._days_changed()
        self._tell_schedule()

    def _tell_schedule(self) -> None:
        """What the schedule did about it."""
        if self.days.told:
            toast(self, ". ".join(self.days.told))

    def _days_changed(self) -> None:
        self.chosen = None  # What was picked by hand gives way to the workout of today.
        self._saved()

    def change_day(self, day: date) -> None:
        """Another workout on a date, or the workout of the date on another one."""
        now, mark = self.gym.workout_for(day), self.days.mark(day)
        choice = QComboBox()
        choice.setAccessibleName("Treino deste dia")
        for workout in self.gym.workouts():
            choice.addItem(workout.name, workout.id)
        choice.addItem("Descanso", REST)
        choice.setCurrentIndex(choice.findData(now.id if now else REST))
        when = QDateEdit(QDate(day.year, day.month, day.day).addDays(1))
        when.setMinimumWidth(170)
        when.setAccessibleName("Outra data")
        when.setCalendarPopup(True)
        when.setDisplayFormat("dd/MM/yyyy")

        def do(action, *values) -> None:
            try:
                action(*values)
            except TaskfyError as exc:
                notice.show_message(str(exc), timeout_ms=0)
                return
            close()
            self._days_changed()
            self._tell_schedule()

        def swap() -> None:
            wanted = choice.currentData()
            do(self.days.swap, day, None if wanted == REST else wanted)

        parts = [label("A divisão da semana e os exercícios não mudam."), *([label(mark, "")] if mark else [])]
        title = f"Treino de {'hoje' if day == local_today() else f'{NAMES[day.weekday()]}, {day:%d/%m}'}"
        dialog, notice, close = self._dialog(title, *parts)
        layout = dialog.layout()
        layout.addLayout(row(label("Neste dia, fazer", "", wrap=False), choice, 1, button("Trocar", swap, "check", primary=True)))
        if now:
            layout.addLayout(
                row(
                    label(f"Fazer {now.name} em", "", wrap=False),
                    when,
                    1,
                    button("Passar", lambda: do(self.days.move, day, when.date().toPython()), "calendar"),
                )
            )
        undo = [button("Voltar ao normal", lambda: do(self.days.undo, day), "restore")] if mark else []
        layout.addLayout(row(*undo, 1, button("Cancelar", close)))
        choice.setFocus()

    def _week_card(self) -> QWidget:
        """Each day of this week, with what changed and what is missing."""
        frame, layout = card("Esta semana")
        for line in self.days.week():
            buttons = [button("Trocar", lambda d=line.day: self.change_day(d), "edit", tooltip=f"Trocar o treino de {line.when}")]
            if self.gym.sets_on(line.day):
                buttons.insert(0, button("Resumo", lambda d=line.day: self.see_training(d), "reports", tooltip=f"O que foi feito em {line.when}"))
            if line.changed:
                undo = button("", lambda d=line.day: self._change_days(self.days.undo, d), "restore", tooltip=f"Voltar {line.when} ao normal")
                buttons.insert(0, undo)
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(label(f"{line.when}: {line.title}" + (" (hoje)" if line.day == local_today() else ""), ""))
            if line.notes:
                texts.addWidget(label(". ".join(note[0].upper() + note[1:] for note in line.notes)))
            line_row = row(texts, *buttons)
            line_row.setStretch(0, 1)
            layout.addLayout(line_row)
        return frame

    def _task_text(self, workout_id: int) -> str:
        """The task that this workout fulfils."""
        found = self.tasks.task_of(workout_id)
        if not found:
            return ""
        task, link = found
        steps = f"{sum(step.completed for step, _exercise in link.steps)} de {len(link.steps)} subtarefas"
        state = "concluída" if task.status == "done" else steps if link.steps else "conclui com o último exercício"
        return f"Tarefa {task.title}: {state}"

    def open_workout(self, workout_id: int) -> None:
        self.chosen, self.chosen_on, self.extras = workout_id, local_today(), []
        self.open_view("train")

    @staticmethod
    def _add_about(layout, workout: GymWorkout) -> None:
        if workout.about:
            layout.addWidget(label(workout.about, ""))
        if plan := plan_text(workout):
            layout.addWidget(label(plan))

    def _week_text(self) -> str:
        week = self.gym.week()
        if not week.sets:
            return "Nenhuma série nesta semana ainda"
        days = f"{week.days} dia" + ("s" if week.days > 1 else "")
        return f"Esta semana: {days} e {week.sets} série" + ("s" if week.sets > 1 else "")

    def _pick_workout(self, workout_id: int) -> None:
        self.chosen = workout_id
        self.refresh()

    def _train_card(
        self, choices: list[GymExercise], plan: GymItem | None, sets: list[GymSet], workout_id: int
    ) -> QWidget:
        """The planned exercise or, in its place, the option chosen. The sets of any of them count."""
        main, names = choices[0], {item.id: item for item in choices}
        exercise = names.get(self.instead.get(main.id, sets[-1].exercise_id if sets else main.id), main)
        if plan and exercise is not main:
            plan = as_option(plan, main, exercise)
        last = self.gym.last_time(exercise.id)
        about = [exercise.muscle]
        if plan:
            about.append(f"{len(sets)} de {plan.sets} séries" + (f", meta de {goal_text(exercise.kind, plan.reps, plan.reps_max)}" if plan.reps else ""))
        previous = f"Última vez, {_date(last.day)}: {sets_text(exercise.kind, last.sets)}" if last else "Primeira vez"
        if exercise.rest_seconds:
            previous += f". Descanso de {rest_text(exercise)}"

        entry = self.inputs[exercise.id] = SetInput(
            exercise.kind, *self.gym.guess(exercise.id, plan.reps if plan else 0), way=exercise.counts, goal=plan.reps if plan else 0
        )
        finished = bool(plan and len(sets) >= plan.sets)
        save = button("Registrar série", lambda: self.log(exercise.id, workout_id), "check", primary=not finished)
        title = row(label(exercise.name, "SectionTitle", wrap=False), label(", ".join(about), wrap=False), 1)
        title.addWidget(button("", lambda: self.see_progress(exercise.id), "reports", tooltip=f"Evolução de {exercise.name}"))
        texts = QVBoxLayout()
        texts.setSpacing(6)
        texts.addLayout(title)
        before = row(label(previous))
        before.setStretch(0, 1)
        if exercise.kind == "weight":
            text = {"body": "Carga extra"}.get(exercise.counts) or COUNTS.get(exercise.counts or "-", "Total ou cada lado?")
            tip = f"Dizer como o peso de {exercise.name} é contado"
            before.addWidget(button(text, lambda: self.edit_counts(exercise), "dumbbell", tooltip=tip))
        texts.addLayout(before)
        if exercise.notes:
            texts.addWidget(label(exercise.notes, ""))
        frame, layout = card("")
        if len(choices) > 1:
            layout.addLayout(self._option_bar(choices, exercise, plan))
        layout.addLayout(self._with_pictures(exercise, texts, 72))
        if plan and not sets and (more := self.gym.suggestion(plan)):
            helped = exercise.counts == ASSIST
            use = button(f"Usar {weight_text(more, exercise.counts)}", lambda: entry.weight.setValue(more), "down" if helped else "up")
            tip = "diminuir a ajuda" if helped else "subir a carga"
            layout.addLayout(row(label(f"Você completou tudo da última vez. Que tal {tip}?", "", wrap=False), use, 1))
        if sets:
            chips = QGridLayout()
            chips.setSpacing(6)
            across = 2 if any(item.drops for item in sets) else 3 if any(item.counted or item.exercise_id != exercise.id for item in sets) else 5
            for index, item in enumerate(sets):
                own = names.get(item.exercise_id, exercise)
                text = done_text(own.kind, item)
                chip = button(
                    f"{index + 1}ª  {text}" if own is exercise else f"{index + 1}ª  {own.name}: {text}",
                    lambda s=item, e=own: self.edit_set(e, s),
                    tooltip=f"Corrigir ou apagar a {index + 1}ª série, em {own.name}: {text}",
                )
                chips.addWidget(chip, index // across, index % across)
            chips.setColumnStretch(across, 1)
            layout.addLayout(chips)
        line = row(entry, save, 1)
        line.setAlignment(save, Qt.AlignmentFlag.AlignBottom)
        if exercise.kind == "time" and not self.cardio.now():
            goal = plan.reps if plan else 0
            line.addWidget(button("Contar com o cronômetro", lambda: self._start_timer(exercise.id, goal, workout_id), "timer"))
        if plan and len(choices) == 1:
            line.addWidget(button("Opção B", lambda: self.edit_options(plan.id, main), "plus", tooltip=f"Escolher o que fazer quando não der para fazer {main.name}"))
        layout.addLayout(line)
        return frame

    def _option_bar(self, choices: list[GymExercise], shown: GymExercise, plan: GymItem | None):
        here = choices.index(shown)

        def go(step: int) -> None:
            self.instead[choices[0].id] = choices[here + step].id
            self.refresh()

        back = button("", lambda: go(-1), "left", tooltip="Opção anterior")
        ahead = button("", lambda: go(1), "right", tooltip="Próxima opção")
        back.setEnabled(here > 0)
        ahead.setEnabled(here < len(choices) - 1)
        change = button("Opções", lambda: self.edit_options(plan.id, choices[0]), "edit", tooltip=f"Mudar as opções de {choices[0].name}")
        return row(back, label(f"{_option_name(here)}, {here + 1} de {len(choices)}", wrap=False), ahead, 1, change)

    def edit_options(self, item_id: int, main: GymExercise) -> None:
        workout = next((one for one in self.gym.workouts() if any(item.id == item_id for item, _e in self.gym.items(one.id))), None)
        if not workout:
            return
        mine = self.gym.options(workout.id).get(main.id, [])
        dialog, _notice, close = self._dialog(
            f"Opções de {main.name}",
            label("Para quando a máquina estiver ocupada. As séries de uma opção contam no lugar deste exercício, e o treino não aumenta."),
        )

        def put(wanted: list[GymExercise]) -> None:
            close()
            self._change(self.gym.set_options, item_id, [item.id for item in wanted])
            self.edit_options(item_id, main)

        for index, option in enumerate(mine):
            others = [item for item in mine if item is not option]
            up = button("", lambda i=index, o=option, rest=others: put([*rest[: i - 1], o, *rest[i - 1 :]]), "up", tooltip=f"Subir {option.name}")
            up.setEnabled(index > 0)
            remove = button("", lambda rest=others: put(rest), "close", tooltip=f"Tirar {option.name}")
            line = row(label(f"{_option_name(index + 1)}: {option.name}", ""), up, remove)
            line.setStretch(0, 1)
            dialog.layout().addLayout(line)
        taken = {item.exercise_id for item, _exercise in self.gym.items(workout.id)} | set(self.gym.places(workout.id))
        free = sorted((item for item in self.gym.exercises() if item.id not in taken), key=lambda item: item.muscle != main.muscle)
        if free and len(mine) < MAX_OPTIONS:
            choice = QComboBox()
            choice.setAccessibleName("Exercício para a opção")
            for item in free:
                choice.addItem(f"{item.name} ({item.muscle})", item.id)
            add = button("Adicionar", lambda: put([*mine, self.gym.exercise(choice.currentData())]), "plus", primary=True)
            line = row(choice, add)
            line.setStretch(0, 1)
            dialog.layout().addLayout(line)
        elif not free:
            dialog.layout().addWidget(label("Não há outro exercício. Crie um na aba Exercícios."))
        dialog.layout().addLayout(row(1, button("Fechar", close)))

    # Cardio and the timer

    def _draw_cardio(self, workout: GymWorkout | None) -> None:
        if self.cardio.now():
            return
        made = self.gym.cardio_on(local_today()) // 60
        if workout and workout.cardio:
            text = f"{made} min feitos, meta de {range_text(workout.cardio, workout.cardio_max)} min"
        else:
            text = f"{made} min hoje" if made else "Esteira, bicicleta ou outro, com cronômetro."
        start = button("Começar cardio", lambda: self.choose_cardio(workout), "timer")
        self.content.addWidget(card("", row(label("Cardio", "SectionTitle", wrap=False), label(text, wrap=False), 1, start))[0])

    def choose_cardio(self, workout: GymWorkout | None) -> None:
        mine = [item for item in self.gym.exercises() if is_cardio(item)]
        more = [item for item in self.gym.ready_exercises() if (item["muscle"], item["kind"]) == ("Cardio", "time")]
        options = (*((item.name, item.id) for item in mine), *((item["name"], item["name"]) for item in more))
        ids = {item.id for item in mine}
        last = next((item.exercise_id for item in reversed(self.gym.gym.sets()) if item.exercise_id in ids), options[0][1])
        left = max(0, workout.cardio - self.gym.cardio_on(local_today()) // 60) if workout and workout.cardio else 20

        def save(values: dict) -> None:
            exercise = values["exercise"]
            if ready := next((item for item in more if item["name"] == exercise), None):
                exercise = self.gym.save_exercise(**ready, rest_seconds=0)
            seconds, workout_id = values["minutes"] * 60, workout.id if workout else FREE
            if values["live"]:
                self.cardio.start(exercise, seconds, workout_id or None)
            else:
                self.gym.log(exercise, seconds, workout_id=workout_id or None)
            self._saved()

        fields = [
            Field("exercise", "O que você vai fazer", last, "choice", options=options),
            Field("live", "Como", True, "choice", options=(("Contar agora com o cronômetro", True), ("Só anotar o que já fiz", False))),
            Field("minutes", "Minutos", left, "number", MAX_REPS["time"] // 60),
            Field("about", "", "Com o cronômetro, os minutos são a meta, e 0 conta sem meta.", "note"),
        ]
        open_form(self, "Cardio", fields, save, "Continuar")

    def _start_timer(self, exercise_id: int, goal: int, workout_id: int) -> None:
        self._change(self.cardio.start, exercise_id, goal, workout_id or None)

    def _draw_timer(self) -> None:
        if not (timer := self.cardio.now()):
            return
        time, note = label("", "StatValue", wrap=False), label("", wrap=False)
        self.time_labels = time, note
        buttons = (
            button("Tela cheia", self.show_big, "timer"),
            button("Continuar" if timer.paused_at else "Pausar", self._pause_timer, "play" if timer.paused_at else "pause"),
            button("Terminar", self.finish_timer, "check", primary=True),
            button("", self.discard_timer, "delete", tooltip="Descartar este tempo"),
        )
        name = label(self.cardio.exercise().name, "SectionTitle", wrap=False)
        self.content.addWidget(card("", row(name, time, note, 1, *buttons))[0])

    def _follow_timer(self) -> None:
        timer = self.cardio.now()
        self.ticking.start() if timer and not timer.paused_at else self.ticking.stop()
        self.seen = timer.elapsed if timer else 0
        self._tick()

    def _tick(self) -> None:
        timer = self.cardio.now()
        if not timer:
            self.ticking.stop()
            if self.big:
                self.big.close()
            return
        elapsed, note = timer.elapsed, goal_note(timer)
        if self.time_labels:
            for shown, text in zip(self.time_labels, (clock(elapsed), note), strict=True):
                shown.setText(text)
        if self.big:
            self.big.show_time(clock(elapsed), note, bool(timer.paused_at))
        if timer.goal and self.seen < timer.goal <= elapsed:
            self.time_up.emit(f"{time_text(timer.goal)} de {self.cardio.exercise().name}.")
        self.seen = elapsed

    def _pause_timer(self) -> None:
        self._change(self.cardio.pause)

    def finish_timer(self) -> None:
        self._change(self.cardio.finish)

    def discard_timer(self) -> None:
        confirm(self, "Descartar este tempo?", "Ele não entra na academia.", "Descartar", lambda: self._change(self.cardio.discard))

    def show_big(self) -> None:
        def closed() -> None:
            self.big = None

        if self.big:
            self.big.raise_()
            return
        self.big = BigTimer(self, self.cardio.exercise().name)
        self.big.destroyed.connect(closed)
        self.big.pause_requested.connect(self._pause_timer)
        self.big.finish_requested.connect(self.finish_timer)
        self._tick()
        self.big.showFullScreen()

    def _with_pictures(self, exercise: GymExercise, texts, side: int):
        """The photo of the person, to know the machine, and the drawing, to know the movement."""
        pictures = [photo_button(self, self.photos[exercise.id], exercise.name, side)] if exercise.id in self.photos else []
        if drawing := drawing_of(exercise):
            pictures.append(DrawingView(drawing, side, exercise.name))
        texts.addStretch()
        line = row(*pictures, texts, spacing=12)
        line.setStretch(len(pictures), 1)
        for picture in pictures:
            line.setAlignment(picture, Qt.AlignmentFlag.AlignTop)
        return line

    def log(self, exercise_id: int, workout_id: int = FREE) -> None:
        entry = self.inputs.pop(exercise_id)  # What was typed is saved, so it must not be put back.
        if self._change(self.gym.log, exercise_id, workout_id=workout_id or None, **entry.values()) is None:
            self.inputs[exercise_id] = entry
            return
        if exercise_id in self.inputs:
            self.inputs[exercise_id].initial_focus.setFocus()

    def edit_set(self, exercise: GymExercise, item: GymSet) -> None:
        entry = SetInput(exercise.kind, *item.parts[0], item.parts[1:], item.counted)
        dialog, notice, close = self._dialog(f"Série de {exercise.name}", entry)

        def save() -> None:
            try:
                self.gym.change_set(item, **entry.values())
            except TaskfyError as exc:
                notice.show_message(str(exc), timeout_ms=0)
                return
            close()
            self._saved()

        def remove() -> None:
            close()
            self._change(self.gym.remove_set, item.id)

        dialog.layout().addLayout(
            row(
                button("Apagar série", remove, "delete", danger=True),
                1,
                button("Cancelar", close),
                button("Salvar", save, "check", primary=True),
            )
        )
        entry.initial_focus.setFocus()

    def _dialog(self, title: str, *items: QWidget):
        dialog = QWidget()
        dialog.setObjectName("InlineModal")
        dialog.setFixedWidth(500)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(12)
        notice = InlineNotice()
        for widget in (label(title, "DialogTitle"), notice, *items):
            layout.addWidget(widget)
        return dialog, notice, open_modal(self, dialog).close

    def add_extra(self) -> None:
        self._choose_exercise("Outro exercício hoje", self._add_extra)

    def _add_extra(self, values: dict) -> None:
        self.extras.append(values["exercise"])
        self.refresh()

    def _choose_exercise(self, title: str, callback, *fields: Field) -> None:
        options = tuple((f"{item.name} ({item.muscle})", item.id) for item in self.gym.exercises())
        if not options:
            self.pick_ready()
            return
        choice = Field("exercise", "Exercício", options[0][1], "choice", options=options)
        open_form(self, title, [choice, *fields], callback, "Adicionar")

    # Workouts

    def _draw_workouts(self) -> None:
        workouts = self.gym.workouts()
        if not workouts:
            self._empty(
                "Monte os treinos da semana",
                "Dê um nome, como Treino A, escolha os dias e coloque os exercícios. No dia certo ele já abre sozinho.",
                "Criar treino",
                self.edit_workout,
            )
            return
        self.content.addLayout(row(1, button("Novo treino", self.edit_workout, "plus", primary=True)))
        self.content.addWidget(self._week_card())
        for workout in workouts:
            self.content.addWidget(self._workout_card(workout))

    def _workout_card(self, workout: GymWorkout) -> QWidget:
        days = ", ".join(WEEKDAYS[day][1] for day in workout.days) or "Sem dia marcado"
        frame, layout = card(
            "",
            row(
                label(workout.name, "SectionTitle", wrap=False),
                label(days, wrap=False),
                1,
                button("Exercício", lambda: self.add_item(workout), "plus"),
                button("", lambda: self.edit_workout(workout), "edit", tooltip=f"Editar {workout.name}"),
                button("", lambda: self.remove_workout(workout), "delete", tooltip=f"Excluir {workout.name}"),
            ),
        )
        self._add_about(layout, workout)
        items, options = self.gym.items(workout.id), self.gym.options(workout.id)
        if not items:
            layout.addWidget(label("Nenhum exercício ainda."))
        for index, (item, exercise) in enumerate(items):
            up = button(
                "",
                lambda i=item.id: self._change(self.gym.move_item, workout.id, i, -1),
                "up",
                tooltip=f"Subir {exercise.name}",
            )
            down = button(
                "",
                lambda i=item.id: self._change(self.gym.move_item, workout.id, i, 1),
                "down",
                tooltip=f"Descer {exercise.name}",
            )
            up.setEnabled(index > 0)
            down.setEnabled(index < len(items) - 1)
            plan = f"{item.sets} × {goal_text(exercise.kind, item.reps, item.reps_max)}"
            if exercise.rest_seconds:
                plan += f", descanso de {rest_text(exercise)}"
            layout.addLayout(
                row(
                    label(f"{index + 1}. {exercise.name}", "", wrap=False),
                    label(plan, wrap=False),
                    1,
                    up,
                    down,
                    button("", lambda i=item.id, e=exercise: self.edit_options(i, e), "restore", tooltip=f"Opções no lugar de {exercise.name}"),
                    button(
                        "",
                        lambda i=item, e=exercise: self.edit_item(i, e),
                        "edit",
                        tooltip=f"Mudar séries de {exercise.name}",
                    ),
                    button(
                        "",
                        lambda i=item.id: self._change(self.gym.remove_item, i),
                        "close",
                        tooltip=f"Tirar {exercise.name} do treino",
                    ),
                )
            )
            if exercise.id in options:
                names = "; ".join(f"{_option_name(place + 1)}: {one.name}" for place, one in enumerate(options[exercise.id]))
                layout.addWidget(label(names))
            if exercise.notes:
                layout.addWidget(label(exercise.notes))
        return frame

    def edit_workout(self, workout: GymWorkout | None = None) -> None:
        def save(values: dict) -> None:
            self.gym.save_workout(**values, workout_id=workout.id if workout else None)
            self._saved()

        open_form(
            self,
            "Editar treino" if workout else "Novo treino",
            [
                Field("name", "Nome", workout.name if workout else "", limit=60, hint="Ex.: Treino A, Peito e tríceps"),
                Field("days", "Dias", workout.days if workout else [], "days"),
                Field("about", "Descrição", workout.about if workout else "", "text", hint="Ex.: foco em peito, com ombros leves"),
                *(
                    Field(key, title, (getattr(workout, key), getattr(workout, f"{key}_max")) if workout else (0, 0), "range", MOST[key], unit)
                    for key, title, unit in (("cardio", "Cardio", "min"), ("minutes", "Duração", "min"), ("calories", "Gasto estimado", "kcal"))
                ),
            ],
            save,
        )

    def remove_workout(self, workout: GymWorkout) -> None:
        confirm(
            self,
            f"Excluir {workout.name}?",
            "As séries que você já registrou continuam na evolução.",
            "Excluir",
            lambda: self._change(self.gym.remove_workout, workout.id),
        )

    def add_item(self, workout: GymWorkout) -> None:
        def save(values: dict) -> None:
            exercise = self.gym.exercise(values["exercise"])
            # Ten seconds is no goal for a plank or a treadmill, so a timed one starts at a minute.
            reps = (60, 0) if exercise.kind == "time" else values["reps"]
            self.gym.add_item(workout.id, exercise.id, values["sets"], *reps)
            self._saved()

        self._choose_exercise(
            f"Exercício em {workout.name}",
            save,
            Field("sets", "Séries", 3, "number", 20),
            Field("reps", "Repetições", (10, 0), "range", MAX_REPS["reps"]),
            Field("about", "", "O segundo número é só para uma faixa, como 8 até 12. Nos exercícios por tempo, ajuste depois no lápis.", "note"),
        )

    def edit_item(self, item: GymItem, exercise: GymExercise) -> None:
        def save(values: dict) -> None:
            self.gym.plan_item(item.id, values["sets"], *values["reps"])
            self._saved()

        title = "Segundos" if exercise.kind == "time" else "Repetições"
        open_form(
            self,
            exercise.name,
            [
                Field("sets", "Séries", item.sets, "number", 20),
                Field("reps", title, (item.reps, item.reps_max), "range", MAX_REPS[exercise.kind]),
            ],
            save,
        )

    # Exercises

    def _draw_exercises(self) -> None:
        exercises = self.gym.exercises()
        if not exercises:
            self._empty(
                "Nenhum exercício ainda",
                "Escolha os que você faz em uma lista pronta. O que faltar você cria com o nome que quiser.",
                "Escolher exercícios",
                self.pick_ready,
            )
            return
        fix = [button("Arrumar grupos", self.fix_groups, "category")] if self.gym.misplaced() else []
        if untold := self.gym.untold():
            fix.insert(0, button(f"Como o peso é contado ({len(untold)})", self.tell_counts, "dumbbell"))
        self.content.addLayout(
            row(
                1,
                *fix,
                button("Lista pronta", self.pick_ready, "tasks"),
                button("Novo exercício", self.edit_exercise, "plus", primary=True),
            )
        )
        exercises.sort(key=lambda item: MUSCLES.index(item.muscle) if item.muscle in MUSCLES else len(MUSCLES))
        bests = self.gym.bests()
        for muscle, group in groupby(exercises, key=lambda item: item.muscle):
            frame, layout = card(muscle or "Outro")
            for item in group:
                about = [_value(item.kind, bests[item.id][-1].value, bests[item.id][-1].counted) if item.id in bests else KINDS.get(item.kind, "")]
                if item.rest_seconds:
                    about.append(f"descanso de {rest_text(item)}")
                line = row(self._small_picture(item))
                actions = row(1)
                if item.kind == "weight":
                    actions.addWidget(
                        button("Carga", lambda i=item: self.edit_load(i), "dumbbell", tooltip=f"Atualizar a carga de {item.name}")
                    )
                line.addLayout(
                    row(
                        label(item.name, "", wrap=False),
                        label(", ".join(about), wrap=False),
                        actions,
                        button("", lambda i=item: self.see_progress(i.id), "reports", tooltip=f"Evolução de {item.name}"),
                        button("", lambda i=item: self.edit_exercise(i), "edit", tooltip=f"Editar {item.name}"),
                        button("", lambda i=item: self.remove_exercise(i), "delete", tooltip=f"Excluir {item.name}"),
                    ),
                    1,
                )
                layout.addLayout(line)
            self.content.addWidget(frame)

    def _small_picture(self, exercise: GymExercise) -> QWidget:
        """Always as wide, so that the names stay in line."""
        place = QWidget()
        place.setFixedWidth(2 * 40 + 6)
        if exercise.id in self.photos:
            line = row(photo_button(self, self.photos[exercise.id], exercise.name, 40), 1)
        else:
            drawing = drawing_of(exercise)
            line = row(DrawingView(drawing, 40, exercise.name), 1) if drawing else row(1)
        line.setContentsMargins(0, 0, 0, 0)
        place.setLayout(line)
        return place

    def edit_load(self, exercise: GymExercise) -> None:
        """Write the load by hand, without a set."""

        def save(values: dict) -> None:
            self.gym.set_load(exercise.id, values["weight"])
            self._saved()

        now = [item for item in self.gym.bests().get(exercise.id, []) if item.counted == exercise.counts]
        open_form(
            self,
            f"Carga de {exercise.name}",
            [
                Field("weight", "Carga de hoje", now[-1].value if now else 0, "decimal", MAX_WEIGHT, UNITS.get(exercise.counts, "kg")),
                Field("about", "", f"Ela entra na evolução. Se {'diminuir' if exercise.counts == ASSIST else 'subir'}, vira conquista, e dá para desfazer.", "note"),
            ],
            save,
        )

    def edit_counts(self, exercise: GymExercise) -> None:
        """How the weight is told. The numbers already written stay, and the person says how they were told."""

        def save(values: dict) -> None:
            self.gym.set_counts(exercise.id, values["counts"], values.get("earlier"))
            self._saved()

        fields = [Field("counts", "O número é", exercise.counts, "choice", options=COUNTS_OPTIONS)]
        fields += [Field(f"about_{key}", "", f"{COUNTS[key]}. {text}.", "note") for key, text in COUNTS_HELP.items()]
        if self.gym.has_weights(exercise.id):
            options = (("Já era assim", True), ("Era do jeito anterior", False))
            fields.append(Field("earlier", "O que já anotei", not exercise.counts, "choice", options=options))
            fields.append(Field("about", "", "Nenhum número muda. Cada jeito de contar tem o próprio recorde, e o volume soma os dois lados.", "note"))
        open_form(self, f"Peso de {exercise.name}", fields, save)

    def tell_counts(self) -> None:
        """Several exercises at once. What the name suggests comes chosen, for the person to check."""
        scroll, column = scroll_column()
        scroll.setFixedHeight(360)
        choices: list[tuple[int, QComboBox]] = []
        for exercise, suggested in self.gym.untold():
            choice = QComboBox()
            choice.setAccessibleName(f"Como o peso de {exercise.name} é contado")
            for text, key in COUNTS_OPTIONS:
                choice.addItem(text, key)
            choice.setCurrentIndex(choice.findData(suggested))
            choices.append((exercise.id, choice))
            line = row(label(exercise.name, ""), choice)
            line.setStretch(0, 1)
            column.addLayout(line)
        column.addStretch(1)
        about = label("Alguns já vêm com uma sugestão pelo nome. Confira antes de salvar. Os números que você anotou não mudam.")
        dialog, _notice, close = self._dialog("Como o peso é contado", about, scroll)

        def save() -> None:
            close()
            for exercise_id, choice in choices:
                if choice.currentData():
                    self.gym.set_counts(exercise_id, choice.currentData())
            self._saved()

        dialog.layout().addLayout(row(1, button("Cancelar", close), button("Salvar", save, "check", primary=True)))

    def edit_exercise(self, exercise: GymExercise | None = None) -> None:
        def save(values: dict) -> None:
            photo, counts = values.pop("photo"), values.pop("counts")
            values["rest_seconds"], values["rest_max"] = values.pop("rest")
            made = self.gym.save_exercise(**values, exercise_id=exercise.id if exercise else None)
            if photo != before:
                self.gym.set_photo(made, photo)
            if values["kind"] == "weight" and counts != self.gym.exercise(made).counts:
                self.gym.set_counts(made, counts)
            self._saved()

        before = self.photos.get(exercise.id) if exercise else None

        open_form(
            self,
            "Editar exercício" if exercise else "Novo exercício",
            [
                Field("name", "Nome", exercise.name if exercise else "", limit=60),
                Field(
                    "muscle",
                    "Grupo muscular",
                    exercise.muscle if exercise else MUSCLES[0],
                    "choice",
                    options=tuple((name, name) for name in MUSCLES),
                ),
                Field(
                    "kind",
                    "O que anotar",
                    exercise.kind if exercise else "weight",
                    "choice",
                    options=tuple((text, key) for key, text in KINDS.items()),
                ),
                Field("counts", "O peso é", exercise.counts if exercise else "", "choice", options=COUNTS_OPTIONS),
                Field(
                    "rest",
                    "Descanso (segundos)",
                    (exercise.rest_seconds, exercise.rest_max) if exercise else (90, 0),
                    "range",
                    MAX_REST,
                ),
                Field("notes", "Observações", exercise.notes if exercise else "", "text", hint="Ex.: banco na posição 4, ou na máquina"),
                Field("drawing", "Movimento", exercise.drawing if exercise else "", "drawing", hint=exercise.name if exercise else ""),
                Field("photo", "Foto", before, "photo"),
            ],
            save,
        )

    def remove_exercise(self, exercise: GymExercise) -> None:
        def run() -> None:
            if self._change(self.gym.remove_exercise, exercise.id):
                toast(self, "Exercício guardado com o histórico. Crie outro com o mesmo nome para ele voltar.")

        confirm(self, f"Excluir {exercise.name}?", "Ele também sai dos seus treinos.", "Excluir", run)

    def pick_ready(self) -> None:
        """Mark in a list the exercises to add."""
        scroll, column = scroll_column()
        scroll.setFixedHeight(360)
        boxes: list[tuple[QCheckBox, dict]] = []
        for muscle, group in groupby(self.gym.ready_exercises(), key=lambda item: item["muscle"]):
            column.addWidget(label(muscle, "SectionTitle", wrap=False))
            for item in group:
                box = QCheckBox(item["name"])
                boxes.append((box, item))
                column.addWidget(box)
        if not boxes:
            toast(self, "Você já tem todos os exercícios da lista pronta.")
            return
        dialog, _notice, close = self._dialog("Escolher exercícios", scroll)

        def save() -> None:
            chosen = [item for box, item in boxes if box.isChecked()]
            close()
            for item in chosen:
                self.gym.save_exercise(**item)
            self.view = "exercises" if chosen else self.view
            self._saved()

        create = button("Criar o meu", lambda: (close(), self.edit_exercise()), "plus")
        dialog.layout().addLayout(
            row(create, 1, button("Cancelar", close), button("Adicionar", save, "check", primary=True))
        )

    def fix_groups(self) -> None:
        """Exercises made before their group existed go to it. The person chooses which."""
        boxes, lines = [], []
        for exercise, muscle in self.gym.misplaced():
            box = QCheckBox(exercise.name)
            lines += [box, label(f"De {exercise.muscle} para {muscle}")]
            box.setChecked(True)
            boxes.append((box, exercise.id, muscle))
        dialog, _notice, close = self._dialog(
            "Arrumar grupos", label("Agora há grupos próprios para estes exercícios. O histórico continua igual."), *lines
        )

        def save() -> None:
            close()
            for box, exercise_id, muscle in boxes:
                if box.isChecked():
                    self.gym.set_muscle(exercise_id, muscle)
            self._saved()

        dialog.layout().addLayout(row(1, button("Cancelar", close), button("Mudar", save, "check", primary=True)))

    # Progress

    def see_progress(self, exercise_id: int) -> None:
        self.progress_of = exercise_id
        self.open_view("progress")

    def _draw_progress(self) -> None:
        exercises = self.gym.exercises() + self.gym.exercises(archived=True)
        bests = self.gym.bests()
        trained = [item for item in exercises if item.id in bests]
        if not trained:
            self._empty(
                "A evolução aparece depois do primeiro treino",
                "Registre as séries aqui ou no celular, e acompanhe a carga e o volume de cada exercício.",
                "Treinar",
                lambda: self.open_view("train"),
            )
            return
        latest = max(trained, key=lambda item: bests[item.id][-1].day)
        exercise = next((item for item in exercises if item.id == self.progress_of), latest)

        picker = QComboBox()
        picker.setAccessibleName("Exercício")
        picker.setMinimumWidth(280)
        for item in exercises:
            if item.id in bests or item.id == exercise.id:
                picker.addItem(item.name, item.id)
        picker.setCurrentIndex(picker.findData(exercise.id))
        picker.activated.connect(lambda _index: self.see_progress(picker.currentData()))
        header = row(picker)
        if exercise.kind == "weight" and not exercise.archived_at:
            header.addWidget(button("Atualizar carga", lambda: self.edit_load(exercise), "dumbbell"))
        header.addStretch(1)
        header.addWidget(label(self._week_text(), wrap=False))
        self.content.addLayout(header)

        if exercise.id in bests:
            self._draw_history(exercise, self.gym.history(exercise.id), bests[exercise.id])
        else:
            self.content.addWidget(card("", label("Nenhuma série deste exercício ainda."))[0])
        if muscles := self.gym.week().muscles:
            chart = BarList("Séries por grupo muscular nesta semana")
            chart.set_rows([(name, count, str(count)) for name, count in muscles])
            self.content.addWidget(card("Séries por grupo muscular nesta semana", chart)[0])

    def _draw_history(self, exercise: GymExercise, history: list[Day], bests: list[Best]) -> None:
        kind = exercise.kind
        way = bests[0].counted
        record = (min if way == ASSIST else max)(bests, key=lambda item: item.value)
        first, now = bests[0], bests[-1]
        best = "Menor ajuda" if way == ASSIST else BEST[kind]
        gain = now.value - first.value
        change = f"{'+' if gain > 0 else '−'}{_value(kind, abs(gain))} desde {_date(first.day)}" if gain else f"em {_date(now.day)}"
        told = {"total": ", total", "side": ", cada lado", "body": ", extra"}.get(way, "")  # The value has no room for it.
        cards = [
            StatCard("Ajuda atual" if way == ASSIST else NOW[kind] + told, _value(kind, now.value), change),
            StatCard(best + told, _value(kind, record.value), f"em {_date(record.day)}"),
        ]
        estimate = max((day.estimate for day in history), default=0)
        if estimate:
            note = f"estimativa, por séries de até {RELIABLE_REPS} repetições"
            cards.append(StatCard(f"Máxima para 1 repetição{told}", weight_text(round(estimate, 1)), note))
        if history:
            cards.append(StatCard("Dias treinados", str(len(history)), f"o último em {_date(history[-1].day)}"))
        stats = QGridLayout()
        stats.setSpacing(12)
        for column, item in enumerate(cards):
            stats.addWidget(item, 0, column)
            stats.setColumnStretch(column, 1)
        self.content.addLayout(stats)

        if len(bests) > 1:
            charts = [(f"{best} por dia", [(item.day, item.value, _value(kind, item.value, way)) for item in bests[-CHART_DAYS:]])]
            if kind == "weight" and len(history) > 1 and any(day.volume for day in history):
                volume = [(day.day, day.volume, f"{day.volume:,.0f} kg".replace(",", ".")) for day in history[-CHART_DAYS:]]
                charts.append(("Volume por dia, somando os dois lados" if way == "side" else "Volume por dia, carga × repetições", volume))
            for title, values in charts:
                chart = LineChart(title)
                chart.set_rows([(f"{day:%d/%m}", value, text) for day, value, text in values])
                self.content.addWidget(card(title, chart)[0])

        if not history:
            return
        frame, layout = card("Últimos treinos")
        for day in reversed(history[-10:]):
            when = label(_date(day.day), "", wrap=False)
            when.setFixedWidth(90)
            line = row(when, label(sets_text(kind, day.sets)))
            line.setStretch(1, 1)
            line.setAlignment(when, Qt.AlignmentFlag.AlignTop)
            layout.addLayout(line)
        self.content.addWidget(frame)


NOW = {"weight": "Carga atual", "reps": "Última vez", "time": "Última vez"}
COUNTS_OPTIONS = tuple((text, key) for key, text in COUNTS.items())
BEST = {"weight": "Maior carga", "reps": "Mais repetições", "time": "Maior tempo"}


def _option_name(index: int) -> str:
    return f"Opção {'ABCDEF'[index]}" if index else "Principal"


def _sets_count(count: int) -> str:
    return "1 série" if count == 1 else f"{count} séries"


def _value(kind: str, value: float, way: str = "") -> str:
    return weight_text(value, way) if kind == "weight" else goal_text(kind, int(value))


def _date(day: date) -> str:
    return f"{day:%d/%m}" if day.year == local_today().year else f"{day:%d/%m/%Y}"
