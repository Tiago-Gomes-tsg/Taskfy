from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.services.routine_service import MODELS, Routine
from taskfy.core.text import fold
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.widgets import (
    button,
    card,
    clear_layout,
    confirm,
    label,
    open_modal,
    page_layout,
    refills,
    row,
    run_busy,
    scroll_column,
)
from taskfy.ui.dialogs.routine_dialog import RoutineDialog
from taskfy.ui.icons.icon_loader import icon

NEW = Routine("", "", "routine", (), None, None)


class RoutinesPage(QWidget):
    """The routines of the person: use one, create, change and remove."""

    def __init__(self, services, runner, parent=None):
        super().__init__(parent)
        self.service, self.runner = services.routine_service, runner
        root = page_layout(self, "Rotinas", button("Nova rotina", self.create, "plus", primary=True))
        root.addWidget(label("Um toque prepara o computador e a casa. No celular, elas ficam em Mais, Rotinas."))
        self.empty = QWidget()
        column = QVBoxLayout(self.empty)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(EmptyState("Nenhuma rotina ainda", "Comece por uma destas. Você escolhe os programas antes de salvar."))
        self.models = [button(model["name"], lambda m=model: self.create(m), model["icon"]) for model in MODELS]
        column.addLayout(row(1, *self.models, 1))
        column.addStretch(1)
        root.addWidget(self.empty, 1)
        self.area, self.list = scroll_column()
        root.addWidget(self.area, 1)
        self.use_buttons = {}
        runner.changed.connect(self.refresh)

    @refills(lambda self: self.list)
    def refresh(self) -> None:
        clear_layout(self.list)
        self.use_buttons = {}
        routines = self.service.routines()
        self.empty.setVisible(not routines)
        self.area.setVisible(bool(routines))
        for item in routines:
            self.list.addWidget(self._card(item))
        self.list.addStretch(1)

    def _card(self, item: Routine) -> QWidget:
        picture = QLabel()
        picture.setPixmap(icon(item.icon, "primary").pixmap(QSize(26, 26)))
        picture.setFixedWidth(34)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(item.name, "TaskTitle"))
        texts.addWidget(label(item.summary()))
        now = self.runner.running == item.id
        use = button("Preparando..." if now else "Usar", lambda: self.runner.run(item.id), "play", primary=True)
        use.setAccessibleName(f"Usar {item.name}")
        use.setEnabled(not self.runner.running)
        self.use_buttons[item.id] = use
        line = row(
            picture,
            texts,
            use,
            button("", lambda: self.edit(item), "edit", tooltip=f"Editar {item.name}"),
            button("", lambda: self.remove(item), "delete", tooltip=f"Apagar {item.name}"),
        )
        line.setStretch(1, 1)
        line.setAlignment(picture, Qt.AlignmentFlag.AlignVCenter)
        frame, layout = card("", line)
        if problems := self.runner.problems.get(item.id):
            notice = label("O resto foi feito, mas isto não funcionou:\n" + "\n".join(problems), "InlineNotice")
            layout.addWidget(notice)
        return frame

    def create(self, model: dict | None = None) -> None:
        self._open("Nova rotina", NEW, model)

    def edit(self, item: Routine) -> None:
        self._open("Editar rotina", item)

    def _open(self, title: str, item: Routine, model: dict | None = None) -> None:
        def ready(found: object) -> None:
            programs, wallpapers, extras = found
            start = item
            if model:
                names = {fold(name) for name in model["programs"]}
                known = tuple(program for program in programs if fold(program["name"]) in names)
                start = Routine("", model["name"], model["icon"], known, model["volume"], None)
            self._show_form(title, start, programs, wallpapers, extras)

        run_busy(
            self,
            "Vendo o que este computador tem...",
            lambda: (self.service.programs(), self.service.wallpapers(), self.service.extras()),
            ready,
            "Não foi possível ver os programas.",
        )

    def _show_form(self, title: str, item: Routine, programs: list[dict], wallpapers: list[dict], extras: dict) -> None:
        dialog = RoutineDialog(title, item, programs, wallpapers, extras)
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)

        def submit() -> None:
            values = dialog.values()
            if values["wallpaper"] is None:
                dialog.notice.show_message("Escolha um papel de parede da lista, ou “Não mudar”.", timeout_ms=0)
                return
            try:
                self.service.save(**values, routine_id=item.id)
            except TaskfyError as exc:
                dialog.notice.show_message(str(exc), timeout_ms=0)
                return
            overlay.close()
            self.runner.problems.pop(item.id, None)
            self.refresh()

        dialog.submitted.connect(submit)

    def remove(self, item: Routine) -> None:
        def run() -> None:
            self.service.remove(item.id)
            self.refresh()

        confirm(self, f"Apagar {item.name}?", "Só a rotina some. Os programas e os aparelhos continuam como estão.", "Apagar", run)
