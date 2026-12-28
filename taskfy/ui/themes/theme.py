from __future__ import annotations

import re
from pathlib import Path

from taskfy.ui.themes.palettes import palette_for

_current = palette_for("dark").tokens()
_style: dict[str, object] = {"hologram": False, "sheet": ""}


def color(name: str) -> str:
    return _current[name]


def colors() -> dict[str, str]:
    """Every colour of the theme in use, by role."""
    return dict(_current)


def is_light() -> bool:
    return _current["glyphs"] == "dark"


def is_hologram() -> bool:
    return bool(_style["hologram"])


def use(preference: str, *, system_is_light: bool = False, accent: str | None = None) -> str:
    """Select the theme that `color()` answers for and return its stylesheet."""
    palette = palette_for(preference, system_is_light=system_is_light)
    tokens = palette.tokens()
    if accent and re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
        tokens["primary"] = accent
        tokens["on_primary"] = _readable_on(accent)
        if palette.hologram:  # The lines are light of the same colour.
            tokens["border"] = _mix(tokens["bg"], accent, 0.40)
            tokens["input_border"] = _mix(tokens["bg"], accent, 0.50)
    _style["hologram"] = palette.hologram
    _current.clear()
    _current.update(tokens)
    _style["sheet"] = qss(tokens) + (hologram_qss(tokens) if palette.hologram else "")
    return sheet()


def sheet() -> str:
    """The stylesheet of the theme in use, for what appears outside the pages, such as menus."""
    return str(_style["sheet"])


def _mix(one: str, other: str, part: float) -> str:
    pairs = ((int(one[index : index + 2], 16), int(other[index : index + 2], 16)) for index in (1, 3, 5))
    return "#" + "".join(f"{round(a + (b - a) * part):02X}" for a, b in pairs)


def _readable_on(background: str) -> str:
    red, green, blue = (int(background.lstrip("#")[index : index + 2], 16) for index in (0, 2, 4))
    return "#181218" if red * 0.299 + green * 0.587 + blue * 0.114 > 120 else "#FFFFFF"


