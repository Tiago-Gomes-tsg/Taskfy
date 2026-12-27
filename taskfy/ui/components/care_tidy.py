from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QComboBox, QVBoxLayout, QWidget

from taskfy.core.time_utils import format_moment
from taskfy.integrations.system.places import size_text
from taskfy.integrations.system.tidy import WAYS, Move
from taskfy.ui.components.care_parts import VALUE, Tree, Work, show_folder, total_text
from taskfy.ui.components.widgets import button, label, row, toast
from taskfy.ui.utils.file_picker import pick_folder

USUAL = (
    ("Downloads", QStandardPaths.StandardLocation.DownloadLocation),
    ("Área de trabalho", QStandardPaths.StandardLocation.DesktopLocation),
    ("Documentos", QStandardPaths.StandardLocation.DocumentsLocation),
)
AGES = (("Todos os arquivos", 0), ("Parados há 7 dias", 7), ("Parados há 30 dias", 30), ("Parados há 6 meses", 180))


def usual_folders() -> list[tuple[str, Path]]:
    found = [(name, QStandardPaths.writableLocation(place)) for name, place in USUAL]
    return [(name, Path(path)) for name, path in found if path]


class TidyPanel(QWidget):
    """Loose files into folders. It shows where each one goes first, and can put everything back."""

    def __init__(self, service):
        super().__init__()
        self.service = service
        self.folder: Path | None = None
        self.summary = label("Arrume uma pasta bagunçada", "SectionTitle")
        self.where, self.way, self.age = QComboBox(), QComboBox(), QComboBox()
        for name, path in usual_folders():
            self.where.addItem(name, path)
        for key, text in WAYS.items():
            self.way.addItem(text, key)
        for text, days in AGES:
            self.age.addItem(text, days)
        for box, name in ((self.where, "Pasta"), (self.way, "Como separar"), (self.age, "Quais arquivos")):
            box.setAccessibleName(name)
        self.pick_button = button("Outra pasta", self.pick, "folder")
        self.plan_button = button("Ver como fica", self.plan, "search", primary=True)
        self.apply_button = button("Organizar", self.apply, "check", primary=True)
        self.undo_button = button("Desfazer", self.undo, "restore")
        self.work = Work(self.pick_button, self.plan_button, self.apply_button, self.undo_button)
        self.tree = Tree("Para onde vai cada arquivo", (("Vai para", 0), ("Tamanho", 100)))
        self.tree.itemChanged.connect(lambda *_: self._show_marked())

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        root.addWidget(self.summary)
        root.addWidget(label(
            "Só os arquivos soltos mudam de lugar. As pastas que já existem, atalhos, downloads pela metade e pastas de projeto ficam como estão. Nada é apagado nem trocado."
        ))
        root.addLayout(row(self.where, self.pick_button, self.way, self.age, 1, self.plan_button))
        root.addWidget(self.work)
        root.addWidget(self.tree, 1)
        root.addLayout(row(self.undo_button, 1, self.apply_button))
        self._show_marked()

    def refresh(self) -> None:
        self._show_undo()

    def _show_undo(self) -> None:
        last = self.service.tidier.last()
        self.undo_button.setVisible(bool(last))
        if last:
            self.undo_button.setText(f"Desfazer: {len(last['moves'])} arquivo(s) de {Path(last['folder']).name}, {format_moment(last['at'])}")

    def pick(self) -> None:
        if folder := pick_folder(self, "Escolher a pasta para organizar", self.service.places.home):
            self.where.addItem(folder.name or str(folder), folder)
            self.where.setCurrentIndex(self.where.count() - 1)
            self.plan()

    def plan(self) -> None:
        folder, way, age = self.where.currentData(), self.way.currentData(), self.age.currentData()

        def done(moves: list[Move]) -> None:
            self.folder = folder
            self._show(moves)

        self.work.start("Olhando a pasta...", lambda _stop: self.service.tidier.plan(folder, way, age), done, "Não deu para ler a pasta.")

    def _show(self, moves: list[Move]) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        groups: dict[str, list[Move]] = {}
        for move in moves:
            groups.setdefault(move.target.parent.name, []).append(move)
        for name, inside in groups.items():
            group = self.tree.group([f"{name} ({len(inside)})", total_text([move.size for move in inside])], opened=len(moves) <= 60)
            for move in inside:
                self.tree.line(group, [move.source.name, size_text(move.size)], move)
        self.tree.mark(lambda _move: True)
        self.tree.blockSignals(False)
        self.summary.setText(f"{len(moves)} arquivo(s) para organizar" if moves else "Nenhum arquivo solto para organizar")
        self._show_marked()

    def _show_marked(self) -> None:
        marked = self.tree.marked()
        self.apply_button.setText(f"Organizar {len(marked)} arquivo(s)" if marked else "Organizar")
        self.apply_button.setEnabled(bool(marked) and not self.work.running)

    def apply(self) -> None:
        """It can be undone, so it does not ask again: the list with the marks is the question."""
        folder, moves = self.folder, [line.data(0, VALUE) for line in self.tree.marked()]
        if not folder or not moves:
            return

        def done(result: tuple[int, list[str]]) -> None:
            moved, failed = result
            self.tree.clear()
            self._show_marked()
            self._show_undo()
            self.summary.setText(f"{moved} arquivo(s) organizados")
            toast(self, f"Não deu para mover {failed[0]}" + (f" e mais {len(failed) - 1}." if len(failed) > 1 else ".") if failed else "Pasta organizada.")
            if moved:
                show_folder(folder)

        self.work.start("Organizando...", lambda _stop: self.service.tidier.apply(folder, moves), done, "Não terminou.")

    def undo(self) -> None:
        def done(result: tuple[int, list[str]]) -> None:
            back, failed = result
            self.tree.clear()
            self._show_marked()
            self._show_undo()
            self.summary.setText(f"{back} arquivo(s) voltaram para o lugar")
            if failed:
                toast(self, f"{len(failed)} não voltaram, porque foram movidos, apagados ou estão abertos.")

        self.work.start("Desfazendo...", lambda _stop: self.service.tidier.undo(), done, "Não deu para desfazer.")
