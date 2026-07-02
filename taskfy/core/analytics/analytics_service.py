from __future__ import annotations

from collections import Counter

from taskfy.core.enums import TaskStatus
from taskfy.core.repositories.category_repository import CategoryRepository
from taskfy.core.repositories.focus_repository import FocusRepository
from taskfy.core.repositories.priority_repository import PriorityRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import utc_now_iso


class AnalyticsService:
    def __init__(
        self,
        tasks: TaskRepository,
        focus: FocusRepository,
        categories: CategoryRepository,
        priorities: PriorityRepository,
    ):
        self.tasks = tasks
        self.focus = focus
        self.categories = categories
        self.priorities = priorities

    def dashboard(self) -> dict:
        all_tasks = self.tasks.list_tasks(include_deleted=False, sort_by="updated")
        status_counts = Counter(task.status for task in all_tasks)
        overdue = self.tasks.overdue_tasks(utc_now_iso())
        today = utc_now_iso()[:10]
        tasks_today = [
            task
            for task in all_tasks
            if (task.due_datetime and task.due_datetime.startswith(today))
            or (task.end_datetime and task.end_datetime.startswith(today))
        ]
        focus_today = sum(
            item["seconds"]
            for item in self.focus.seconds_by_day(14)
            if item["day"] == today
        )
        completed = status_counts[TaskStatus.DONE.value]
        total = len(all_tasks)
        by_category = Counter(task.category_name or "Sem categoria" for task in all_tasks)
        by_priority = Counter(task.priority_name or "Sem prioridade" for task in all_tasks)

        return {
            "total": total,
            "pending": status_counts[TaskStatus.TODO.value],
            "in_progress": status_counts[TaskStatus.IN_PROGRESS.value],
            "done": completed,
            "archived": status_counts[TaskStatus.ARCHIVED.value],
            "overdue": len(overdue),
            "today": len(tasks_today),
            "focus_today_seconds": focus_today,
            "completion_rate": round((completed / total) * 100, 1) if total else 0.0,
            "top_category": by_category.most_common(1)[0][0] if by_category else "Sem dados",
            "top_priority": by_priority.most_common(1)[0][0] if by_priority else "Sem dados",
            "by_category": dict(by_category),
            "by_priority": dict(by_priority),
            "focus_by_day": self.focus.seconds_by_day(14),
        }

    def conversation_messages(self) -> list[str]:
        data = self.dashboard()
        messages = [
            f"Hoje você tem {data['today']} tarefas com prazo para hoje.",
            f"Existem {data['pending']} tarefas a fazer e {data['in_progress']} em andamento.",
            f"Sua taxa de conclusão atual é {data['completion_rate']}%.",
        ]
        if data["overdue"]:
            messages.append(f"Atenção: {data['overdue']} tarefas estão atrasadas.")
        if data["top_category"] != "Sem dados":
            messages.append(f"Sua categoria mais ativa é {data['top_category']}.")
        return messages
