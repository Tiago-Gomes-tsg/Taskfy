from __future__ import annotations

from datetime import datetime, timedelta

from taskfy.core.enums import FocusState, TaskStatus
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import FocusSession
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.focus_repository import FocusRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.services.task_service import TaskService
from taskfy.core.time_utils import parse_iso, utc_now, utc_now_iso


class FocusService:
    def __init__(
        self,
        focus: FocusRepository,
        tasks: TaskRepository,
        activity: ActivityRepository,
        task_service: TaskService,
    ):
        self.focus = focus
        self.tasks = tasks
        self.activity = activity
        self.task_service = task_service

    def active_session(self) -> FocusSession | None:
        return self.focus.active()

    def start(self, task_id: int | None, estimated_minutes: int | None = None) -> FocusSession:
        if self.focus.active():
            raise ValidationError("Já existe uma sessão de foco ativa.")
        if task_id is not None:
            task = self.tasks.get(task_id)
            if not task:
                raise NotFoundError("Tarefa não encontrada.")
            estimated_minutes = estimated_minutes or task.estimated_minutes
            self.task_service.set_status(task_id, TaskStatus.IN_PROGRESS.value)
        session = self.focus.create(task_id, estimated_minutes)
        self.activity.record("focus_started", "focus_session", session.id)
        return session

    def pause(self, session_id: int) -> FocusSession:
        session = self._get(session_id)
        if session.state != FocusState.RUNNING.value:
            raise ValidationError("A sessão precisa estar em execução para pausar.")
        updated = self.focus.update(
            session_id,
            {"state": FocusState.PAUSED.value, "last_paused_at": utc_now_iso()},
        )
        assert updated is not None
        self.activity.record("focus_paused", "focus_session", session_id)
        return updated

    def resume(self, session_id: int) -> FocusSession:
        session = self._get(session_id)
        if session.state != FocusState.PAUSED.value:
            raise ValidationError("A sessão precisa estar pausada para continuar.")
        pause_started = parse_iso(session.last_paused_at)
        added_pause = int((utc_now() - pause_started).total_seconds()) if pause_started else 0
        updated = self.focus.update(
            session_id,
            {
                "state": FocusState.RUNNING.value,
                "last_paused_at": None,
                "pause_seconds": session.pause_seconds + max(0, added_pause),
            },
        )
        assert updated is not None
        self.activity.record("focus_resumed", "focus_session", session_id)
        return updated

    def stop(self, session_id: int, *, complete_task: bool = False) -> FocusSession:
        session = self._get(session_id)
        if session.state not in {FocusState.RUNNING.value, FocusState.PAUSED.value}:
            return session

        elapsed_seconds = self.elapsed_seconds(session)
        state = FocusState.COMPLETED.value if complete_task else FocusState.STOPPED.value
        updated = self.focus.update(
            session_id,
            {
                "state": state,
                "ended_at": utc_now_iso(),
                "elapsed_seconds": elapsed_seconds,
                "last_paused_at": None,
            },
        )
        assert updated is not None
        if session.task_id is not None:
            self.tasks.add_actual_seconds(session.task_id, elapsed_seconds)
            if complete_task:
                self.task_service.complete_task(session.task_id)
        self.activity.record("focus_stopped", "focus_session", session_id)
        return updated

    def heartbeat(self, session: FocusSession) -> None:
        """Record the time so far, so a crash or power cut does not lose or inflate it."""
        self.focus.update(session.id, {"elapsed_seconds": self.elapsed_seconds(session)})

    def suspend(self) -> None:
        """Pause the running session, because the app is closing."""
        session = self.focus.active()
        if session and session.state == FocusState.RUNNING.value:
            self.heartbeat(session)
            self.pause(session.id)

    def recover(self) -> None:
        """Pause a session left running by a crash at the last moment it is known to have run."""
        session = self.focus.active()
        if not session or session.state != FocusState.RUNNING.value:
            return
        try:
            paused_at = parse_iso(session.started_at) + timedelta(seconds=session.pause_seconds + session.elapsed_seconds)
        except (TypeError, ValueError, OverflowError):  # Without a date, nobody knows for how long it ran.
            self.focus.update(session.id, {"state": FocusState.STOPPED.value})
            return
        self.focus.update(
            session.id,
            {
                "state": FocusState.PAUSED.value,
                "last_paused_at": paused_at.isoformat(timespec="seconds"),
            },
        )

    def elapsed_seconds(self, session: FocusSession, at: datetime | None = None) -> int:
        if session.state in {FocusState.STOPPED.value, FocusState.COMPLETED.value}:
            return max(0, session.elapsed_seconds)
        at = at or utc_now()
        started_at = parse_iso(session.started_at)
        if started_at is None:
            return session.elapsed_seconds
        pause_seconds = session.pause_seconds
        if session.state == FocusState.PAUSED.value and session.last_paused_at:
            paused_at = parse_iso(session.last_paused_at)
            if paused_at:
                at = paused_at
        return max(0, int((at - started_at).total_seconds()) - pause_seconds)

    def list_recent(self, limit: int = 100) -> list[FocusSession]:
        return self.focus.list_recent(limit)

    def _get(self, session_id: int) -> FocusSession:
        session = self.focus.get(session_id)
        if not session:
            raise NotFoundError("Sessão de foco não encontrada.")
        return session
