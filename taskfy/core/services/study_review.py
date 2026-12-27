"""What the person has studied, for goals to count and for the AI to know what to suggest."""

from __future__ import annotations

from taskfy.core.repositories.study_review_repository import StudyReviewRepository
from taskfy.core.services.achievement_service import AchievementService, Measure
from taskfy.core.services.homework_service import is_late

HARD = 8


class StudyReview:
    def __init__(self, repository: StudyReviewRepository, homework, materials):
        self.repository = repository
        self.homework = homework
        self.materials = materials

    def measure(self, achievements: AchievementService) -> None:
        """The same keys exist on the phone, in celular/src/estudos.js."""
        decks, notebooks = self.repository.decks, self.repository.notebooks
        for key, title, unit, value, subjects in (
            ("study.reviews", "Cartões revisados", "cartões", lambda deck: self.repository.reviews(deck), decks),
            ("study.right", "Cartões lembrados", "cartões", lambda deck: self.repository.reviews(deck, right=True), decks),
            ("study.lessons", "Aulas vistas", "aulas", self.repository.lessons, notebooks),
            ("study.homework", "Deveres de casa feitos", "deveres", self.repository.homework_done, notebooks),
        ):
            achievements.add_measure(Measure(key, "study", title, unit, value, subjects))

    def text(self) -> str:
        """In few words, so that it costs few tokens."""
        lines = []
        for deck in self.repository.deck_facts():
            right = f"{round(100 * deck['right'] / deck['reviews'])}% lembrados" if deck["reviews"] else "nunca revisado"
            lines.append(f"Baralho {deck['name']}: {deck['cards']} cartões, {deck['reviews']} revisões em 30 dias, {right}")
        if hard := self.repository.hard_cards(HARD):
            lines.append("Cartões mais errados: " + "; ".join(f"{item['front'][:90]} ({item['missed']}x)" for item in hard))
        groups: dict[str, list[int]] = {}
        for item in self.materials.materials.list_all():
            if item.kind == "video" and item.for_ai:
                count = groups.setdefault(item.course or "Sem curso", [0, 0])
                count[0] += bool(item.seen_at)
                count[1] += 1
        lines += [f"Curso {name}: {seen} de {total} aulas vistas" for name, (seen, total) in groups.items()]
        items = self.homework.items()
        if items:
            done, late = sum(item.status == "done" for item in items), sum(map(is_late, items))
            lines.append(f"Deveres de casa: {done} feitos, {len(items) - done} abertos, {late} atrasados")
        return "\n".join(lines) or "Ainda não há estudos registrados."


