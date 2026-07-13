from __future__ import annotations

from datetime import timedelta

from taskfy.core.analytics.analytics_service import AnalyticsService
from taskfy.core.repositories.book_repository import BookRepository
from taskfy.core.repositories.flashcard_repository import FlashcardRepository
from taskfy.core.repositories.focus_repository import FocusRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import utc_now


class GamificationService:
    def __init__(
        self,
        analytics: AnalyticsService,
        tasks: TaskRepository,
        focus: FocusRepository,
        books: BookRepository,
        flashcards: FlashcardRepository,
    ):
        self.analytics = analytics
        self.tasks = tasks
        self.focus = focus
        self.books = books
        self.flashcards = flashcards

    def snapshot(self) -> dict:
        dashboard = self.analytics.dashboard()
        tasks = self.tasks.list_tasks(include_deleted=False, sort_by="updated")
        completed = dashboard["done"]
        focus_seconds = sum(row["seconds"] for row in self.focus.seconds_by_day(365))
        book_count = len(self.books.list_books())
        card_count = len(self.flashcards.list_cards())
        review_count = self.flashcards.review_count()
        due_cards = len(self.flashcards.list_cards(due_only=True))
        completed_days = {
            task.completed_at[:10]
            for task in tasks
            if task.completed_at and task.status == "done"
        }
        focus_days = {row["day"] for row in self.focus.seconds_by_day(365) if row["seconds"]}
        flashcard_days = set(self.flashcards.review_days())
        streaks = {
            "tasks": self._current_streak(completed_days),
            "focus": self._current_streak(focus_days),
            "flashcards": self._current_streak(flashcard_days),
        }
        xp = (
            completed * 10
            + int(focus_seconds / 300)
            + card_count * 2
            + review_count * 3
            + book_count * 15
            + sum(streaks.values()) * 5
        )
        level = int(xp / 100) + 1
        xp_into_level = xp % 100
        achievements = [
            self._achievement("Primeira tarefa criada", dashboard["total"] >= 1),
            self._achievement("Primeira tarefa concluida", completed >= 1),
            self._achievement("10 tarefas concluidas", completed >= 10),
            self._achievement("Primeiro foco registrado", focus_seconds > 0),
            self._achievement("Primeiro foco de 25 minutos", self._has_focus_session(25 * 60)),
            self._achievement("1 hora de foco", focus_seconds >= 3600),
            self._achievement("Semana sem tarefa atrasada", dashboard["overdue"] == 0 and completed >= 7),
            self._achievement("Primeiro livro adicionado", book_count >= 1),
            self._achievement("Primeiro flashcard criado", card_count >= 1),
            self._achievement("10 flashcards revisados", review_count >= 10),
            self._achievement("100 flashcards revisados", review_count >= 100),
            self._achievement("10 flashcards criados", card_count >= 10),
        ]
        return {
            "xp": xp,
            "level": level,
            "xp_into_level": xp_into_level,
            "xp_to_next_percent": xp_into_level,
            "completed_tasks": completed,
            "focus_seconds": focus_seconds,
            "book_count": book_count,
            "card_count": card_count,
            "review_count": review_count,
            "due_cards": due_cards,
            "streaks": streaks,
            "achievements": achievements,
        }

    def _achievement(self, title: str, unlocked: bool) -> dict:
        return {"title": title, "unlocked": unlocked}

    def _current_streak(self, days: set[str]) -> int:
        if not days:
            return 0
        current = utc_now().date()
        if current.isoformat() not in days:
            current -= timedelta(days=1)
        streak = 0
        while current.isoformat() in days:
            streak += 1
            current -= timedelta(days=1)
        return streak

    def _has_focus_session(self, min_seconds: int) -> bool:
        return any(session.elapsed_seconds >= min_seconds for session in self.focus.list_recent(500))
