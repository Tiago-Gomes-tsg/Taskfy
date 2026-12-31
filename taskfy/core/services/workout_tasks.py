from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import GymExercise, GymItem, GymWorkout, Subtask, Task
from taskfy.core.services.gym_service import GymService, plain_words
from taskfy.core.services.task_service import MAX_TASK_TITLE_LENGTH, TaskService
from taskfy.core.text import fold
from taskfy.core.time_utils import local_day, local_today, to_local

# What a step says besides the exercise, as in "Supino reto 4x8 a 12 reps".
NOISE = {"x", "serie", "rep", "repeticao", "repeticoe", "kg", "min", "minuto", "s", "seg", "segundo", "ate", "descanso"}
GYM = ("treino", "academia", "musculacao")
MAX_STEPS = 50


@dataclass(frozen=True)
class Link:
    workout: GymWorkout | None
    steps: list[tuple[Subtask, int | None]]  # Each step with its exercise.
    items: list[GymItem]
    places: dict[int, int] = field(default_factory=dict)  # Each option of the workout with the exercise it replaces.

    @property
    def exercises(self) -> list[int]:
        """Of the steps, or of the workout when the task has no step."""
        found = [exercise for _step, exercise in self.steps if exercise] if self.steps else [item.exercise_id for item in self.items]
        return list(dict.fromkeys(found))

    def place(self, exercise_id: int) -> int:
        return self.places.get(exercise_id, exercise_id)

    def has(self, exercise_id: int) -> bool:
        return self.place(exercise_id) in {self.place(item) for item in self.exercises}

    def sets(self, exercise_id: int, done: dict) -> int:
        """How many of the sets done are of this exercise or of what took its place."""
        return sum(len(sets) for key, sets in done.items() if self.place(key) == self.place(exercise_id))

    def goal(self, exercise_id: int) -> int:
        return next((item.sets for item in self.items if item.exercise_id == self.place(exercise_id)), 1)


@dataclass
class Recorded:
    """The sets written because a step or a task was ticked."""

    added: list[int] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    other_day: bool = False  # Trained that day or now? Only the person knows, so nothing is made up.

    @property
    def note(self) -> str:
        parts = ["Esta tarefa é de outro dia, então a academia não mudou. Se você treinou hoje, registre as séries lá."] if self.other_day else []
        if count := len(self.added):
            parts.append(f"{'1 série foi' if count == 1 else f'{count} séries foram'} para a academia com a última carga.")
        if self.missing:
            parts.append(f"Registre a carga na academia: {', '.join(self.missing)}.")
        return " ".join(parts)


