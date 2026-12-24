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
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.image_utils import circular_pixmap
from taskfy.ui.utils.file_picker import pick_google_oauth_client, pick_profile_photo

GOOGLE_STEPS = (
    "1. Abra o Google Cloud Console, em APIs e serviços, e crie ou escolha um projeto.\n"
    "2. Ative a Google Calendar API. Ative também a Drive API e a Gmail API se for usá-las.\n"
    "3. Em Credenciais, crie um ID do cliente OAuth do tipo Aplicativo para computador e baixe o JSON.\n"
    "4. Clique em Importar credencial e escolha esse arquivo.\n"
    "5. Clique em Conectar Google e autorize no navegador."
)


class AccountPage(QWidget):
    data_changed = Signal()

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
        self.google_config = label()
        self.google_button = button("Conectar Google", self.toggle_google, "google")
        google, _layout = card(
            "Google (opcional)",
            self.google_status,
            self.google_config,
            row(button("Importar credencial", self.import_google_client, "upload"), self.google_button, 1),
            label(GOOGLE_STEPS),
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
        connected = auth.is_connected()
        if connected:
            email = "" if profile.privacy_mode else auth.connected_email() or ""
            self.google_status.setText(f"Conectado {email}".strip())
        else:
            self.google_status.setText("Desconectado. Conecte para usar o Calendar, o Drive e o Gmail.")
        self.google_config.setText(f"Credencial: {auth.client_secret_label()}")
        self.google_button.setText("Desconectar Google" if connected else "Conectar Google")
        self.google_button.setEnabled(connected or auth.has_client_secret())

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

    def import_google_client(self) -> None:
        if path := pick_google_oauth_client(self):
            self._try(
                lambda: self.services.google_auth.configure_client_secret(path), "Credencial importada."
            )

    def _try(self, action, message: str) -> None:
        try:
            action()
        except TaskfyError as exc:
            toast(self, str(exc))
        else:
            self._changed(message)

    def toggle_google(self) -> None:
        auth = self.services.google_auth
        connected = auth.is_connected()
        run_busy(
            self,
            "Desconectando do Google..." if connected else "Conclua a autorização no navegador...",
            auth.disconnect if connected else auth.connect,
            lambda _result: self._changed("Google desconectado." if connected else "Google conectado."),
            "Falha ao conectar ao Google.",
        )
