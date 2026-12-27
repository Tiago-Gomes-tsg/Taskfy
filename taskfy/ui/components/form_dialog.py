from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QDate, QTime, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFormLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services.money_service import money_text
from taskfy.core.statement import parse_cents, typed_amount
from taskfy.ui.components.color_palette import ColorPalette
from taskfy.ui.components.decimal_input import DecimalInput
from taskfy.ui.components.exercise_drawing import DrawingPicker
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.photo_picker import PhotoPicker
from taskfy.ui.components.widgets import button, label, open_modal, row
from taskfy.ui.utils.outside import plain_tip

WEEKDAYS = (
    ("Seg", "Segunda"),
    ("Ter", "Terça"),
    ("Qua", "Quarta"),
    ("Qui", "Quinta"),
    ("Sex", "Sexta"),
    ("Sáb", "Sábado"),
    ("Dom", "Domingo"),
)


@dataclass
class Field:
    key: str
    title: str
    value: object = ""
    kind: str = "line"  # line, secret, text, color, number, decimal, photo, drawing, money, choice, days, range, date, time or note
    limit: int = 200
    hint: str = ""
    options: tuple[tuple[str, object], ...] = ()


class DayPicker(QWidget):
    """The days of the week as buttons. 0 is Monday."""

    def __init__(self, chosen: list[int]):
        super().__init__()
        self.buttons = []
        for day, (short, name) in enumerate(WEEKDAYS):
            widget = QPushButton(short)
            widget.setCheckable(True)
            widget.setChecked(day in chosen)
            widget.setToolTip(plain_tip(name))
            widget.setAccessibleName(name)
            self.buttons.append(widget)
        layout = row(*self.buttons, spacing=4)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)

    def days(self) -> list[int]:
        return [day for day, widget in enumerate(self.buttons) if widget.isChecked()]


class RangeInput(QWidget):
    """A number, or a range when the second one is also filled. An empty side is 0."""

    def __init__(self, title: str, ends: tuple[int, int], most: int, unit: str = ""):
        super().__init__()
        self.low, self.high = QSpinBox(), QSpinBox()
        for widget, name, value in ((self.low, "de", ends[0]), (self.high, "até", ends[1])):
            widget.setRange(0, most)
            widget.setSpecialValueText(" ")
            widget.setSuffix(f" {unit}" if unit else "")
            widget.setValue(int(value))
            widget.setAccessibleName(f"{title}, {name}")
        self.high.setToolTip("Preencha só se for uma faixa")
        layout = row(self.low, label("até", wrap=False), self.high)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setStretch(0, 1)
        layout.setStretch(2, 1)
        self.setLayout(layout)
        self.setFocusProxy(self.low)

    def ends(self) -> tuple[int, int]:
        return self.low.value(), self.high.value()


class MoneyEdit(QLineEdit):
    """An amount in reais, that is written as money while the person types it."""

    def __init__(self, cents: int):
        super().__init__(money_text(abs(cents)) if cents else "")
        self._before = self.text()
        self.textEdited.connect(self._typed)
        self.editingFinished.connect(self._complete)

    def _typed(self, text: str) -> None:
        shown, place = typed_amount(text, self.cursorPosition(), self._before)
        self.setText(shown)
        self.setCursorPosition(place)
        self._before = shown

    def _complete(self) -> None:
        try:
            self._before = money_text(abs(parse_cents(self.text())))
        except ValidationError:
            return  # The reason appears when the form is sent.
        self.setText(self._before)