class WorkoutTasks:
    """The task of a workout and the gym page tell each other what was done.

    The link is in the names: a step with the name of an exercise is that exercise. Nothing else is kept, so tasks made
    before this, or on another device, count too. Only the device where the person acts writes, and the sync carries it.
    The rules are repeated in celular/src/treinos.js.
    """

    def __init__(self, tasks: TaskService, gym: GymService):
        self.tasks, self.gym = tasks, gym
        self.last: dict[int, Recorded] = {}  # By task, for the message and for the undo.
        tasks.workouts, gym.followed = self, self.trained

    # Reading

    def reader(self):
        known = {plain_words(item.name): item.id for item in self.gym.exercises()}
        workouts = self.gym.workouts()
        places = {item.id: self.gym.places(item.id) for item in workouts}
        inside = {item.id: [plan for plan, _exercise in self.gym.items(item.id)] for item in workouts}

        def read(task: Task, titles: list[Subtask] | None = None) -> Link | None:
            workout = _named(task.title, workouts)
            if not workout and titles is None and task.subtask_count < 2:
                return None
            if titles is None:
                titles = self.tasks.list_subtasks(task.id) if task.subtask_count else []
            steps = [(step, _exercise_of(step.title, known)) for step in titles]
            found = {exercise for _step, exercise in steps if exercise}
            if not workout:
                if len(found) < 2:
                    return None
                shared = {item.id: sum(plan.exercise_id in found for plan in inside[item.id]) for item in workouts}
                workout = max((item for item in workouts if shared[item.id]), key=lambda item: shared[item.id], default=None)
            return Link(workout, steps, inside[workout.id] if workout else [], places[workout.id] if workout else {})

        return read

    def link_of(self, task_id: int) -> Link | None:
        return self.reader()(self.tasks.get(task_id))

    def linked(self) -> list[tuple[Task, Link]]:
        """The open tasks of workouts, and the ones completed today."""
        read, today, found = self.reader(), local_today(), []
        for task in self.tasks.list_tasks():
            if task.status == "archived" or (task.status == "done" and local_day(task.completed_at) != today):
                continue
            if link := read(task):
                found.append((task, link))
        return found

    def task_of(self, workout_id: int) -> tuple[Task, Link] | None:
        return self._target(workout_id)

    def _target(self, workout_id: int | None, exercise_id: int | None = None) -> tuple[Task, Link] | None:
        """The task that training now fulfils: of today, a late one, one without a deadline or one still to come in the week.

        The ones of another day only count when the workout is theirs.
        """
        today = local_today()
        sunday = today + timedelta(days=6 - today.weekday())
        linked = self.linked()

        swap = self.gym.swap_of(today)
        usual = self.gym.usual_workout(today) if swap else None

        def same(link: Link) -> bool:
            return bool(workout_id and link.workout and link.workout.id == workout_id)

        finished = next((one for one in linked if one[0].status == "done" and same(one[1])), None)
        ranked = []
        for task, link in linked:
            if task.status == "done" or (exercise_id and not link.has(exercise_id)):
                continue
            if usual and usual.id != swap.workout_id and link.workout and link.workout.id == usual.id and not same(link):
                continue  # Another workout took the place of this one today.
            day = _day_of(task)
            if day == today:
                if exercise_id or same(link):
                    ranked.append(((0, not same(link), 0), task, link))
            elif finished or not same(link):
                continue  # Today's training already fulfilled a task: one more set is not for the next one.
            elif day is None:
                ranked.append(((2, False, 0), task, link))
            elif day < today:
                ranked.append(((1, False, -day.toordinal()), task, link))
            elif day <= sunday:
                ranked.append(((3, False, day.toordinal()), task, link))
        if ranked:
            return min(ranked, key=lambda item: item[0])[1:]
        return None if exercise_id else finished

    # The task follows its workout to another date

    def move(self, workout_id: int, day: date, to: date) -> None:
        for task, link in self.linked():
            if task.status != "done" and link.workout and link.workout.id == workout_id and _day_of(task) == day:
                self.tasks.update_task(task.id, _shifted(task, (to - day).days))

    def days_away(self, task: Task) -> int:
        """How far the task was taken from its usual date, so that the next one of a repetition goes back to it."""
        day = _day_of(task)
        swap = self.gym.swap_of(day) if day else None
        if not swap or not swap.makes_up:
            return 0
        link = self.reader()(task)
        mine = link and link.workout and link.workout.id == swap.workout_id
        return (day - date.fromisoformat(swap.makes_up)).days if mine else 0

    # From the gym to the task

    def trained(self, exercise_id: int, workout_id: int | None, *, removed: bool = False) -> None:
        """The step follows the sets of today, and the last one completes the task."""
        found = self._target(workout_id, exercise_id)
        if not found:
            return
        task, link = found
        today = self.gym.today()
        made, goal = link.sets(exercise_id, today), link.goal(exercise_id)
        if made != goal - 1 if removed else made < goal:
            return
        for step, exercise in link.steps:
            if exercise and link.place(exercise) == link.place(exercise_id) and step.completed == removed:
                self.tasks.subtasks.set_completed(step.id, not removed)
        if removed:
            return
        steps = self.tasks.list_subtasks(task.id)
        if all(step.completed for step in steps) if steps else all(link.sets(i.exercise_id, today) >= i.sets for i in link.items):
            self.tasks.complete_task(task.id)

    def ended(self, workout_id: int) -> None:
        """The person finished the training: its task is completed, even with a step to do."""
        found = self._target(workout_id)
        # With none of its exercises done, completing it would write sets that nobody did.
        if found and found[0].status != "done" and any(found[1].has(key) for key in self.gym.today()):
            self.tasks.complete_task(found[0].id)

    # From the task to the gym

    def ticked(self, subtask: Subtask) -> None:
        self.last.pop(subtask.task_id, None)
        task = self.tasks.get(subtask.task_id)
        link = self.reader()(task)
        exercise = next((exercise for step, exercise in link.steps if step.id == subtask.id), None) if link else None
        if exercise and not _for_today(task):
            self.last[task.id] = Recorded(other_day=True)
        elif exercise:
            self._record(task.id, link, [exercise])

    def finished(self, task: Task) -> None:
        """With a step ticked or a set done, the person already told what was done."""
        self.last.pop(task.id, None)
        link = self.reader()(task)
        if not link or any(step.completed for step, _exercise in link.steps):
            return
        if any(link.has(key) for key in self.gym.today()):
            return
        if not _for_today(task):
            self.last[task.id] = Recorded(other_day=True)
        else:
            self._record(task.id, link, link.exercises)

    def _record(self, task_id: int, link: Link, exercises: list[int]) -> None:
        """The planned sets, with the last load, of what has none today."""
        today, done = self.gym.today(), Recorded()
        for exercise_id in exercises:
            if link.sets(exercise_id, today):
                continue
            exercise = self.gym.exercise(exercise_id)
            weight, reps = self.gym.guess(exercise_id, next((i.reps for i in link.items if i.exercise_id == exercise_id), 0))
            # Without knowing the load or the repetitions, the person tells.
            if not reps or (exercise.kind == "weight" and not weight and not self.gym.last_same(exercise_id)):
                done.missing.append(exercise.name)
                continue
            workout_id = link.workout.id if link.workout else None
            done.added += [self.gym.record(exercise_id, reps, weight, workout_id) for _ in range(link.goal(exercise_id))]
        self.last[task_id] = done

    def note(self, task_id: int) -> str:
        return self.last[task_id].note if task_id in self.last else ""

    def forget(self, task_id: int) -> None:
        """Undo what the last tick of this task wrote in the gym."""
        if done := self.last.pop(task_id, None):
            for set_id in done.added:
                self.gym.gym.delete_set(set_id)

    # Making the link

    def connect(self, workout: GymWorkout, task_id: int | None = None, swaps: list[tuple[str, GymExercise]] = (), **fields) -> Task:
        """Link a task that exists, or make the one of the workout. `swaps` tells the exercise of steps with other names."""
        items = self.gym.items(workout.id)
        if not items:
            raise ValidationError(f"O treino {workout.name} ainda não tem exercícios.")
        title = title_of(workout)
        if task_id is None:
            day = local_day(fields.get("due_datetime"))
            for task, link in self.linked():
                if task.status != "done" and link.workout and link.workout.id == workout.id and _day_of(task) == day:
                    raise ValidationError(f"Já existe uma tarefa deste treino para esse dia: {task.title} ({task.id}). Ligue essa.")
        steps = self.tasks.list_subtasks(task_id) if task_id is not None else []
        titles = {step.id: step.title for step in steps}
        for name, exercise in swaps:
            step = next((item for item in steps if fold(item.title.strip()) == fold(name.strip())), None)
            if not step:
                raise NotFoundError(f"A tarefa não tem a etapa “{name}”. Etapas: {'; '.join(titles.values()) or 'nenhuma'}.")
            titles[step.id] = exercise.name
        known = {plain_words(item.name): item.id for item in self.gym.exercises()}
        places = self.gym.places(workout.id)
        has = {places.get(found, found) for found in (_exercise_of(name, known) for name in titles.values())}
        names = [*titles.values(), *(exercise.name for _item, exercise in items if exercise.id not in has)]
        if len(names) > MAX_STEPS:
            raise ValidationError(f"Uma tarefa tem até {MAX_STEPS} etapas.")
        if task_id is None:
            task = self.tasks.create_task({"title": title, "subtasks": names, **fields})
        else:
            for step in steps:
                if titles[step.id] != step.title:
                    self.tasks.subtasks.rename(step.id, titles[step.id])
            task = self.tasks.update_task(task_id, {"subtasks": names})
        link = self.link_of(task.id)
        if not link or not link.workout or link.workout.id != workout.id:
            room = MAX_TASK_TITLE_LENGTH - len(title) - 3
            task = self.tasks.update_task(task.id, {"title": f"{task.title[:room]} ({title})"})
            link = self.link_of(task.id)
        if _for_today(task):
            today = self.gym.today()  # What was already trained today arrives ticked.
            for step, exercise in link.steps:
                if exercise and not step.completed and link.sets(exercise, today) >= link.goal(exercise):
                    self.tasks.subtasks.set_completed(step.id, True)
        return self.tasks.get(task.id)