def qss(t: dict[str, str]) -> str:
    svg = (Path(__file__).resolve().parents[2] / "resources" / "svg").as_posix()
    down, up = (f'url("{svg}/qss_{name}_{t["glyphs"]}.svg")' for name in ("down", "up"))
    fields = "QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateTimeEdit, QDateEdit, QTimeEdit"
    focused = ", ".join(f"{name}:focus" for name in fields.split(", "))
    return f"""
    * {{
        outline: 0;
        selection-background-color: {t['primary']};
        selection-color: {t['on_primary']};
    }}
    QWidget {{
        color: {t['text']};
        font-family: "Segoe UI";
        font-size: 13px;
    }}
    QMainWindow, QWidget#Shell {{ background: {t['bg']}; }}
    QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget, QStackedWidget {{
        background: transparent;
        border: 0;
    }}

    /* Text */
    QLabel {{ background: transparent; }}
    QLabel#PageTitle {{ font-size: 25px; font-weight: 700; }}
    QLabel#SectionTitle, QLabel#DialogTitle {{ font-size: 16px; font-weight: 700; }}
    QLabel#StudyQuestion {{ font-size: 25px; font-weight: 700; }}
    QLabel#StudyAnswer {{ font-size: 18px; }}
    QLabel#GroupTitle {{ font-size: 13px; font-weight: 700; color: {t['muted']}; }}
    QLabel#GroupTitle[tone="danger"] {{ color: {t['danger']}; }}
    QLabel#Muted, QLabel#StatTitle, QLabel#StatSubtitle {{ color: {t['muted']}; }}
    QLabel#StatValue {{ font-size: 24px; font-weight: 700; }}
    QLabel#TaskTitle, QLabel#PlayerTitle {{ font-size: 14px; font-weight: 600; }}
    QLabel#TaskTitle[done="true"] {{ color: {t['muted']}; }}
    QLabel#InlineNotice {{
        background: {t['secondary']};
        color: #181218;
        border: 2px solid {t['border']};
        border-radius: 10px;
        padding: 8px 12px;
        font-weight: 600;
    }}
    QLabel#Badge, QLabel#Chip {{
        background: {t['surface_3']};
        border-radius: 9px;
        padding: 2px 9px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#Badge[state="bad"] {{ background: #B3261E; color: #FFFFFF; }}
    QLabel#Badge[state="warn"] {{ background: #F2B84B; color: #181218; }}
    QLabel#Badge[state="ok"] {{ background: #2E7D4F; color: #FFFFFF; }}
    QLabel#KeyCap {{ background: {t['surface_3']}; border: 2px solid {t['border']}; border-radius: 7px; }}
    QLabel#KeyCap[pressed="true"] {{ background: {t['primary']}; color: {t['on_primary']}; }}
    QLabel#Avatar {{
        background: {t['primary']};
        color: {t['on_primary']};
        border: 2px solid {t['border']};
        border-radius: 19px;
        font-size: 16px;
        font-weight: 700;
    }}

    /* Surfaces: dark outline with a thicker bottom edge */
    QFrame#Card, QFrame#SettingsSection, QFrame#KanbanColumn, QFrame#FocusPanel, QFrame#AmbientPlayer {{
        background: {t['surface']};
        border: 2px solid {t['border']};
        border-bottom-width: 5px;
        border-radius: 14px;
    }}
    QFrame#KanbanColumn[dropping="true"] {{ border-color: {t['primary']}; }}
    QFrame#TaskCard {{
        background: {t['surface']};
        border: 2px solid {t['border']};
        border-radius: 12px;
    }}
    QFrame#KanbanColumn QFrame#TaskCard {{ background: {t['surface_2']}; }}
    QFrame#TaskCard:hover, QFrame#TaskCard:focus {{ border-color: {t['primary']}; }}
    QFrame#DialogSection {{ background: {t['surface_2']}; border: 0; border-radius: 12px; }}
    QFrame#Sidebar {{
        background: {t['sidebar']};
        border: 0;
        border-right: 2px solid {t['border']};
    }}
    QFrame#SideBlock {{ background: {t['surface']}; border: 0; border-radius: 12px; }}
    QFrame#Divider {{ background: {t['line']}; border: 0; max-height: 1px; min-height: 1px; }}
    QFrame#ModalBackdrop {{ background: {t['backdrop']}; border: 0; }}
    QWidget#InlineModal, QFrame#LoadingPanel {{
        background: {t['surface']};
        border: 2px solid {t['border']};
        border-bottom-width: 6px;
        border-radius: 16px;
    }}
    QFrame#Toast {{
        background: {t['text']};
        border: 2px solid {t['border']};
        border-radius: 12px;
    }}
    QFrame#Toast QLabel {{ color: {t['bg']}; font-weight: 600; }}
    QFrame#Toast QPushButton {{
        background: transparent;
        color: {t['bg']};
        border: 0;
        padding: 4px 8px;
        text-decoration: underline;
    }}

    /* Buttons */
    QPushButton {{
        background: {t['surface_3']};
        border: 2px solid {t['border']};
        border-bottom-width: 4px;
        border-radius: 10px;
        padding: 6px 13px;
        min-height: 20px;
        font-weight: 600;
    }}
    QPushButton:hover, QPushButton:focus {{ border-color: {t['primary']}; }}
    QPushButton:pressed {{ border-bottom-width: 2px; margin-top: 2px; }}
    QPushButton:checked, QPushButton#PrimaryButton {{
        background: {t['primary']};
        color: {t['on_primary']};
    }}
    QPushButton#PrimaryButton:hover, QPushButton#PrimaryButton:focus {{ border-color: {t['text']}; }}
    QPushButton#DangerButton, QPushButton[buttonRole="danger"] {{ color: {t['danger']}; }}
    QPushButton#DangerButton:hover, QPushButton[buttonRole="danger"]:hover {{ border-color: {t['danger']}; }}
    QPushButton#PrimaryButton:disabled, QPushButton:disabled {{
        background: {t['surface_2']};
        color: {t['disabled']};
        border-color: {t['line']};
    }}
    QPushButton[buttonRole="nav"] {{
        background: transparent;
        border: 2px solid transparent;
        border-radius: 9px;
        padding: 4px 9px;
        min-height: 20px;
        text-align: left;
    }}
    QPushButton[buttonRole="nav"]:hover, QPushButton[buttonRole="nav"]:focus {{ background: {t['surface_3']}; }}
    QPushButton[buttonRole="nav"]:checked {{
        background: {t['primary']};
        color: {t['on_primary']};
        border-color: {t['border']};
    }}
    QPushButton[buttonRole="nav"]:pressed, QPushButton#IconButton:pressed {{ margin-top: 0; }}
    QPushButton#ProfileButton {{
        background: transparent;
        border: 0;
        border-radius: 12px;
        padding: 0;
        min-height: 58px;
        max-height: 58px;
        text-align: left;
    }}
    QPushButton#ProfileButton:hover, QPushButton#ProfileButton:focus {{ background: {t['surface_3']}; }}
    QPushButton#IconButton {{
        background: transparent;
        border: 2px solid transparent;
        border-radius: 9px;
        padding: 0;
        min-width: 28px;
        min-height: 28px;
        max-width: 28px;
        max-height: 28px;
    }}
    QPushButton#IconButton:hover, QPushButton#IconButton:focus {{ background: {t['surface_3']}; }}
    QPushButton#IconButton::menu-indicator {{ image: none; width: 0; }}
    QPushButton#PhotoButton, QPushButton#PhotoButton:pressed {{
        background: transparent; border: 2px solid transparent; border-radius: 11px; padding: 0; margin: 0; min-height: 0;
    }}
    QPushButton#PhotoButton:hover, QPushButton#PhotoButton:focus {{ border-color: {t['primary']}; }}
    QPushButton#CheckButton {{
        background: transparent;
        border: 2px solid {t['muted']};
        border-radius: 11px;
        padding: 0;
        margin: 0;
        min-width: 18px;
        min-height: 18px;
        max-width: 18px;
        max-height: 18px;
    }}
    QPushButton#CheckButton:hover, QPushButton#CheckButton:focus {{
        border-color: {t['accent']};
        background: {t['surface_3']};
    }}
    QPushButton#CheckButton:checked {{ background: {t['accent']}; border-color: {t['border']}; }}
    QPushButton#DayCell {{
        background: transparent;
        border: 2px solid transparent;
        border-radius: 9px;
        padding: 0;
    }}
    QPushButton#DayCell:hover, QPushButton#DayCell:focus {{ background: {t['surface_3']}; }}
    QPushButton#DayCell:checked {{ border-color: {t['primary']}; background: {t['surface_3']}; color: {t['text']}; }}

    QToolButton#EffectTile {{
        background: {t['surface']};
        border: 2px solid {t['line']};
        border-radius: 10px;
        padding: 2px;
        font-size: 12px;
    }}
    QToolButton#EffectTile:hover, QToolButton#EffectTile:focus {{ border-color: {t['primary']}; }}
    QToolButton#EffectTile:checked {{
        background: {t['primary']};
        color: {t['on_primary']};
        border-color: {t['primary']};
        font-weight: 700;
    }}
    QPushButton#ChoiceButton {{ padding: 0; min-height: 0; }}
    QPushButton#ChoiceButton:disabled {{ border-color: {t['line']}; }}
    QPushButton#ChoiceButton[result="right"] {{ border-color: {t['accent']}; }}
    QPushButton#ChoiceButton[result="wrong"] {{ border-color: {t['danger']}; }}

    /* Fields */
    {fields} {{
        background: {t['input']};
        border: 2px solid {t['input_border']};
        border-radius: 9px;
        padding: 5px 9px;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateTimeEdit {{ min-height: 22px; }}
    {focused} {{ border-color: {t['primary']}; }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateTimeEdit:disabled {{
        color: {t['disabled']};
        border-color: {t['line']};
    }}
    QComboBox::drop-down, QDateTimeEdit::drop-down {{
        border: 0;
        width: 26px;
        subcontrol-origin: padding;
        subcontrol-position: center right;
    }}
    QComboBox::down-arrow, QDateTimeEdit::down-arrow {{ image: {down}; width: 14px; height: 14px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ border: 0; width: 22px; background: transparent; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: {up}; width: 11px; height: 11px; }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: {down}; width: 11px; height: 11px; }}
    QComboBox QAbstractItemView, QMenu {{
        background: {t['surface_2']};
        border: 2px solid {t['border']};
        padding: 4px;
    }}
    QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 2px 6px; }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 7px; }}
    QMenu::item:selected {{ background: {t['primary']}; color: {t['on_primary']}; }}
    QMenu::item:disabled {{ color: {t['disabled']}; }}
    QMenu::separator {{ height: 1px; background: {t['line']}; margin: 4px 8px; }}
    QMenu::icon {{ padding-left: 8px; }}
    QCheckBox {{ spacing: 9px; background: transparent; }}
    QCheckBox::indicator, QListWidget::indicator, QTreeWidget::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 6px;
        border: 2px solid {t['input_border']};
        background: {t['input']};
    }}
    QCheckBox::indicator:hover, QListWidget::indicator:hover, QTreeWidget::indicator:hover {{ border-color: {t['primary']}; }}
    QCheckBox:focus {{ color: {t['primary']}; }}
    QCheckBox::indicator:checked, QListWidget::indicator:checked, QTreeWidget::indicator:checked {{
        background: {t['accent']};
        border-color: {t['border']};
        image: url("{svg}/qss_check.svg");
    }}

    /* Agent */
    QTextBrowser#MessageText {{ background: transparent; border: 0; padding: 0; font-size: 14px; }}
    QLabel#MessageText {{ font-size: 14px; }}
    QLabel#CodeText {{ font-family: "Consolas"; color: {t['muted']}; }}
    QPlainTextEdit#CodeText {{ font-family: "Consolas"; }}
    QFrame#UserMessage {{ background: {t['surface_3']}; border: 0; border-radius: 12px; }}
    QFrame#PermissionCard {{
        background: {t['surface']};
        border: 2px solid {t['primary']};
        border-bottom-width: 5px;
        border-radius: 14px;
    }}

    QFrame#Companion {{ background: transparent; border: 2px solid transparent; border-radius: 14px; }}
    QFrame#Companion[talking="true"] {{ background: {t['surface']}; border-color: {t['border']}; }}
    QFrame#Companion:hover {{ background: {t['surface']}; border-color: {t['primary']}; }}

    QFrame#ThreatPaused {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; }}
    QFrame#ThreatPaused QLabel {{ color: {t['muted']}; font-size: 12px; }}

    /* Lists and tables */
    QTableWidget, QListWidget, QTreeWidget, QCalendarWidget QAbstractItemView {{
        background: {t['surface']};
        border: 2px solid {t['border']};
        border-radius: 12px;
        gridline-color: {t['line']};
        alternate-background-color: {t['surface_2']};
    }}
    QTableWidget::item, QListWidget::item {{ padding: 6px 8px; }}
    QListWidget::item {{ border-radius: 7px; }}
    QTreeWidget::item {{ padding: 5px 6px; }}
    QListWidget#BaseCards[cards="true"]::item:!hover:!selected:enabled {{ background: {t['surface_2']}; }}
    QListWidget::item:hover, QTableWidget::item:hover {{ background: {t['surface_3']}; }}
    QTableWidget::item:selected, QListWidget::item:selected {{
        background: {t['primary']};
        color: {t['on_primary']};
    }}
    QTableCornerButton::section, QHeaderView {{ background: {t['surface_2']}; border: 0; }}
    QHeaderView::section {{
        background: {t['surface_2']};
        color: {t['muted']};
        border: 0;
        border-bottom: 2px solid {t['border']};
        padding: 8px;
        font-weight: 700;
    }}
    QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {t['surface_2']}; }}
    QCalendarWidget QToolButton {{ background: transparent; padding: 5px; }}

    /* Bars */
    QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0; }}
    QScrollBar::handle {{ background: {t['surface_3']}; border-radius: 4px; margin: 1px; }}
    QScrollBar::handle:vertical {{ min-height: 34px; }}
    QScrollBar::handle:horizontal {{ min-width: 34px; }}
    QScrollBar::handle:hover {{ background: {t['primary']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QProgressBar {{
        background: {t['surface_3']};
        border: 0;
        border-radius: 4px;
        min-height: 8px;
        max-height: 8px;
    }}
    QProgressBar::chunk {{ background: {t['primary']}; border-radius: 4px; }}
    QSlider::groove:horizontal {{ background: {t['surface_3']}; border-radius: 3px; height: 6px; }}
    QSlider::sub-page:horizontal {{ background: {t['primary']}; border-radius: 3px; height: 6px; }}
    QSlider::handle:horizontal {{
        background: {t['primary']};
        border: 2px solid {t['border']};
        border-radius: 8px;
        width: 12px;
        margin: -5px 0;
    }}
    QToolTip {{
        background: {t['surface_2']};
        color: {t['text']};
        border: 2px solid {t['border']};
        padding: 5px;
    }}
    """


