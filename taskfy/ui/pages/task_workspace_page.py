from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QThreadPool, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.task_detail_dialog import TaskDetailDialog
from taskfy.ui.dialogs.task_dialog import TaskDialog
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.pages.kanban_page import KanbanPage
from taskfy.ui.pages.table_page import TablePage
from taskfy.ui.pages.tasks_page import TasksPage
from taskfy.ui.utils.worker import Worker


class TaskWorkspacePage(QWidget):
    data_changed = Signal()
    focus_requested = Signal(int)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.mode_buttons: dict[str, QPushButton] = {}
        self.thread_pool = QThreadPool.globalInstance()
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("Tarefas")
        title.setObjectName("PageTitle")
        new_button = QPushButton("Nova tarefa")
        new_button.setObjectName("PrimaryButton")
        new_button.setProperty("buttonRole", "toolbar")
        new_button.setIcon(icon("tasks"))
        new_button.clicked.connect(self.create_task)
        header.addWidget(title, 1)
        header.addWidget(new_button)
        root.addLayout(header)

        modes = QHBoxLayout()
        for key, label, icon_name in [
            ("list", "Lista", "list"),
            ("kanban", "Kanban", "kanban"),
            ("table", "Tabela", "table"),
        ]:
            button = QPushButton(label)
            button.setProperty("buttonRole", "mode")
            button.setCheckable(True)
            button.setIcon(icon(icon_name))
            button.clicked.connect(lambda checked=False, k=key: self.set_mode(k))
            modes.addWidget(button)
            self.mode_buttons[key] = button
        modes.addStretch(1)
        root.addLayout(modes)

        hint = QLabel(
            "Arrastável: cards no Kanban. Sublistas: grupos da sidebar e listas de categorias/prioridades."
        )
        hint.setText(
            "Clique em uma tarefa para ver detalhes, subtarefas e documento vinculado. "
            "No Kanban, arraste cards entre colunas para mudar o status."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.stack = QStackedWidget()
        self.list_page = TasksPage(self.services, "Lista", embedded=True)
        self.list_page.task_editor = self._open_task_modal
        self.list_page.task_viewer = self._open_task_detail
        self.kanban_page = KanbanPage(self.services, embedded=True)
        self.table_page = TablePage(self.services, embedded=True)
        for page in (self.list_page, self.kanban_page, self.table_page):
            page.data_changed.connect(self._child_changed)
            focus_signal = getattr(page, "focus_requested", None)
            if focus_signal:
                focus_signal.connect(self.focus_requested.emit)
            edit_signal = getattr(page, "edit_requested", None)
            if edit_signal:
                edit_signal.connect(self.edit_task)
            detail_signal = getattr(page, "detail_requested", None)
            if detail_signal:
                detail_signal.connect(self._open_task_detail)
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        self.set_mode("list")

    def refresh(self) -> None:
        for page in (self.list_page, self.kanban_page, self.table_page):
            page.refresh()

    def set_mode(self, key: str) -> None:
        index = {"list": 0, "kanban": 1, "table": 2}[key]
        self.stack.setCurrentIndex(index)
        for item_key, button in self.mode_buttons.items():
            button.setChecked(item_key == key)
        self._motion_button(self.mode_buttons[key])
        self.refresh()

    def create_task(self) -> None:
        self._open_task_modal()

    def edit_task(self, task_id: int) -> None:
        self._open_task_modal(task_id)

    def _open_task_detail(self, task_id: int) -> None:
        dialog = TaskDetailDialog(self.services, task_id, self)
        overlay = ModalOverlay(dialog, self.window().centralWidget())
        dialog.closed.connect(overlay.close)
        dialog.data_changed.connect(self._child_changed)
        dialog.edit_requested.connect(lambda selected_id: self._edit_from_detail(selected_id, overlay))
        dialog.focus_requested.connect(lambda selected_id: self._focus_from_detail(selected_id, overlay))
        overlay.show()

    def _edit_from_detail(self, task_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        self.edit_task(task_id)

    def _focus_from_detail(self, task_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        self.focus_requested.emit(task_id)

    def _open_task_modal(self, task_id: int | None = None) -> None:
        task = self.services.task_service.get(task_id) if task_id else None
        dialog = TaskDialog(self.services, task, self)
        overlay = ModalOverlay(dialog, self.window().centralWidget())

        def save() -> None:
            try:
                if task_id:
                    task = self.services.task_service.update_task(task_id, dialog.payload())
                else:
                    task = self.services.task_service.create_task(dialog.payload())
            except Exception as exc:
                self._modal_failed(dialog, str(exc))
                return
            self._sync_google_if_enabled(task.id)
            self._modal_saved(overlay)

        dialog.accepted.connect(save)
        dialog.rejected.connect(overlay.close)
        overlay.show()

    def _modal_saved(self, overlay: ModalOverlay) -> None:
        overlay.close()
        self._child_changed()

    def _modal_failed(self, dialog: TaskDialog, error: str) -> None:
        dialog.setEnabled(True)
        dialog.show_error(error.splitlines()[-1] if error else "Revise os dados da tarefa.")

    def _child_changed(self) -> None:
        self.refresh()
        self.data_changed.emit()

    def _sync_google_if_enabled(self, task_id: int) -> None:
        task = self.services.task_service.get(task_id)
        if not task.sync_enabled or not self.services.google_calendar.available():
            return
        worker = Worker(self.services.google_calendar.sync_task, task_id)
        worker.signals.finished.connect(lambda _result: self.services.notification_service.google_sync_completed())
        worker.signals.failed.connect(lambda _error: None)
        self.thread_pool.start(worker)

    def _motion_button(self, button: QPushButton) -> None:
        animation = QPropertyAnimation(button, b"minimumWidth", self)
        animation.setStartValue(max(button.minimumWidth(), button.width()))
        animation.setEndValue(button.width() + 18)
        animation.setDuration(120)
        animation.setEasingCurve(QEasingCurve.Type.OutBack)
        animation.finished.connect(lambda: button.setMinimumWidth(0))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
