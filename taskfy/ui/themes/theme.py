from __future__ import annotations

DARK_TOKENS = {
    "bg": "#19151F",
    "surface": "#2A2233",
    "surface_2": "#352A40",
    "surface_3": "#46354D",
    "text": "#FFF7EC",
    "muted": "#D6C4D4",
    "border": "#050407",
    "primary": "#FF79A8",
    "primary_dark": "#D94E82",
    "secondary": "#FFC170",
    "accent": "#55D48B",
    "cyan": "#7FD7FF",
    "danger": "#FF5C7A",
    "shadow": "#050407",
    "input": "#FFF2D8",
    "input_text": "#19151F",
}

LIGHT_TOKENS = {
    "bg": "#FFF8E7",
    "surface": "#FFD5C8",
    "surface_2": "#FFB2C9",
    "surface_3": "#FFE6A7",
    "text": "#181218",
    "muted": "#4E3F4B",
    "border": "#050407",
    "primary": "#FF78A6",
    "primary_dark": "#D94E82",
    "secondary": "#FFC66E",
    "accent": "#4BCB80",
    "cyan": "#72C8FF",
    "danger": "#D83E5D",
    "shadow": "#050407",
    "input": "#FFFDF2",
    "input_text": "#181218",
}


def qss(tokens: dict[str, str]) -> str:
    return f"""
    * {{
        outline: 0;
        selection-background-color: {tokens['primary']};
        selection-color: #050407;
    }}
    QWidget {{
        background: {tokens['bg']};
        color: {tokens['text']};
        font-family: "Segoe UI";
        font-size: 13px;
    }}
    QMainWindow {{
        background: {tokens['bg']};
    }}
    QLabel {{
        background: transparent;
    }}
    QLabel#PageTitle {{
        font-size: 26px;
        font-weight: 700;
        color: {tokens['text']};
        padding: 6px 2px 10px 2px;
    }}
    QLabel#SectionTitle, QLabel#DialogTitle {{
        font-size: 17px;
        font-weight: 800;
        color: {tokens['text']};
    }}
    QLabel#Muted {{
        color: {tokens['muted']};
        font-weight: 600;
    }}
    QLabel#StatTitle {{
        color: {tokens['muted']};
        font-size: 12px;
        font-weight: 800;
    }}
    QLabel#StatValue {{
        color: {tokens['text']};
        font-size: 28px;
        font-weight: 900;
        background: transparent;
    }}
    QLabel#StatSubtitle {{
        color: {tokens['muted']};
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#InlineNotice {{
        background: {tokens['secondary']};
        color: #050407;
        border: 3px solid {tokens['border']};
        border-radius: 12px;
        padding: 8px 10px;
        font-weight: 700;
    }}
    QLabel#TaskTitle {{
        color: {tokens['text']};
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel#Badge {{
        background: {tokens['secondary']};
        color: #050407;
        border: 2px solid {tokens['border']};
        border-radius: 10px;
        padding: 4px 8px;
        font-weight: 700;
    }}
    QFrame#Card, QFrame#TaskCard, QFrame#KanbanColumn, QFrame#Sidebar, QFrame#SettingsSection, QFrame#DialogSection {{
        background: {tokens['surface']};
        border: 3px solid {tokens['border']};
        border-radius: 16px;
    }}
    QFrame#AmbientPlayer {{
        background: {tokens['surface_3']};
        border: 3px solid {tokens['border']};
        border-radius: 16px;
    }}
    QLabel#PlayerTitle {{
        color: {tokens['text']};
        font-size: 13px;
        font-weight: 900;
    }}
    QFrame#TaskCard {{
        background: {tokens['surface_2']};
    }}
    QFrame#KanbanColumn {{
        background: {tokens['surface']};
    }}
    QFrame#Sidebar {{
        background: {tokens['surface']};
        border-left: 0;
        border-top: 0;
        border-bottom: 0;
        border-radius: 0;
    }}
    QFrame#LogoBox {{
        background: {tokens['input']};
        border: 3px solid {tokens['border']};
        border-radius: 14px;
    }}
    QFrame#Pill {{
        background: {tokens['surface_3']};
        border: 3px solid {tokens['border']};
        border-radius: 14px;
    }}
    QFrame#SubNav {{
        background: transparent;
        border: 0;
    }}
    QPushButton {{
        background: {tokens['input']};
        color: {tokens['input_text']};
        border: 3px solid {tokens['border']};
        border-radius: 12px;
        padding: 9px 13px;
        min-height: 22px;
        font-weight: 700;
    }}
    QPushButton:hover {{
        background: {tokens['secondary']};
    }}
    QPushButton[buttonRole="nav"] {{
        background: {tokens['input']};
        color: #050407;
        border-radius: 13px;
        text-align: center;
    }}
    QPushButton[buttonRole="group"] {{
        background: {tokens['surface_3']};
        color: {tokens['text']};
        text-align: left;
    }}
    QPushButton[buttonRole="mode"] {{
        background: {tokens['surface_3']};
        color: {tokens['text']};
    }}
    QPushButton[buttonRole="toolbar"] {{
        background: {tokens['cyan']};
        color: #050407;
    }}
    QPushButton[buttonRole="create"] {{
        background: {tokens['accent']};
        color: #050407;
    }}
    QPushButton[buttonRole="edit"] {{
        background: {tokens['secondary']};
        color: #050407;
    }}
    QPushButton[buttonRole="danger"] {{
        background: {tokens['danger']};
        color: #050407;
    }}
    QPushButton:pressed {{
        background: {tokens['primary_dark']};
        padding-top: 11px;
        padding-left: 15px;
    }}
    QPushButton:checked, QPushButton#PrimaryButton {{
        background: {tokens['primary']};
        color: #050407;
    }}
    QPushButton:checked:hover, QPushButton#PrimaryButton:hover {{
        background: {tokens['secondary']};
    }}
    QPushButton#DangerButton {{
        background: {tokens['danger']};
        color: #050407;
    }}
    QPushButton#MiniButton {{
        border-radius: 10px;
        min-height: 16px;
        padding: 5px 8px;
        font-size: 11px;
    }}
    QPushButton#IconButton {{
        min-width: 34px;
        min-height: 34px;
        padding: 5px;
        border-radius: 12px;
    }}
    QPushButton#IconButton[buttonRole="danger"] {{
        background: {tokens['danger']};
        color: #050407;
    }}
    QPushButton:disabled {{
        background: {tokens['surface_3']};
        color: {tokens['muted']};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDateTimeEdit {{
        background: {tokens['input']};
        color: {tokens['input_text']};
        border: 3px solid {tokens['border']};
        border-radius: 12px;
        padding: 8px 10px;
        font-weight: 700;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus {{
        background: #FFFFFF;
        border-color: {tokens['primary']};
    }}
    QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button, QDateTimeEdit::drop-down {{
        background: {tokens['secondary']};
        border-left: 3px solid {tokens['border']};
        width: 28px;
        border-top-right-radius: 9px;
        border-bottom-right-radius: 9px;
    }}
    QComboBox QAbstractItemView {{
        background: {tokens['input']};
        color: {tokens['input_text']};
        border: 3px solid {tokens['border']};
        selection-background-color: {tokens['primary']};
        selection-color: #050407;
    }}
    QCheckBox {{
        spacing: 9px;
        font-weight: 700;
        background: transparent;
    }}
    QCheckBox::indicator {{
        width: 19px;
        height: 19px;
        border-radius: 9px;
        border: 3px solid {tokens['border']};
        background: {tokens['input']};
    }}
    QCheckBox::indicator:checked {{
        background: {tokens['accent']};
    }}
    QTableWidget, QListWidget, QTreeWidget {{
        background: {tokens['surface']};
        color: {tokens['text']};
        border: 3px solid {tokens['border']};
        border-radius: 14px;
        gridline-color: {tokens['border']};
        alternate-background-color: {tokens['surface_2']};
    }}
    QTableWidget::item, QListWidget::item {{
        padding: 8px;
        border-bottom: 2px solid {tokens['border']};
    }}
    QTableWidget::item:selected, QListWidget::item:selected {{
        background: {tokens['primary']};
        color: #050407;
    }}
    QHeaderView::section {{
        background: {tokens['secondary']};
        color: #050407;
        border: 0;
        border-right: 3px solid {tokens['border']};
        border-bottom: 3px solid {tokens['border']};
        padding: 9px;
        font-weight: 700;
    }}
    QScrollArea {{
        border: 0;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: {tokens['surface']};
        border: 3px solid {tokens['border']};
        border-radius: 9px;
        width: 18px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {tokens['primary']};
        border: 2px solid {tokens['border']};
        border-radius: 7px;
        min-height: 34px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
        border: 0;
    }}
    QScrollBar:horizontal {{
        background: {tokens['surface']};
        border: 3px solid {tokens['border']};
        border-radius: 9px;
        height: 18px;
        margin: 0;
    }}
    QScrollBar::handle:horizontal {{
        background: {tokens['primary']};
        border: 2px solid {tokens['border']};
        border-radius: 7px;
        min-width: 34px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
        border: 0;
    }}
    QProgressBar {{
        background: {tokens['input']};
        color: #050407;
        border: 3px solid {tokens['border']};
        border-radius: 12px;
        text-align: center;
        font-weight: 700;
        min-height: 18px;
    }}
    QProgressBar::chunk {{
        background: {tokens['primary']};
        border-radius: 8px;
    }}
    QSlider::groove:horizontal {{
        background: {tokens['input']};
        border: 2px solid {tokens['border']};
        border-radius: 6px;
        height: 10px;
    }}
    QSlider::handle:horizontal {{
        background: {tokens['primary']};
        border: 3px solid {tokens['border']};
        border-radius: 9px;
        width: 18px;
        margin: -6px 0;
    }}
    QToolTip {{
        background: {tokens['input']};
        color: {tokens['input_text']};
        border: 3px solid {tokens['border']};
        border-radius: 10px;
        padding: 7px;
        font-weight: 700;
    }}
    QFrame#ModalBackdrop {{
        background: rgba(5, 4, 7, 150);
        border: 0;
    }}
    QFrame#LoadingPanel {{
        background: {tokens['surface']};
        border: 4px solid {tokens['border']};
        border-radius: 18px;
    }}
    QWidget#InlineModal {{
        background: {tokens['surface']};
        border: 4px solid {tokens['border']};
        border-radius: 18px;
    }}
    QFrame#FocusPanel {{
        background: {tokens['surface']};
        border: 4px solid {tokens['border']};
        border-radius: 22px;
    }}
    """


