from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QVBoxLayout, QWidget

from taskfy.ui.components.side_blocks import BLOCKS
from taskfy.ui.components.widgets import button, label, row


class SidebarDialog(QWidget):
    """Which pages stay in sight and which blocks the sidebar shows."""

    cancelled = Signal()
    submitted = Signal(dict)

    def __init__(self, navigation: list, choice: dict, usual: dict):
        super().__init__()
        self.setObjectName("InlineModal")
        self.setFixedWidth(640)
        self.usual = usual
        self.pages = {key: QCheckBox(text) for _title, entries in navigation for key, text, _icon in entries}
        self.blocks = {key: QCheckBox(title) for key, (title, _about) in BLOCKS.items()}
        for key, (_title, about) in BLOCKS.items():
            self.blocks[key].setToolTip(about)
        self.follow = QCheckBox("Mostrar também um bloco útil para a página aberta")
        self.compact = QCheckBox("Barra estreita, só com ícones e sem blocos")

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(9)
        root.addWidget(label("Personalizar a barra lateral", "DialogTitle"))
        root.addWidget(label("Páginas sempre à vista", "SectionTitle"))
        root.addWidget(label("As outras ficam dentro dos grupos, que abrem com um clique."))
        root.addLayout(_grid(list(self.pages.values()), 4))
        root.addWidget(label("Blocos sempre à vista", "SectionTitle"))
        root.addLayout(_grid(list(self.blocks.values()), 4))
        root.addWidget(self.follow)
        root.addWidget(self.compact)
        self.save_button = button("Salvar", lambda: self.submitted.emit(self.choice()), primary=True)
        root.addLayout(
            row(
                button("Voltar ao padrão", lambda: self.show_choice(self.usual)),
                1,
                button("Cancelar", self.cancelled.emit),
                self.save_button,
            )
        )
        self.show_choice(choice)

    def show_choice(self, choice: dict) -> None:
        for key, box in self.pages.items():
            box.setChecked(key in choice["pinned"])
        for key, box in self.blocks.items():
            box.setChecked(key in choice["blocks"])
        self.follow.setChecked(choice["follow"])
        self.compact.setChecked(choice["compact"])

    def choice(self) -> dict:
        return {
            "pinned": [key for key, box in self.pages.items() if box.isChecked()],
            "blocks": [key for key, box in self.blocks.items() if box.isChecked()],
            "follow": self.follow.isChecked(),
            "compact": self.compact.isChecked(),
        }


def _grid(boxes: list[QCheckBox], columns: int) -> QGridLayout:
    grid = QGridLayout()
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(6)
    for index, box in enumerate(boxes):
        grid.addWidget(box, index // columns, index % columns)
    return grid