def title_of(workout: GymWorkout) -> str:
    return workout.name if " treino " in _words(workout.name) else f"Treino {workout.name}"


def _shifted(task: Task, days: int) -> dict:
    """The same times on another date."""
    moments = {name: to_local(getattr(task, name)) for name in ("start_datetime", "end_datetime", "due_datetime")}
    return {
        name: datetime.combine(moment.date() + timedelta(days=days), moment.time()).astimezone().isoformat(timespec="seconds")
        for name, moment in moments.items()
        if moment
    }


def _exercise_of(step: str, known: dict[tuple[str, ...], int]) -> int | None:
    """Never by resemblance."""
    head = re.split(r"[:(;,|–—]|\s-\s", re.sub(r"^[\s\d.)ºª-]+(?=[^\W\d_])", "", step))[0]
    bare = tuple(word for word in plain_words(re.sub(r"\d+|×", " ", head)) if word not in NOISE)
    return known.get(plain_words(step)) or known.get(plain_words(head)) or known.get(bare)


def _words(text: str) -> str:
    return f" {' '.join(re.findall(r'[a-z0-9]+', fold(text)))} "


def _named(title: str, workouts: list[GymWorkout]) -> GymWorkout | None:
    """The workout that the title tells, beside a word that shows it is a workout."""
    words = _words(title)
    if not any(f" {word} " in words for word in GYM):
        return None
    found = [item for item in workouts if _words(item.name).strip() and _words(item.name) in words]
    return max(found, key=lambda item: len(item.name), default=None)


def _day_of(task: Task) -> date | None:
    return local_day(task.due_datetime or task.end_datetime)


def _for_today(task: Task) -> bool:
    return _day_of(task) in (None, local_today())
