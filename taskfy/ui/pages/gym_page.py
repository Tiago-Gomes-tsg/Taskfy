from __future__ import annotations

from datetime import date
from itertools import groupby

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import GymExercise, GymItem, GymSet, GymWorkout
from taskfy.core.services.gym_service import (
    KINDS,
    MAX_REPS,
    MAX_REST,
    MAX_WEIGHT,
    MOST,
    MUSCLES,
    RELIABLE_REPS,
    Best,
    Day,
    drawing_of,
    goal_text,
    plan_text,
    rest_text,
    set_text,
    weight_text,
)
from taskfy.core.time_utils import local_today
from taskfy.ui.components.achievements import AchievementList, news
from taskfy.ui.components.body_view import BodyView
from taskfy.ui.components.chart_widgets import BarList, LineChart
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.exercise_drawing import DrawingView
from taskfy.ui.components.form_dialog import WEEKDAYS, Field, open_form
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.photo_picker import photo_button
from taskfy.ui.components.set_input import SetInput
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
CHART_DAYS = 30


class GymPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.gym, self.body = services.gym_service, services.body_service
        self.achievements = self.gym.achievements
        self.won = []  # Just won, in the notice at the top.
        self.body_shown = ""
        self.view = "train"
        self.chosen: int | None = None  # Workout picked by hand. None follows the day of the week.
        self.chosen_on: date | None = None
        self.extras: list[int] = []  # Exercises added to today outside of the workout.
        self.progress_of: int | None = None
        self.inputs: dict[int, SetInput] = {}
        self.tabs = tab_bar(
            [
                ("train", "Treinar", "dumbbell"),
                ("workouts", "Treinos", "calendar"),
                ("exercises", "Exercícios", "tasks"),
                ("progress", "Evolução", "reports"),
                ("body", "Corpo", "profile"),
                ("achievements", "Conquistas", "star"),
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
        self.inputs = {}
        clear_layout(self.content)
        self.achievements.fresh("gym")  # What another device brought is not news.
        self.photos = self.gym.photos()
        self._draw_news()
        {
            "train": self._draw_train,
            "workouts": self._draw_workouts,
            "exercises": self._draw_exercises,
            "progress": self._draw_progress,
            "body": self._draw_body,
            "achievements": self._draw_achievements,
        }[self.view]()
        self.content.addStretch(1)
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
            return
        if self.chosen_on != local_today():
            self.chosen, self.chosen_on, self.extras = None, local_today(), []
        workouts = self.gym.workouts()
        today = self.gym.workout_for()
        workout_id = self.chosen if self.chosen is not None else today.id if today else FREE
        if workout_id not in {item.id for item in workouts}:
            workout_id = FREE

        picker = QComboBox()
        picker.setAccessibleName("Treino")
        picker.setMinimumWidth(240)
        for workout in workouts:
            picker.addItem(workout.name + (" (hoje)" if today and workout.id == today.id else ""), workout.id)
        picker.addItem("Treino livre", FREE)
        picker.setCurrentIndex(picker.findData(workout_id))
        picker.activated.connect(lambda _index: self._pick_workout(picker.currentData()))
        add = button("Outro exercício", self.add_extra, "plus")
        self.content.addLayout(row(picker, add, 1, label(self._week_text(), wrap=False)))
        if workout := next((item for item in workouts if item.id == workout_id), None):
            self._add_about(self.content, workout)

        done = self.gym.today()
        planned = {item.exercise_id: item for item, _exercise in self.gym.items(workout_id)}
        shown = [*planned, *(key for key in (*done, *self.extras) if key not in planned)]
        for exercise_id in dict.fromkeys(shown):
            exercise = exercises.get(exercise_id)
            if exercise:
                sets = done.get(exercise_id, [])
                self.content.addWidget(self._train_card(exercise, planned.get(exercise_id), sets, workout_id))
        if not shown:
            self._empty(
                "Nenhum exercício aqui ainda",
                "Adicione um exercício para registrar as séries, ou monte os treinos da semana na aba Treinos.",
                "Adicionar exercício",
                self.add_extra,
            )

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
        self, exercise: GymExercise, plan: GymItem | None, sets: list[GymSet], workout_id: int
    ) -> QWidget:
        last = self.gym.last_time(exercise.id)
        about = [exercise.muscle]
        if plan:
            about.append(f"{len(sets)} de {plan.sets} séries, meta de {goal_text(exercise.kind, plan.reps, plan.reps_max)}")
        previous = f"Última vez, {_date(last.day)}: {_sets_text(exercise.kind, last.sets)}" if last else "Primeira vez"
        if exercise.rest_seconds:
            previous += f". Descanso de {rest_text(exercise)}"

        entry = self.inputs[exercise.id] = SetInput(
            exercise.kind, *self.gym.guess(exercise.id, plan.reps if plan else 0)
        )
        finished = bool(plan and len(sets) >= plan.sets)
        save = button("Registrar série", lambda: self.log(exercise.id, workout_id), "check", primary=not finished)
        title = row(label(exercise.name, "SectionTitle", wrap=False), label(", ".join(about), wrap=False), 1)
        title.addWidget(button("", lambda: self.see_progress(exercise.id), "reports", tooltip=f"Evolução de {exercise.name}"))
        texts = QVBoxLayout()
        texts.setSpacing(6)
        texts.addLayout(title)
        texts.addWidget(label(previous))
        if exercise.notes:
            texts.addWidget(label(exercise.notes, ""))
        frame, layout = card("")
        layout.addLayout(self._with_pictures(exercise, texts, 72))
        if plan and not sets and (more := self.gym.suggestion(plan)):
            use = button(f"Usar {weight_text(more)}", lambda: entry.weight.setValue(more), "up")
            layout.addLayout(row(label("Você completou tudo da última vez. Que tal subir a carga?", "", wrap=False), use, 1))
        if sets:
            chips = QGridLayout()
            chips.setSpacing(6)
            for index, item in enumerate(sets):
                text = set_text(exercise.kind, item.weight, item.reps)
                chip = button(
                    f"{index + 1}ª  {text}",
                    lambda s=item: self.edit_set(exercise, s),
                    tooltip=f"Corrigir ou apagar a {index + 1}ª série de {exercise.name}: {text}",
                )
                chips.addWidget(chip, index // 5, index % 5)
            chips.setColumnStretch(5, 1)
            layout.addLayout(chips)
        layout.addLayout(row(entry, save, 1))
        return frame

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
        entry = SetInput(exercise.kind, item.weight, item.reps)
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
        items = self.gym.items(workout.id)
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
                about = [_value(item.kind, bests[item.id][-1].value) if item.id in bests else KINDS.get(item.kind, "")]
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

        now = self.gym.bests().get(exercise.id)
        open_form(
            self,
            f"Carga de {exercise.name}",
            [
                Field("weight", "Carga de hoje", now[-1].value if now else 0, "decimal", MAX_WEIGHT, "kg"),
                Field("about", "", "Ela entra na evolução. Se subir, vira conquista, e dá para desfazer.", "note"),
            ],
            save,
        )

    def edit_exercise(self, exercise: GymExercise | None = None) -> None:
        def save(values: dict) -> None:
            photo = values.pop("photo")
            values["rest_seconds"], values["rest_max"] = values.pop("rest")
            made = self.gym.save_exercise(**values, exercise_id=exercise.id if exercise else None)
            if photo != before:
                self.gym.set_photo(made, photo)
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
        record, first, now = max(bests, key=lambda item: item.value), bests[0], bests[-1]
        gain = now.value - first.value
        change = f"{'+' if gain > 0 else '−'}{_value(kind, abs(gain))} desde {_date(first.day)}" if gain else f"em {_date(now.day)}"
        cards = [
            StatCard(NOW[kind], _value(kind, now.value), change),
            StatCard(BEST[kind], _value(kind, record.value), f"em {_date(record.day)}"),
        ]
        estimate = max((day.estimate for day in history), default=0)
        if estimate:
            note = f"estimativa, por séries de até {RELIABLE_REPS} repetições"
            cards.append(StatCard("Carga máxima para 1 repetição", weight_text(round(estimate, 1)), note))
        if history:
            cards.append(StatCard("Dias treinados", str(len(history)), f"o último em {_date(history[-1].day)}"))
        stats = QGridLayout()
        stats.setSpacing(12)
        for column, item in enumerate(cards):
            stats.addWidget(item, 0, column)
            stats.setColumnStretch(column, 1)
        self.content.addLayout(stats)

        if len(bests) > 1:
            charts = [(f"{BEST[kind]} por dia", [(item.day, item.value, _value(kind, item.value)) for item in bests[-CHART_DAYS:]])]
            if kind == "weight" and len(history) > 1:
                volume = [(day.day, day.volume, f"{day.volume:,.0f} kg".replace(",", ".")) for day in history[-CHART_DAYS:]]
                charts.append(("Volume por dia, carga × repetições", volume))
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
            line = row(when, label(_sets_text(kind, day.sets)))
            line.setStretch(1, 1)
            line.setAlignment(when, Qt.AlignmentFlag.AlignTop)
            layout.addLayout(line)
        self.content.addWidget(frame)


NOW = {"weight": "Carga atual", "reps": "Última vez", "time": "Última vez"}
BEST = {"weight": "Maior carga", "reps": "Mais repetições", "time": "Maior tempo"}


def _value(kind: str, value: float) -> str:
    return weight_text(value) if kind == "weight" else goal_text(kind, int(value))


def _date(day: date) -> str:
    return f"{day:%d/%m}" if day.year == local_today().year else f"{day:%d/%m/%Y}"


def _sets_text(kind: str, sets: list[GymSet]) -> str:
    """Repeated loads are written once: 40 kg × 10, 10, 8 e 42,5 kg × 6."""
    if kind != "weight":
        return ", ".join(set_text(kind, item.weight, item.reps) for item in sets)
    groups = groupby(sets, key=lambda item: item.weight)
    return " e ".join(f"{weight_text(weight)} × {', '.join(str(item.reps) for item in group)}" for weight, group in groups)
