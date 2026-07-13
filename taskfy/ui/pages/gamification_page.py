from __future__ import annotations

from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from taskfy.ui.effects import apply_cartoon_shadow


class GamificationPage(QWidget):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Gamificacao")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.level = QLabel()
        self.level.setObjectName("StatValue")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        root.addWidget(self.level)
        root.addWidget(self.progress)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        root.addLayout(self.grid, 1)

    def refresh(self) -> None:
        self._clear()
        data = self.services.gamification_service.snapshot()
        self.level.setText(f"Nivel {data['level']} | {data['xp']} XP")
        self.progress.setValue(data["xp"] % 100)
        self.progress.setFormat(f"{data['xp'] % 100}/100 XP para o proximo nivel")
        cards = [
            ("Tarefas concluidas", str(data["completed_tasks"])),
            ("Tempo focado", f"{int(data['focus_seconds'] / 60)} min"),
            ("Livros", str(data["book_count"])),
            ("Flashcards", str(data["card_count"])),
            ("Para revisar", str(data["due_cards"])),
        ]
        for item in data["achievements"]:
            cards.append((item["title"], "Desbloqueada" if item["unlocked"] else "Pendente"))
        for index, (label, value) in enumerate(cards):
            self.grid.addWidget(self._stat_card(label, value), index // 2, index % 2)

    def _stat_card(self, label: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        apply_cartoon_shadow(card, offset=3)
        layout = QVBoxLayout(card)
        title = QLabel(label)
        title.setObjectName("StatTitle")
        title.setWordWrap(True)
        text = QLabel(value)
        text.setObjectName("TaskTitle")
        text.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(text)
        return card

    def _clear(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()
