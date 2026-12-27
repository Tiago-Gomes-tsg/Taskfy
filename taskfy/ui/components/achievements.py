"""What any area needs to show its achievements: the list, the news of one just won, and undoing."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QProgressBar, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.services.achievement_service import (
    AREAS,
    MOST,
    Achievement,
    AchievementService,
    Measure,
    number_text,
)
from taskfy.core.time_utils import local_day
from taskfy.ui.components.decimal_input import DecimalInput
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import button, card, confirm, label, row, toast
from taskfy.ui.icons.icon_loader import icon

SHOWN = 60


def _star(name: str, side: int) -> QLabel:
    mark = QLabel()
    mark.setPixmap(icon(name, "primary" if name == "star_full" else "muted").pixmap(side, side))
    return mark


def _texts(title: str, detail: str) -> QVBoxLayout:
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(label(title, "TaskTitle"))
    if detail:
        texts.addWidget(label(detail))
    return texts


def ask_undo(source: QWidget, service: AchievementService, item: Achievement, done: Callable[[], object]) -> None:
    """Undo it, asking for the right value when the achievement came from a wrong one. `done` runs after it."""

    def run(values: dict | None = None) -> None:
        service.undo(item, values["value"] if values else None)
        done()
        toast(source, "Conquista desfeita.")

    if not item.fix:
        confirm(source, f"Desfazer {item.title}?", item.undo, "Desfazer", run)
        return
    fields = [
        Field("about", "", item.undo, "note"),
        Field("value", item.fix.label, item.fix.value, "decimal", 100_000, item.fix.unit),
    ]
    open_form(source, f"Desfazer {item.title}", fields, run, "Desfazer")


def news(
    source: QWidget,
    service: AchievementService,
    items: list[Achievement],
    changed: Callable[[], object],
    close: Callable[[], object],
) -> QWidget:
    """A notice for what was just won, with undoing at hand."""
    title = "Conquista nova" if len(items) == 1 else f"{len(items)} conquistas novas"
    header = row(_star("star_full", 20), label(title, "SectionTitle", wrap=False), 1)
    header.addWidget(button("", close, "close", tooltip="Fechar o aviso"))
    frame, layout = card("", header)
    for item in items:
        line = row(_texts(item.title, item.detail))
        line.setStretch(0, 1)
        if item.undo:
            line.addWidget(button("Desfazer", lambda i=item: ask_undo(source, service, i, changed), "restore"))
        layout.addLayout(line)
    return frame


class AchievementList(QWidget):
    """The goals and the achievements of one area. `changed` runs after anything here changes, and draws it again."""

    def __init__(self, service: AchievementService, area: str, changed: Callable[[], object]):
        super().__init__()
        self.service, self.area, self.changed = service, area, changed
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        earned, waiting = service.earned(area), service.waiting(area)
        add = button("Nova meta", self.create, "plus", primary=True)
        goals, column = card("", row(label("Metas", "SectionTitle", wrap=False), 1, add))
        if not waiting:
            column.addWidget(label("Crie uma meta e ela vira conquista quando você chegar lá."))
        for item in waiting:
            column.addLayout(self._goal(item))
        layout.addWidget(goals)
        won, column = card("", label(f"Conquistas  {len(earned)}", "SectionTitle", wrap=False))
        if not earned:
            column.addWidget(label("Nenhuma ainda."))
        for item in earned[:SHOWN]:
            column.addLayout(self._won(item))
        if len(earned) > SHOWN:
            column.addWidget(label(f"E mais {len(earned) - SHOWN}, mais antigas."))
        layout.addWidget(won)

    def _goal(self, item: Achievement):
        texts = _texts(item.title, item.detail)
        if not item.by_hand:
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(round(item.progress * 1000))
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setAccessibleName(f"{item.title}: {item.progress_text}")
            texts.addWidget(bar)
        texts.addWidget(label(item.progress_text))
        line = row(_star("star", 22), texts, spacing=12)
        line.setStretch(1, 1)
        if item.by_hand:
            line.addWidget(button("Consegui", lambda: self._do(self.service.give, item.goal_id), "check"))
        line.addWidget(self._remove(item))
        return line

    def _won(self, item: Achievement):
        day = local_day(item.earned_at)
        line = row(_star("star_full", 22), _texts(item.title, item.detail), spacing=12)
        line.setStretch(1, 1)
        line.addWidget(label(f"{day:%d/%m/%Y}" if day else "", wrap=False), 0, Qt.AlignmentFlag.AlignVCenter)
        if item.undo:
            undo = button("Desfazer", lambda: ask_undo(self, self.service, item, self.changed), "restore")
            line.addWidget(undo)
        if item.goal_id is not None:
            line.addWidget(self._remove(item))
        return line

    def _remove(self, item: Achievement) -> QWidget:
        def run() -> None:
            confirm(
                self,
                f"Excluir {item.title}?",
                "Ela sai da lista em todos os seus aparelhos.",
                "Excluir",
                lambda: self._do(self.service.remove, item.goal_id),
            )

        return button("", run, "delete", tooltip=f"Excluir {item.title}")

    def _do(self, action, *values) -> None:
        try:
            action(*values)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.changed()

    def create(self) -> None:
        """First what to count, because it says what else has to be asked."""
        options = (*((item.title, item.key) for item in self.service.measures(self.area)), ("Outra, que eu mesmo marco", ""))
        open_form(
            self,
            f"Nova meta de {AREAS[self.area]}",
            [Field("measure", "O que contar", options[0][1], "choice", options=options)],
            lambda values: self._details(values["measure"]),
            "Continuar",
        )

    def _details(self, key: str) -> None:
        measure: Measure | None = next((item for item in self.service.measures(self.area) if item.key == key), None)
        fields = []
        subjects = measure.subjects() if measure and measure.subjects else []
        if measure and measure.subjects:
            if not subjects:
                toast(self, "Ainda não há o que contar aqui.")
                return
            fields.append(Field("subject", "De qual", subjects[0], "choice", options=tuple((name, name) for name in subjects)))
        if measure:
            fields.append(Field("target", "Chegar a", 0, "decimal", MOST, measure.unit))
        else:
            fields.append(Field("detail", "Descrição", "", "text", hint="O que fazer para ganhar"))
        fields.append(Field("title", "Nome", "", limit=80, hint="Vazio usa a própria meta" if measure else "Ex.: Primeira barra fixa"))

        def save(values: dict) -> None:
            title = values["title"].strip()
            if measure and not title:
                what = values.get("subject") or measure.title
                title = f"{what}: {number_text(values['target'])} {measure.unit}".strip()
            self.service.create(
                self.area,
                title,
                values.get("detail", "")[:300],
                key,
                values.get("target", 1),
                values.get("subject", ""),
            )
            self.changed()

        dialog = open_form(self, measure.title if measure else "Nova meta", fields, save, "Criar")
        choice, amount = dialog.inputs.get("subject"), dialog.inputs.get("target")
        now = label("")
        if measure:

            def tell() -> None:
                value = measure.value(choice.currentData() if isinstance(choice, QComboBox) else "")
                now.setText(f"Hoje: {number_text(value)} {measure.unit}".strip())

            dialog.layout().insertWidget(dialog.layout().count() - 1, now)
            tell()
            if isinstance(choice, QComboBox):
                choice.currentIndexChanged.connect(tell)
            if isinstance(amount, DecimalInput):
                amount.selectAll()