def hologram_qss(t: dict[str, str]) -> str:
    """What changes in the hologram theme. The text people read and write keeps the common font."""
    return f"""
    QLabel#PageTitle, QLabel#GroupTitle, QLabel#StatValue, QLabel#StatTitle, QLabel#KeyCap, QLabel#StudyQuestion,
    QHeaderView::section, QProgressBar {{ font-family: "Consolas"; }}
    QLabel#PageTitle, QLabel#StatValue {{ color: {t['primary']}; }}
    QLabel#Badge, QLabel#Chip, QLabel#InlineNotice, QLabel#KeyCap {{ border-radius: 2px; }}
    QLabel#InlineNotice, QLabel#KeyCap {{ border-width: 1px; }}
    QLabel#Avatar {{ border: 1px solid {t['text']}; }}

    QFrame#Card, QFrame#SettingsSection, QFrame#KanbanColumn, QFrame#FocusPanel, QFrame#AmbientPlayer,
    QFrame#TaskCard, QWidget#InlineModal, QFrame#LoadingPanel, QFrame#Toast, QFrame#PermissionCard,
    QTableWidget, QListWidget, QTreeWidget, QCalendarWidget QAbstractItemView {{
        border: 1px solid {t['border']};
        border-radius: 3px;
    }}
    QFrame#KanbanColumn[dropping="true"], QFrame#TaskCard:hover, QFrame#TaskCard:focus,
    QWidget#InlineModal, QFrame#LoadingPanel, QFrame#PermissionCard {{ border-color: {t['primary']}; }}
    QFrame#DialogSection, QFrame#UserMessage, QListWidget::item, QMenu::item {{ border-radius: 2px; }}
    QFrame#Sidebar {{ border-right: 1px solid {t['border']}; }}
    QComboBox QAbstractItemView, QMenu, QToolTip {{ border: 1px solid {t['primary']}; }}

    QPushButton {{
        background: {t['surface_2']};
        border: 1px solid {t['border']};
        border-radius: 3px;
        padding: 8px 14px;
    }}
    QPushButton:hover {{ background: {t['surface_3']}; }}
    QPushButton:focus {{ border: 1px solid {t['text']}; }}
    QPushButton:pressed {{ border-bottom-width: 1px; margin-top: 0; }}
    QPushButton:checked, QPushButton#PrimaryButton {{ background: {t['primary']}; border-color: {t['primary']}; }}
    QPushButton[buttonRole="nav"], QPushButton#IconButton, QPushButton#DayCell, QPushButton#ProfileButton,
    QToolButton#EffectTile {{ border-radius: 3px; }}
    QPushButton#ProfileButton {{ border: 0; padding: 0; }}
    QPushButton[buttonRole="nav"] {{ border: 1px solid transparent; padding: 5px 10px; background: transparent; }}
    QPushButton[buttonRole="nav"]:hover, QPushButton[buttonRole="nav"]:focus {{ background: {t['surface_3']}; }}
    QPushButton[buttonRole="nav"]:focus, QPushButton#IconButton:focus {{ border-color: {t['primary']}; }}
    QPushButton[buttonRole="nav"]:checked {{ background: {t['primary']}; border-color: {t['primary']}; }}
    QPushButton#IconButton, QPushButton#DayCell, QPushButton#ProfileButton {{ background: transparent; }}
    QPushButton#IconButton {{ border: 2px solid transparent; padding: 0; }}
    QPushButton#DayCell {{ border: 2px solid transparent; padding: 0; }}
    QPushButton#DayCell:checked {{ border-color: {t['primary']}; background: {t['surface_3']}; }}
    QPushButton#ChoiceButton {{ padding: 0; }}
    QPushButton#CheckButton {{ border: 2px solid {t['muted']}; border-radius: 3px; padding: 0; background: transparent; }}
    QPushButton#CheckButton:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
    QPushButton#PrimaryButton:disabled, QPushButton:disabled {{ background: {t['surface']}; border-color: {t['line']}; }}

    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDateTimeEdit, QDateEdit, QTimeEdit {{
        border: 1px solid {t['input_border']};
        border-radius: 3px;
        padding: 6px 10px;
    }}
    QTextBrowser#MessageText {{ border: 0; padding: 0; }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus,
    QDateEdit:focus, QTimeEdit:focus {{ border-color: {t['primary']}; }}
    QCheckBox::indicator, QListWidget::indicator {{ border-radius: 2px; }}
    QScrollBar::handle, QProgressBar, QProgressBar::chunk, QSlider::groove:horizontal, QSlider::sub-page:horizontal {{
        border-radius: 0;
    }}
    QSlider::handle:horizontal {{ border-radius: 2px; border: 1px solid {t['text']}; }}
    QFrame#Companion {{ border-width: 1px; border-radius: 3px; }}
    QFrame#Companion[talking="true"] {{ border-color: {t['primary']}; }}
    """
