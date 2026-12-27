"""Homework: what to do, when, and changing the time as many times as needed."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, time, timedelta

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from taskfy.core.errors import ValidationError
from taskfy.core.models.entities import Homework, Material
from taskfy.core.services.homework_service import KINDS, MINUTES, MOST_MINUTES, is_late
from taskfy.core.time_utils import format_moment, local_now, to_local
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    refills,
    row,
    scroll_column,
    toast,
)

CHOICES = 8
DONE_SHOWN = 20
USUAL = {"cards": time(12, 30)}  # Without a schedule, the next day at this time.


def usual_time(kind: str) -> datetime:
    return datetime.combine((local_now() + timedelta(days=1)).date(), USUAL.get(kind, time(19, 0))).astimezone()


def ask_homework(
    source: QWidget,
    services,
    done: Callable[[Homework], object],
    *,
    notebook_id: int | None = None,
    material: Material | None = None,
) -> None:
    """The form of a new homework. It works without an AI."""
    notebooks = services.notebook_service.list_notebooks()
    if not notebooks:
        toast(source, "Crie um caderno antes. O dever de casa fica ligado a ele.")
        return
    service = services.homework_service
    kind = "lesson" if material else "exercises"
    slots = {slot.start: slot for slot in (*service.suggest("cards", 10), *service.suggest("exercises", 30))}
    whole = {slot.start for slot in service.suggest("exercises", 30)}
    free = [slots[start] for start in sorted(slots)][:CHOICES]
    options = [
        (format_moment(slot.start.isoformat()) + (f", {slot.label}" if slot.label else "") + ("" if slot.start in whole else " (só cartões)"), slot.start.isoformat())
        for slot in free
    ]
    first = next((slot.start for slot in free if slot.start in whole), usual_time(kind))
    known = {item.id for item in notebooks}
    chosen = next((item for item in (notebook_id, material and material.notebook_id) if item in known), notebooks[0].id)
    fields = [Field("notebook", "Caderno", chosen, "choice", options=tuple((item.name, item.id) for item in notebooks))]
    if material:
        fields.append(Field("about", "", f"Aula: {material.title}", "note"))
    else:
        kinds = tuple((name, key) for key, name in KINDS.items() if key != "lesson")
        fields.append(Field("kind", "Tipo", kind, "choice", options=kinds))
    fields.append(Field("what", "O que fazer", "", "text", hint="Ex.: exercícios 1 a 5 da página 32"))
    if options:
        fields.append(Field("slot", "Horário livre", first.isoformat(), "choice", options=(*options, ("Escolher abaixo", ""))))
    fields += [
        Field("day", "Dia", first.date().isoformat(), "date"),
        Field("time", "Hora", first.time(), "time"),
        Field("minutes", "Minutos", MINUTES[kind], "number", MOST_MINUTES),
    ]

    def save(values: dict) -> None:
        by_hand = datetime.combine(datetime.fromisoformat(values["day"]), values["time"]).astimezone()
        start = datetime.fromisoformat(values["slot"]) if values.get("slot") else by_hand
        made = service.give(
            values["notebook"], values.get("kind", kind), start, values["minutes"], values["what"], material
        )
        done(made)
        toast(source, f"Dever de casa marcado para {format_moment(made.start_datetime)}.")

    open_form(source, "Novo dever de casa", fields, save, "Marcar")


class HomeworkPanel(QWidget):
    changed = Signal()
    ai_requested = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.service = services.homework_service
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.ai_button = button("Pedir à IA", self.ai_requested.emit, "agent")
        new = button("Novo dever", self.create, "plus", primary=True)
        text = label("São tarefas com dia e hora. Atrasou ou mudou o dia? Troque o horário quando quiser.")
        head = row(text, self.ai_button, new)
        head.setStretch(0, 1)
        root.addLayout(head)
        scroll, self.items = scroll_column()
        root.addWidget(scroll, 1)

    def create(self) -> None:
        ask_homework(self, self.services, lambda _made: self._refresh_all())

    def _refresh_all(self) -> None:
        self.refresh()
        self.changed.emit()

    @refills(lambda self: self.items)
    def refresh(self) -> None:
        self.ai_button.setVisible(self.services.notebook_service.has_ai)
        clear_layout(self.items)
        items = self.service.items()
        waiting = [item for item in items if item.status != "done"]
        done = sorted((item for item in items if item.status == "done"), key=lambda item: item.completed_at or "", reverse=True)
        for item in waiting:
            self.items.addWidget(self._row(item))
        if not waiting:
            empty = EmptyState(
                "Nenhum dever aberto",
                "No fim do estudo, marque um exercício ou uma revisão para outro dia, como um professor faria.",
                "Novo dever",
            )
            empty.action_requested.connect(self.create)
            self.items.addWidget(empty)
        if done:
            self.items.addWidget(label("Feitos", "SectionTitle"))
            for item in done[:DONE_SHOWN]:
                self.items.addWidget(self._row(item))
        self.items.addStretch(1)

    def _row(self, item: Homework) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        done, late = item.status == "done", is_late(item)
        when = f"Feito {format_moment(item.completed_at)}" if done else format_moment(item.start_datetime or item.due_datetime, fallback="Sem dia")
        about = [f"Atrasado, era {when}" if late else when, item.notebook]
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(item.title, "TaskTitle"))
        texts.addWidget(ElidedLabel("  ·  ".join(filter(None, about)), "Muted"))
        layout = row(texts)
        layout.setStretch(0, 1)
        if done:
            layout.addWidget(button("Refazer", lambda: self._set_done(item, False), "restore"))
        else:
            layout.addWidget(button("Mudar horário", lambda: self.change_time(item), "calendar"))
            layout.addWidget(button("Feito", lambda: self._set_done(item, True), "check"))
        layout.addWidget(button("", lambda: self._delete(item), "delete", tooltip=f"Excluir {item.title}"))
        layout.setContentsMargins(14, 8, 10, 9)
        frame.setLayout(layout)
        return frame

    def _set_done(self, item: Homework, done: bool) -> None:
        self.service.set_done(item.id, done)
        self._refresh_all()

    def _delete(self, item: Homework) -> None:
        def delete() -> None:
            self.services.task_service.delete_task(item.task_id)
            self._refresh_all()

        confirm(self, "Excluir dever de casa?", f"“{item.title}” vai para a lixeira das tarefas.", "Excluir", delete)

    def change_time(self, item: Homework) -> None:
        start = to_local(item.start_datetime or item.due_datetime) or usual_time(item.kind)
        if start < local_now():
            start = next((slot.start for slot in self.service.suggest(item.kind)), usual_time(item.kind))

        def save(values: dict) -> None:
            moment = datetime.combine(datetime.fromisoformat(values["day"]), values["time"]).astimezone()
            if moment < local_now() - timedelta(minutes=1):
                raise ValidationError("Este horário já passou.")
            self.service.change_time(item.id, moment)
            self._refresh_all()

        fields = [Field("day", "Dia", start.date().isoformat(), "date"), Field("time", "Hora", start.time(), "time")]
        open_form(self, "Mudar horário", fields, save)
