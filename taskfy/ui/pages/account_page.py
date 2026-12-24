from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.file_validation import MAX_PROFILE_NAME_LENGTH
from taskfy.ui.components.widgets import (
    button,
    card,
    label,
    page_layout,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.image_utils import circular_pixmap
from taskfy.ui.utils.file_picker import pick_profile_photo


class AccountPage(QWidget):
    data_changed = Signal()
    navigate_requested = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        root = page_layout(self, "Conta")
        scroll, content = scroll_column()
        content.setSpacing(12)
        root.addWidget(scroll, 1)

        self.photo = QLabel()
        self.photo.setObjectName("Avatar")
        self.photo.setFixedSize(84, 84)
        self.photo.setStyleSheet("border-radius: 42px; font-size: 32px;")
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Seu nome")
        self.name_input.setMaxLength(MAX_PROFILE_NAME_LENGTH)
        self.name_input.returnPressed.connect(self.save_profile)
        name = row(self.name_input, button("Salvar nome", self.save_profile, "check", primary=True))
        name.setStretch(0, 1)
        self.remove_photo_button = button("Remover foto", self.remove_photo, "delete", danger=True)
        profile, profile_layout = card()
        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self.photo)
        fields, fields_layout = card(
            "",
            label("O Taskfy não tem cadastro nem senha. Sua conta é o grupo de aparelhos da página Aparelhos."),
            name,
            row(button("Escolher foto", self.choose_photo, "image"), self.remove_photo_button, 1),
            name="Plain",
        )
        fields_layout.setContentsMargins(0, 0, 0, 0)
        body.addWidget(fields, 1)
        profile_layout.addLayout(body)
        content.addWidget(profile)

        self.google_status = label("", "")
        google, _layout = card(
            "Google (opcional)",
            self.google_status,
            row(button("Agenda e e-mails", lambda: self.navigate_requested.emit("google"), "google"), 1),
        )
        content.addWidget(google)
        content.addStretch(1)

    def refresh(self) -> None:
        profile = self.services.profile_service.get_profile()
        self.name_input.setText(profile.name)
        photo = circular_pixmap(profile.photo_path, 80)
        if photo.isNull():
            self.photo.setText(profile.name[:1].upper() or "T")
        else:
            self.photo.setPixmap(photo)
        self.remove_photo_button.setVisible(bool(profile.photo_path))
        auth = self.services.google_auth
        if auth.is_connected():
            email = "" if profile.privacy_mode else auth.connected_email() or ""
            self.google_status.setText(f"Conectado {email}".strip())
        else:
            self.google_status.setText("Desconectado. Conecte para ver a agenda e os e-mails importantes.")

    def _changed(self, message: str) -> None:
        toast(self, message)
        self.refresh()
        self.data_changed.emit()

    def save_profile(self) -> None:
        self._try(
            lambda: self.services.profile_service.update_profile(name=self.name_input.text()), "Nome salvo."
        )

    def choose_photo(self) -> None:
        if path := pick_profile_photo(self):
            self._try(lambda: self.services.profile_service.update_profile(photo_source=path), "Foto salva.")

    def remove_photo(self) -> None:
        self._try(self.services.profile_service.remove_profile_photo, "Foto removida.")

    def _try(self, action, message: str) -> None:
        try:
            action()
        except TaskfyError as exc:
            toast(self, str(exc))
        else:
            self._changed(message)
