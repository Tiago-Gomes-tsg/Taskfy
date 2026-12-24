"""Create or edit a routine: name, drawing, programs, volume and wallpaper."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.services.routine_service import ICONS, Routine
from taskfy.core.text import fold
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.widgets import button, label, row

KEY = Qt.ItemDataRole.UserRole


class RoutineDialog(QWidget):
    cancelled = Signal()
    submitted = Signal()

    def __init__(self, heading: str, routine: Routine, programs: list[dict], wallpapers: list[dict], parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedWidth(560)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(10)
        root.addWidget(label(heading, "DialogTitle"))
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        form = QGridLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        form.setColumnStretch(1, 1)
        self.name = QLineEdit(routine.name)
        self.name.setMaxLength(40)
        self.name.setPlaceholderText("Como Modo jogo")
        self.name.returnPressed.connect(self.submitted.emit)
        self.icons = {}
        for key, text in ICONS.items():
            self.icons[key] = choice = button("", lambda k=key: self._pick_icon(k), key, tooltip=text)
            choice.setObjectName("")  # As the tabs, whose choice is easier to see than in an icon button.
            choice.setCheckable(True)
        self._pick_icon(routine.icon)
        drawings = row(*self.icons.values(), 1, spacing=4)
        self.change_volume = QCheckBox("Mudar para")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setAccessibleName("Volume do computador")
        self.volume.setValue(50 if routine.volume is None else routine.volume)
        self.level = label("", "", wrap=False)
        self.level.setMinimumWidth(40)
        self.volume.valueChanged.connect(self._show_level)
        self.change_volume.setChecked(routine.volume is not None)
        self.change_volume.toggled.connect(self._show_level)
        self._show_level()
        line = row(self.change_volume, self.volume, self.level)
        line.setStretch(1, 1)
        self.wallpaper = QComboBox()
        self.wallpaper.addItem("Não mudar", "")
        self.wallpaper.setAccessibleName("Papel de parede")
        kept = [routine.wallpaper] if routine.wallpaper else []
        for item in {paper["id"]: paper for paper in [*wallpapers, *kept]}.values():
            self.wallpaper.addItem(item["title"], item["id"])
        # The person may have hundreds, so typing finds one.
        self.wallpaper.setEditable(True)
        self.wallpaper.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.wallpaper.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.wallpaper.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.wallpaper.setCurrentIndex(max(0, self.wallpaper.findData(routine.wallpaper["id"] if routine.wallpaper else "")))
        self.wallpaper.setEnabled(self.wallpaper.count() > 1)
        if self.wallpaper.count() == 1:
            self.wallpaper.setItemText(0, "Precisa do Wallpaper Engine")
        for index, (text, field) in enumerate(
            (("Nome", self.name), ("Desenho", drawings), ("Volume", line), ("Papel de parede", self.wallpaper))
        ):
            form.addWidget(label(text, "", wrap=False), index, 0)
            if isinstance(field, QWidget):
                form.addWidget(field, index, 1)
            else:
                form.addLayout(field, index, 1)
        root.addLayout(form)
        self.count = label("", "SectionTitle", wrap=False)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar programa")
        self.search.setAccessibleName("Procurar programa")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(230)
        self.search.textChanged.connect(self._filter)
        root.addLayout(row(self.count, 1, self.search))
        self.programs = QListWidget()
        self.programs.setAccessibleName("Programas que a rotina abre")
        self.programs.setFixedHeight(210)
        chosen = {item["id"]: item for item in routine.programs}
        # The chosen ones come first, also when Windows does not list them now.
        for item in [*chosen.values(), *(item for item in programs if item["id"] not in chosen)]:
            entry = QListWidgetItem(item["name"])
            entry.setData(KEY, item["id"])
            entry.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(Qt.CheckState.Checked if item["id"] in chosen else Qt.CheckState.Unchecked)
            self.programs.addItem(entry)
        self.programs.itemChanged.connect(lambda _item: self._tell_count())
        self._tell_count()
        root.addWidget(self.programs)
        if not programs:
            root.addWidget(label("O Windows não respondeu com a lista de programas. Feche e abra de novo para tentar."))
        root.addLayout(
            row(1, button("Cancelar", self.cancelled.emit), button("Salvar", self.submitted.emit, "check", primary=True))
        )
        self.initial_focus = self.name

    def _pick_icon(self, key: str) -> None:
        for name, choice in self.icons.items():
            choice.setChecked(name == key)

    def _show_level(self, *_args) -> None:
        on = self.change_volume.isChecked()
        self.volume.setEnabled(on)
        self.level.setText(f"{self.volume.value()}%" if on else "")

    def _filter(self, text: str) -> None:
        wanted = fold(text.strip())
        for index in range(self.programs.count()):
            entry = self.programs.item(index)
            entry.setHidden(wanted not in fold(entry.text()))

    def _chosen(self) -> list[str]:
        entries = (self.programs.item(index) for index in range(self.programs.count()))
        return [entry.data(KEY) for entry in entries if entry.checkState() == Qt.CheckState.Checked]

    def _tell_count(self) -> None:
        total = len(self._chosen())
        self.count.setText(f"Programas que abrem ({total})" if total else "Programas que abrem")

    def values(self) -> dict:
        # What was typed only counts when it is the name of a wallpaper.
        index = self.wallpaper.findText(self.wallpaper.currentText(), Qt.MatchFlag.MatchFixedString)
        return {
            "name": self.name.text(),
            "icon": next((key for key, choice in self.icons.items() if choice.isChecked()), "routine"),
            "programs": self._chosen(),
            "volume": self.volume.value() if self.change_volume.isChecked() else None,
            "wallpaper": self.wallpaper.itemData(index) if index >= 0 else None,
        }
