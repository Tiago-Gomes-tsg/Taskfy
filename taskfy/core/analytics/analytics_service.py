from __future__ import annotations

from collections import Counter

from taskfy.core.enums import TaskStatus
from taskfy.core.repositories.category_repository import CategoryRepository
from taskfy.core.repositories.focus_repository import FocusRepository
from taskfy.core.repositories.priority_repository import PriorityRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import last_days, local_day, local_today, utc_now_iso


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
        today = local_today()
        closed = {TaskStatus.DONE.value, TaskStatus.ARCHIVED.value}
        tasks_today = [
            task
            for task in all_tasks
            if task.status not in closed and local_day(task.due_datetime or task.end_datetime) == today
        ]
        focus_by_day = self.focus.seconds_by_day(14)
        focus_today = sum(row["seconds"] for row in focus_by_day if row["day"] == today.isoformat())
        completed_days = Counter(local_day(task.completed_at) for task in all_tasks if task.completed_at)
        completed = sum(completed_days.values())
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
            "focus_by_day": focus_by_day,
            "completed_days": set(completed_days),
            "done_today": completed_days[today],
            "done_by_day": [(day, completed_days[day]) for day in last_days(14)],
        }
