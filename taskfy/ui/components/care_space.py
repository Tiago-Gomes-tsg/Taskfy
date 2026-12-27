from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QStackedWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from taskfy.core.errors import ValidationError
from taskfy.integrations.system import space
from taskfy.integrations.system.places import size_text
from taskfy.integrations.system.space import BigFile, SpaceMap
from taskfy.ui.components.care_parts import (
    SHARE,
    VALUE,
    ShareBar,
    Tree,
    Work,
    show_folder,
    total_text,
)
from taskfy.ui.components.widgets import button, check_tab, confirm, label, row, tab_bar, toast
from taskfy.ui.utils.file_picker import pick_folder

VIEWS = (("folders", "Pastas", "folder"), ("large", "Arquivos grandes", "list"), ("repeated", "Repetidos", "copy"))
FILE_COLUMNS = (("Arquivo", 0), ("Tamanho", 90), ("Mexido em", 100), ("Pasta", 280))


class SpacePanel(QWidget):
    """What takes the room of a disk or folder. Files go to the recycle bin, never straight away."""

    def __init__(self, service):
        super().__init__()
        self.service = service
        self.map: SpaceMap | None = None
        self.summary = label("Veja o que ocupa espaço", "SectionTitle")
        self.where = QComboBox()
        self.where.setAccessibleName("Onde olhar")
        self.where.setMinimumWidth(225)
        for item in service.volumes():
            self.where.addItem(f"Disco {item['name']}", Path(item["path"]))
        self.where.addItem("Minha pasta de usuário", service.places.home)
        self.pick_button = button("Outra pasta", self.pick, "folder")
        self.scan_button = button("Analisar", self.scan, "search", primary=True)
        self.bin_button = button("Mandar para a Lixeira", self.ask, "delete", danger=True)
        self.newest_button = button("Marcar as cópias mais novas", self.mark_newest, "check")
        self.work = Work(self.scan_button, self.pick_button, self.bin_button, self.newest_button)
        self.views = tab_bar(VIEWS, self.set_view)
        self.folders = Tree("Pastas por tamanho", (("Pasta", 0), ("Tamanho", 90), ("Parte", 170)))
        self.bar = ShareBar(self.folders)
        self.folders.setItemDelegateForColumn(2, self.bar)
        self.folders.itemExpanded.connect(self._fill)
        self.large = Tree("Arquivos grandes", FILE_COLUMNS)
        self.repeated = Tree("Arquivos repetidos", FILE_COLUMNS)
        self.stack = QStackedWidget()
        for tree in (self.folders, self.large, self.repeated):
            self.stack.addWidget(tree)
            tree.itemChanged.connect(lambda *_: self._show_marked())
        self.hint = label("")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        head = row(self.summary, self.where, self.pick_button, self.scan_button)
        head.setStretch(0, 1)
        root.addLayout(head)
        root.addLayout(row(*self.views.values(), 1))
        root.addWidget(self.work)
        root.addWidget(self.stack, 1)
        root.addWidget(self.hint)
        root.addLayout(row(button("Abrir pasta", self.open_folder, "folder"), self.newest_button, 1, self.bin_button))
        self.set_view("folders")

    def refresh(self) -> None:
        pass

    def set_view(self, key: str) -> None:
        self.view = key
        check_tab(self.views, key)
        self.stack.setCurrentIndex(list(self.views).index(key))
        self.bin_button.setVisible(key != "folders")
        self.newest_button.setVisible(key == "repeated")
        self.hint.setText({
            "folders": "Só mostra. Abra a pasta para mexer nela. Pastas com menos de 10 MB ficam na soma da pasta de fora.",
            "large": "Os 200 maiores arquivos. Os do Windows e dos programas aparecem, mas não vão para a Lixeira.",
            "repeated": "Arquivos com o mesmo conteúdo, byte por byte, a partir de 1 MB. Pastas de programas e de projetos ficam de fora.",
        }[key])  # fmt: skip
        self._show_marked()

    def pick(self) -> None:
        if folder := pick_folder(self, "Escolher a pasta", self.service.places.home):
            self.where.addItem(folder.name or str(folder), folder)
            self.where.setCurrentIndex(self.where.count() - 1)
            self.scan()

    def scan(self) -> None:
        root = self.where.currentData()
        if self.view == "repeated":
            self.work.start(
                "Procurando arquivos do mesmo tamanho...",
                lambda stop: space.repeated(root, self.service.places, stop, self.work.say),
                self._show_repeated,
                "A busca não terminou.",
            )
            return
        self.work.start(
            "Somando as pastas...",
            lambda stop: space.scan(root, stop, lambda files, size: self.work.say(f"{files:,} arquivos, {size_text(size)}".replace(",", ".", 1) if files >= 1000 else "Somando as pastas...")),
            self._show_map,
            "A análise não terminou.",
        )

    # Folders

    def _show_map(self, found: SpaceMap) -> None:
        self.map = found
        refused = f". {found.refused} pastas só o administrador vê" if found.refused else ""
        self.summary.setText(f"{size_text(found.size)} em {found.root.name or found.root}{refused}")
        self.folders.clear()
        for path, size in found.folders.get(found.root, []):
            self._folder_line(None, path, size, found.size)
        self.large.blockSignals(True)
        self.large.clear()
        group = self.large.group(["Os maiores", total_text([item.size for item in found.largest]), "", ""])
        for item in found.largest:
            self._file_line(self.large, group, item)
        self.large.blockSignals(False)
        self._show_marked()

    def _folder_line(self, parent: QTreeWidgetItem | None, path: Path, size: int, whole: int) -> None:
        line = self.folders.line(parent, [path.name, size_text(size), ""], path, mark=False)
        line.setData(2, SHARE, size / whole if whole else 0)
        if self.map.folders.get(path):
            line.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    def _fill(self, line: QTreeWidgetItem) -> None:
        path = line.data(0, VALUE)
        if self.map and not line.childCount():
            for inside, size in self.map.folders.get(path, []):
                self._folder_line(line, inside, size, self.map.sizes[path])

    # Files

    def _file_line(self, tree: Tree, group: QTreeWidgetItem, item: BigFile) -> None:
        when = f"{datetime.fromtimestamp(item.modified):%d/%m/%Y}" if item.modified > 0 else ""
        tree.line(group, [item.path.name, size_text(item.size), when, str(item.path.parent)], item)

    def _show_repeated(self, groups: list[list[BigFile]]) -> None:
        self.repeated.blockSignals(True)
        self.repeated.clear()
        for same in groups:
            extra = same[0].size * (len(same) - 1)
            group = self.repeated.group([f"{len(same)} iguais: {same[0].path.name}", size_text(extra), "", "O que as cópias ocupam a mais"])
            for item in same:
                self._file_line(self.repeated, group, item)
        self.repeated.blockSignals(False)
        extra = sum(same[0].size * (len(same) - 1) for same in groups)
        self.summary.setText(f"{size_text(extra)} em cópias repetidas" if groups else "Nenhum arquivo repetido")
        self._show_marked()

    def _files(self) -> Tree:
        return self.repeated if self.view == "repeated" else self.large

    def mark_newest(self) -> None:
        """The oldest of each group is usually the original."""
        for group in self.repeated.groups():
            for place in range(group.childCount()):
                group.child(place).setCheckState(0, Qt.CheckState.Checked if place else Qt.CheckState.Unchecked)

    def _show_marked(self) -> None:
        marked = self._files().marked()
        size = total_text([line.data(0, VALUE).size for line in marked])
        self.bin_button.setText(f"Mandar para a Lixeira ({size})" if marked else "Mandar para a Lixeira")
        self.bin_button.setEnabled(bool(marked) and not self.work.running)

    def open_folder(self) -> None:
        line = self.stack.currentWidget().currentItem()
        value = line.data(0, VALUE) if line else None
        if value is None:
            toast(self, "Clique em uma linha primeiro.")
        else:
            show_folder(value.path if isinstance(value, BigFile) else value)

    def ask(self) -> None:
        tree = self._files()
        marked = tree.marked()
        if self.view == "repeated" and any(group.checkState(0) == Qt.CheckState.Checked for group in tree.groups()):
            toast(self, "Deixe pelo menos um arquivo de cada grupo sem marcar.")
            return
        items = [line.data(0, VALUE) for line in marked]
        names = "\n".join(str(item.path) for item in items[:6]) + (f"\ne mais {len(items) - 6}" if len(items) > 6 else "")
        text = f"{names}\n\nEles vão para a Lixeira do Windows, de onde podem voltar. O espaço só é liberado quando ela for esvaziada."
        confirm(self, f"Mandar {len(items)} arquivo(s) para a Lixeira?", text, "Mandar", lambda: self.remove(items))

    def remove(self, items: list[BigFile]) -> None:
        tree = self._files()

        def work(stop) -> tuple[set[Path], list[str]]:
            gone, problems = set(), []
            for item in items:
                if stop.is_set():
                    break
                self.work.say(f"Mandando {item.path.name}")
                try:
                    now = item.path.stat()
                    if (now.st_size, now.st_mtime) != (item.size, item.modified):
                        raise ValidationError(f"{item.path.name} mudou depois da análise.")
                    space.to_bin(item.path, self.service.places)
                    gone.add(item.path)
                except (ValidationError, OSError) as exc:
                    problems.append(str(exc))
            return gone, problems

        def done(result: tuple[set[Path], list[str]]) -> None:
            gone, problems = result
            for line in tree.lines():
                if line.data(0, VALUE).path in gone:
                    line.parent().removeChild(line)
            self._show_marked()
            toast(self, problems[0] if problems else f"{len(gone)} arquivo(s) na Lixeira.")

        self.work.start("Mandando para a Lixeira...", work, done, "Não terminou.")
