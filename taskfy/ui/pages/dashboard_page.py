from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from taskfy.core.time_utils import MONTHS, WEEKDAYS, format_duration, local_day, local_now, to_local
from taskfy.ui.components.briefing_card import BriefingCard
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.mini_globe import MiniGlobe
from taskfy.ui.components.quick_add import QuickAdd
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.task_card import TaskList
from taskfy.ui.components.widgets import PAGE_MARGINS, button, label, row

ROOM_FOR_ALL = 710


class DashboardPage(QWidget):
    """What needs attention today."""

    review_requested = Signal()
    navigate_requested = Signal(str)

    def __init__(self, services, actions, teller, parent=None):
        super().__init__(parent)
        self.services = services
        root = QVBoxLayout(self)
        root.setContentsMargins(*PAGE_MARGINS)
        root.setSpacing(12)
        self.greeting = label("", "PageTitle", wrap=False)
        self.date = label("", wrap=False)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(self.greeting)
        texts.addWidget(self.date)
        self.teller = teller
        self.briefing = BriefingCard(services, teller)
        self.briefing.page_requested.connect(self.navigate_requested)
        self.briefing.put_away.connect(self._show_briefing)
        self.briefing_button = button("Resumo do dia", self.briefing.bring_back, "list")
        root.addLayout(row(texts, 1, self.briefing_button, button("Nova tarefa", actions.create, "edit")))
        self.quick_add = QuickAdd(services, actions)
        root.addWidget(self.quick_add)
        root.addWidget(self.briefing)

        self.list = TaskList(actions)
        side = QVBoxLayout()
        side.setSpacing(10)
        self.cards = {
            "done": StatCard("Concluídas hoje"),
            "focus": StatCard("Foco hoje"),
            "streak": StatCard("Sequência"),
            "cards": StatCard("Flashcards para revisar"),
        }
        for card in self.cards.values():
            card.setFixedWidth(224)
            side.addWidget(card)
        self.review_button = button("Revisar agora", self.review_requested.emit, "check")
        side.addWidget(self.review_button)
        self.globe = MiniGlobe()
        self.globe.setFixedWidth(224)
        self.globe.clicked.connect(lambda: self.navigate_requested.emit("world"))
        side.addWidget(self.globe, 1)
        side.addStretch(0)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.list.widget, 1)
        body.addLayout(side)
        root.addLayout(body, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_cards()

    def _fit_cards(self) -> None:
        """In a low window the cards would be cut. The sidebar also shows the days in a row."""
        left, _top, right, _bottom = PAGE_MARGINS
        width = self.width() - left - right
        taken = 0 if self.briefing.isHidden() else self.briefing.layout().totalHeightForWidth(width) + self.layout().spacing()
        room = self.height() - taken
        self.cards["streak"].setVisible(room >= ROOM_FOR_ALL)
        self.cards["focus"].setVisible(room >= ROOM_FOR_ALL - 100)

    def _show_briefing(self) -> None:
        hidden = self.briefing.hidden_today()
        self.briefing.setVisible(not hidden)
        self.briefing_button.setVisible(hidden)
        if not hidden:
            self.teller.look()
            self.briefing.refresh()
        self._fit_cards()

    def refresh(self) -> None:
        self._show_briefing()
        now = local_now()
        today = now.date()
        profile = self.services.profile_service.get_profile()
        part = "Bom dia" if 5 <= now.hour < 12 else "Boa tarde" if 12 <= now.hour < 18 else "Boa noite"
        hide_name = profile.privacy_mode or not profile.name.strip()
        self.greeting.setText(part if hide_name else f"{part}, {profile.name}")
        weekday = WEEKDAYS[today.weekday()] + ("-feira" if today.weekday() < 5 else "")
        self.date.setText(f"{weekday.capitalize()}, {today.day} de {MONTHS[today.month - 1]}")

        groups: dict[str, list] = {name: [] for name in ("late", "today", "doing", "week", "later", "none")}
        for task in self.services.task_service.list_tasks(sort_by="due"):
            if task.status in {"done", "archived"}:
                continue
            due = to_local(task.due_datetime or task.end_datetime)
            if due and due < now:
                key = "late"
            elif due and due.date() == today:
                key = "today"
            elif task.status == "in_progress":
                key = "doing"
            elif not due:
                key = "none"
            else:
                key = "week" if due.date() <= today + timedelta(days=7) else "later"
            groups[key].append(task)
        self.list.set_groups(
            [
                ("Atrasadas", "danger", groups["late"]),
                ("Hoje", "", groups["today"]),
                ("Em andamento", "", groups["doing"]),
                ("Próximos 7 dias", "", groups["week"]),
                ("Sem prazo", "", groups["none"]),
                ("Mais adiante", "", groups["later"]),
            ],
            lambda: EmptyState("Nada pendente", "Escreva uma tarefa no campo acima para começar."),
        )
        self._refresh_cards(today)

    def _refresh_cards(self, today) -> None:
        data = self.services.analytics_service.dashboard()
        progress = self.services.gamification_service.snapshot(data)
        done, left = data["done_today"], data["today"]
        self.cards["done"].set_values(str(done), f"{left} ainda com prazo para hoje" if left else "")
        sessions = [
            item
            for item in self.services.focus_service.list_recent(100)
            if local_day(item.started_at) == today and item.state in {"stopped", "completed"}
        ]
        count = len(sessions)
        self.cards["focus"].set_values(
            format_duration(data["focus_today_seconds"]),
            f"{count} sessão" if count == 1 else f"{count} sessões",
        )
        fire = next((item for item in self.services.schedule_service.streaks() if item.key == "study"), None)
        streak = fire.count if fire else max(progress["streaks"].values(), default=0)
        about = "em atividade"
        if fire:
            about = {"done": "de estudo, hoje já conta", "due": "de estudo, falta hoje"}.get(fire.today, "de estudo")
        self.cards["streak"].set_values(f"{streak} dia" if streak == 1 else f"{streak} dias", about)
        due = progress["due_cards"]
        self.cards["cards"].set_values(str(due))
        self.cards["cards"].setVisible(progress["card_count"] > 0)
        self.review_button.setVisible(due > 0)
        self.globe.spinning = self.globe.animated and self.services.settings_service.get_bool("world.spin", True)
