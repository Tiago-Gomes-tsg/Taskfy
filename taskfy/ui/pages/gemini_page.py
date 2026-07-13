from __future__ import annotations

from PySide6.QtCore import QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class GeminiPage(QWidget):
    data_changed = Signal()
    STATUS_LABELS = {
        "not_configured": "Nao configurado",
        "saved": "Chave salva, ainda nao validada",
        "valid": "Chave validada",
        "invalid": "Chave invalida ou sem permissao",
        "blocked": "Chave bloqueada ou API sem permissao",
        "quota": "Limite/cota atingido",
        "model_error": "Modelo recusado",
        "error": "Erro na ultima chamada",
    }

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.thread_pool = QThreadPool.globalInstance()
        self.loading = None
        self.validate_worker = None
        self.validation_token = 0
        self.validation_timeout = QTimer(self)
        self.validation_timeout.setSingleShot(True)
        self.validation_timeout.setInterval(45_000)
        self.validation_timeout.timeout.connect(self._validate_timeout)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("IA Gemini")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        self.status = QLabel()
        self.status.setObjectName("Muted")
        root.addWidget(self.status)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        row = QHBoxLayout()
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("Cole a chave API do Gemini")
        show = QPushButton("Mostrar")
        show.setIcon(icon("ai"))
        show.clicked.connect(self.toggle_key)
        row.addWidget(self.key_input, 1)
        row.addWidget(show)
        root.addLayout(row)

        model_row = QHBoxLayout()
        model_label = QLabel("Modelo")
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        for model in self.services.gemini.MODEL_CHOICES:
            self.model_combo.addItem(model, model)
        self.model_combo.currentTextChanged.connect(self.save_model)
        model_row.addWidget(model_label)
        model_row.addWidget(self.model_combo, 1)
        root.addLayout(model_row)

        actions = QHBoxLayout()
        for text, callback in [
            ("Validar", self.validate_key),
            ("Salvar", self.save_key),
            ("Apagar", self.delete_key),
        ]:
            button = QPushButton(text)
            if text == "Salvar":
                button.setObjectName("PrimaryButton")
                button.setIcon(icon("check"))
            elif text == "Apagar":
                button.setIcon(icon("delete"))
            else:
                button.setIcon(icon("ai"))
            button.clicked.connect(callback)
            actions.addWidget(button)
        root.addLayout(actions)

        tutorial = QTextEdit()
        tutorial.setReadOnly(True)
        tutorial.setText(
            "Tutorial rapido:\n"
            "1. Acesse o Google AI Studio.\n"
            "2. Crie uma API Key para Gemini.\n"
            "3. Cole a chave no Taskfy e valide.\n"
            "4. Restrinja a chave para Gemini API quando possivel.\n"
            "5. Nunca publique a chave em repositorios, prints, logs ou videos.\n\n"
            "Se aparecer 'muitas requisicoes' ou limite/cota atingido, o projeto da chave esta sem cota "
            "ou temporariamente limitado. Aguarde a cota voltar, use outra chave/projeto ou habilite faturamento "
            "no Google Cloud se sua conta exigir.\n\n"
            "Se aparecer Bad Request/400, tente o modelo gemini-flash-latest ou outro modelo da lista. "
            "O Taskfy tambem tenta alguns fallbacks automaticamente.\n\n"
            "Esta chave serve apenas para recursos de IA Gemini. "
            "Google Calendar, Drive e Gmail usam outro tipo de credencial: OAuth Client JSON, configurado na aba Calendario."
        )
        root.addWidget(tutorial, 1)

    def refresh(self) -> None:
        status = self.services.gemini.status()
        self.status.setText(
            f"Status: {self.STATUS_LABELS.get(status, status)} | Modelo: {self.services.gemini.model()}"
        )
        self._sync_model_combo()

    def toggle_key(self) -> None:
        mode = self.key_input.echoMode()
        self.key_input.setEchoMode(
            QLineEdit.EchoMode.Normal
            if mode == QLineEdit.EchoMode.Password
            else QLineEdit.EchoMode.Password
        )

    def save_key(self) -> None:
        try:
            self.services.gemini.set_model(self.model_combo.currentText())
            self.services.gemini.save_key(self.key_input.text())
            self.notice.show_message("Chave Gemini salva com armazenamento seguro.")
            self.refresh()
            self.data_changed.emit()
        except Exception as exc:
            self.notice.show_message(str(exc))

    def validate_key(self) -> None:
        try:
            self.services.gemini.set_model(self.model_combo.currentText())
        except Exception as exc:
            self.notice.show_message(str(exc))
            return
        self.validation_token += 1
        token = self.validation_token
        self.loading = self.window().show_loading("Validando Gemini...")
        worker = Worker(self.services.gemini.validate_key, self.key_input.text() or None)
        self.validate_worker = worker
        worker.signals.finished.connect(lambda _result: self._validate_done(token))
        worker.signals.failed.connect(lambda error: self._validate_failed(error, token))
        self.validation_timeout.start()
        self.thread_pool.start(worker)

    def _validate_done(self, token: int) -> None:
        if token != self.validation_token:
            return
        self.validation_timeout.stop()
        self.validate_worker = None
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message("Chave Gemini valida.")
        self.refresh()
        self.data_changed.emit()

    def _validate_failed(self, error: str, token: int) -> None:
        if token != self.validation_token:
            return
        self.validation_timeout.stop()
        self.validate_worker = None
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message(error.splitlines()[-1] if error else "Erro ao validar chave.")
        self.refresh()

    def _validate_timeout(self) -> None:
        self.validation_token += 1
        self.validate_worker = None
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message(
            "Validacao demorou demais. Verifique sua internet e tente novamente; a chave nao foi marcada como validada."
        )
        self.refresh()

    def delete_key(self) -> None:
        self.services.gemini.delete_key()
        self.key_input.clear()
        self.notice.show_message("Chave Gemini apagada.")
        self.refresh()
        self.data_changed.emit()

    def save_model(self, value: str) -> None:
        try:
            self.services.gemini.set_model(value)
        except Exception:
            return
        self.refresh()

    def _sync_model_combo(self) -> None:
        model = self.services.gemini.model()
        self.model_combo.blockSignals(True)
        index = self.model_combo.findText(model)
        if index >= 0:
            self.model_combo.setCurrentIndex(index)
        else:
            self.model_combo.setCurrentText(model)
        self.model_combo.blockSignals(False)
