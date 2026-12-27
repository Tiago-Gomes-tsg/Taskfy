from __future__ import annotations

from datetime import datetime

from PySide6.QtWidgets import QVBoxLayout, QWidget

from taskfy.core.errors import ValidationError
from taskfy.integrations.system.cleaner import BUSY, GROUPS, LOOK, SAFE, Junk
from taskfy.integrations.system.places import size_text
from taskfy.ui.components.care_parts import VALUE, Tree, Work, show_folder, total_text
from taskfy.ui.components.check_list import open_link
from taskfy.ui.components.widgets import button, confirm, label, row, toast

STATES = {SAFE: "Pode apagar", LOOK: "Olhe antes", BUSY: "Em uso"}
NAMED = 8  # Lines written in full in the question.


class CleanPanel(QWidget):
    """What programs left behind. Nothing starts marked, and only what is marked goes."""

    def __init__(self, service):
        super().__init__()
        self.service = service
        self.found: list[Junk] = []
        self.summary = label("Veja o que dá para apagar", "SectionTitle")
        self.scan_button = button("Analisar", self.scan, "search", primary=True)
        self.safe_button = button("Marcar os que podem ser apagados", self.mark_safe, "check")
        self.none_button = button("Desmarcar tudo", lambda: self.tree.mark(lambda _junk: False))
        self.folder_button = button("Abrir pasta", self.open_folder, "folder")
        self.remove_button = button("Apagar marcados", self.ask, "delete", danger=True)
        self.work = Work(self.scan_button, self.safe_button, self.none_button, self.remove_button)
        self.tree = Tree("O que pode ser apagado", (("Item", 0), ("Tamanho", 90), ("Mexido em", 100), ("Situação", 110)))
        self.tree.itemChanged.connect(lambda *_: self._show_marked())
        self.tree.currentItemChanged.connect(lambda *_: self._show_reason())
        self.reason = label("")
        self.reason.setMinimumHeight(36)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        head = row(self.summary, button("Limpeza do Windows", lambda: open_link("ms-settings:storagesense")), self.scan_button)
        head.setStretch(0, 1)
        root.addLayout(head)
        root.addWidget(label(
            "Nada é apagado sozinho: marque e confirme. As conversas e os arquivos do Claude, os seus documentos e os dados do Taskfy nunca entram na lista."
        ))
        root.addWidget(self.work)
        root.addWidget(self.tree, 1)
        root.addWidget(self.reason)
        root.addLayout(row(self.safe_button, self.none_button, self.folder_button, 1, self.remove_button))
        self._show()

    def refresh(self) -> None:
        pass

    def scan(self) -> None:
        self.work.start(
            "Procurando...",
            lambda stop: self.service.cleaner.scan(stop, lambda text: self.work.say(f"Procurando: {text}")),
            self._found,
            "A análise não terminou.",
        )

    def _found(self, found: list[Junk]) -> None:
        self.found = found
        self._show()

    def _show(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        for key, title in GROUPS.items():
            inside = [junk for junk in self.found if junk.group == key]
            if not inside:
                continue
            group = self.tree.group([title, total_text([junk.size for junk in inside]), "", ""])
            for junk in inside:
                when = f"{datetime.fromtimestamp(junk.newest):%d/%m/%Y}" if junk.newest else ""
                # Without a box, so that marking the whole group leaves what is in use alone.
                self.tree.line(group, [junk.title, size_text(junk.size), when, STATES[junk.state]], junk, mark=junk.state != BUSY)
        self.tree.blockSignals(False)
        if self.found:
            safe = total_text([junk.size for junk in self.found if junk.state == SAFE])
            start = "Parou antes do fim: " if self.work.stop.is_set() else ""
            self.summary.setText(f"{start}{total_text([junk.size for junk in self.found])} encontrados, {safe} podem ser apagados")
        self._show_marked()
        self._show_reason()

    def _show_reason(self) -> None:
        item = self.tree.currentItem()
        junk = item.data(0, VALUE) if item else None
        self.folder_button.setEnabled(bool(junk and junk.paths))
        self.reason.setText(f"{junk.title}: {junk.why}" if junk else "Clique em uma linha para saber o que ela é.")

    def _show_marked(self) -> None:
        marked = self.marked()
        self.remove_button.setText(f"Apagar marcados ({total_text([junk.size for junk in marked])})" if marked else "Apagar marcados")
        self.remove_button.setEnabled(bool(marked) and not self.work.running)
        for one in (self.safe_button, self.none_button):
            one.setEnabled(bool(self.found) and not self.work.running)

    def marked(self) -> list[Junk]:
        return [item.data(0, VALUE) for item in self.tree.marked()]

    def mark_safe(self) -> None:
        self.tree.mark(lambda junk: junk.state == SAFE)

    def open_folder(self) -> None:
        item = self.tree.currentItem()
        if item and (junk := item.data(0, VALUE)) and junk.paths:
            show_folder(junk.paths[0])

    def ask(self) -> None:
        marked = self.marked()
        if not marked:
            return
        # What needs attention comes first and by name.
        order = sorted(marked, key=lambda junk: (junk.state != LOOK, -junk.size))
        lines = [f"{'Olhe antes: ' if junk.state == LOOK else ''}{junk.title} ({size_text(junk.size)})" for junk in order[:NAMED]]
        if len(order) > NAMED:
            lines.append(f"e mais {len(order) - NAMED}")
        text = "\n".join([*lines, "", "Não vai para a Lixeira: não há como voltar atrás."])
        confirm(self, f"Apagar {total_text([junk.size for junk in marked])}?", text, "Apagar", lambda: self.remove(marked))

    def remove(self, marked: list[Junk]) -> None:
        def work(stop) -> tuple[int, list[str], list[Junk]]:
            freed, problems, gone = 0, [], []
            for place, junk in enumerate(marked, start=1):
                if stop.is_set():
                    break
                self.work.say(f"Apagando {place} de {len(marked)}: {junk.title}")
                try:
                    freed += self.service.cleaner.remove(junk)
                    gone.append(junk)
                except (ValidationError, OSError) as exc:
                    problems.append(str(exc))
            return freed, problems, gone

        def done(result: tuple[int, list[str], list[Junk]]) -> None:
            freed, problems, gone = result
            self.found = [junk for junk in self.found if not any(junk is one for one in gone)]
            self._show()
            self.summary.setText(f"{size_text(freed)} liberados")
            if problems:
                self.reason.setText("Ficaram: " + " ".join(problems[:3]) + (f" E mais {len(problems) - 3}." if len(problems) > 3 else ""))
                toast(self, f"{len(problems)} item(ns) não foram apagados.")

        self.work.start("Apagando...", work, done, "A limpeza não terminou.")