class FormDialog(QWidget):
    cancelled = Signal()
    submitted = Signal()

    def __init__(self, title: str, fields: list[Field], confirm_text: str = "Salvar", cancel_text: str = "Cancelar"):
        super().__init__()
        self.setObjectName("InlineModal")
        self.setFixedWidth(500)
        self.inputs: dict[str, QWidget] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(12)
        root.addWidget(label(title, "DialogTitle"))
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        for field in fields:
            if field.kind == "note":
                form.addRow(label(str(field.value)))
                continue
            self.inputs[field.key] = widget = self._input(field)
            if field.kind == "days":  # Seven buttons do not fit beside the longest title.
                form.addRow(row(label(field.title, "", wrap=False), 1, widget))
            else:
                form.addRow(field.title, widget)
        root.addLayout(form)
        root.addLayout(
            row(
                1,
                button(cancel_text, self.cancelled.emit),
                button(confirm_text, self.submitted.emit, "check", primary=True),
            )
        )
        self.initial_focus = next(iter(self.inputs.values()))

    def _input(self, field: Field) -> QWidget:
        if field.kind == "text":
            widget = QTextEdit()
            widget.setAcceptRichText(False)
            widget.setTabChangesFocus(True)
            widget.setFixedHeight(92)
            widget.setPlaceholderText(field.hint)
            widget.setPlainText(str(field.value))
        elif field.kind == "color":
            widget = ColorPalette(str(field.value))
        elif field.kind == "days":
            widget = DayPicker(field.value)
        elif field.kind == "number":
            widget = QSpinBox()
            widget.setRange(0, field.limit)
            widget.setValue(int(field.value or 0))
            widget.setToolTip(field.hint)
        elif field.kind == "range":
            widget = RangeInput(field.title, field.value, field.limit, field.hint)
        elif field.kind == "decimal":
            widget = DecimalInput(field.limit, float(field.value or 0), unit=field.hint)
        elif field.kind == "photo":
            widget = PhotoPicker(field.value or None)
        elif field.kind == "drawing":
            widget = DrawingPicker(str(field.value), field.hint)
            if (name := self.inputs.get("name")) is not None:
                name.textChanged.connect(widget.follow)
        elif field.kind == "date":
            widget = QDateEdit(QDate.fromString(str(field.value), "yyyy-MM-dd"))
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("dd/MM/yyyy")
        elif field.kind == "time":
            widget = QTimeEdit(QTime(field.value.hour, field.value.minute))
            widget.setDisplayFormat("HH:mm")
            widget.setButtonSymbols(QTimeEdit.ButtonSymbols.NoButtons)
        elif field.kind == "choice":
            widget = QComboBox()
            for text, value in field.options:
                widget.addItem(text, value)
            widget.setCurrentIndex(max(0, widget.findData(field.value)))
        else:
            widget = MoneyEdit(int(field.value or 0)) if field.kind == "money" else QLineEdit(str(field.value))
            widget.setMaxLength(24 if field.kind == "money" else field.limit)
            widget.setPlaceholderText(field.hint)
            if field.kind == "secret":
                widget.setEchoMode(QLineEdit.EchoMode.Password)
            widget.returnPressed.connect(self.submitted.emit)
        return widget

    def values(self) -> dict:
        found = {}
        for key, widget in self.inputs.items():
            if isinstance(widget, QTextEdit):
                found[key] = widget.toPlainText()
            elif isinstance(widget, ColorPalette):
                found[key] = widget.current_color
            elif isinstance(widget, DayPicker):
                found[key] = widget.days()
            elif isinstance(widget, RangeInput):
                found[key] = widget.ends()
            elif isinstance(widget, QDateEdit):
                found[key] = widget.date().toString("yyyy-MM-dd")
            elif isinstance(widget, PhotoPicker):
                found[key] = widget.jpeg
            elif isinstance(widget, DrawingPicker):
                found[key] = widget.key()
            elif isinstance(widget, QSpinBox | DecimalInput):
                found[key] = widget.value()
            elif isinstance(widget, QTimeEdit):
                found[key] = widget.time().toPython()
            elif isinstance(widget, QComboBox):
                found[key] = widget.currentData()
            else:
                found[key] = widget.text()
        return found


def open_form(
    source: QWidget,
    title: str,
    fields: list[Field],
    callback: Callable[[dict], object],
    confirm_text: str = "Salvar",
) -> FormDialog:
    """Show a form. It closes when `callback` accepts the values, and shows the reason when it does not."""
    dialog = FormDialog(title, fields, confirm_text)
    overlay = open_modal(source, dialog)
    dialog.cancelled.connect(overlay.close)

    def submit() -> None:
        try:
            callback(dialog.values())
        except TaskfyError as exc:
            dialog.notice.show_message(str(exc), timeout_ms=0)
            return
        overlay.close()

    dialog.submitted.connect(submit)
    return dialog
