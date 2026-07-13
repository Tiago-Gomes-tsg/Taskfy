from __future__ import annotations

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout, QWidget

from taskfy.integrations.gemini.prompt_builder import PromptBuilder
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class ConversationPage(QWidget):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.prompt_builder = PromptBuilder()
        self.thread_pool = QThreadPool.globalInstance()
        self.pending_question: str | None = None
        self.pending_prompt: str | None = None
        self.loading = None
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Conversa")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        self.messages = QTextEdit()
        self.messages.setReadOnly(True)
        root.addWidget(self.messages, 1)

        footer = QHBoxLayout()
        self.input = QTextEdit()
        self.input.setMaximumHeight(82)
        self.input.setPlaceholderText("Pergunte sobre suas tarefas")
        self.ask_button = QPushButton("Enviar")
        self.ask_button.setObjectName("PrimaryButton")
        self.ask_button.setIcon(icon("ai"))
        self.ask_button.clicked.connect(self.ask)
        footer.addWidget(self.input, 1)
        footer.addWidget(self.ask_button)
        root.addLayout(footer)

    def refresh(self) -> None:
        self.messages.clear()
        for message in self.services.analytics_service.conversation_messages():
            self.messages.append(f"Taskfy: {message}")
        if not self.services.gemini.has_key():
            self.messages.append("\nTaskfy: Gemini é opcional e ainda não configurado. Vou responder por regras locais.")

    def ask(self) -> None:
        question = self.input.toPlainText().strip()
        if not question:
            return
        self.messages.append(f"\nVocê: {question}")
        if not self.services.gemini.has_key():
            self.messages.append(f"Taskfy: sugestão local: {self._local_answer(question)}")
            self.input.clear()
            return

        tasks = self.services.task_service.list_tasks(limit=100)
        context = self.prompt_builder.task_summary(
            tasks,
            private_mode=self.services.profile_service.get_profile().privacy_mode,
        )
        preview = self.prompt_builder.productivity_question(question, context)
        confirm_ai = self.services.settings_service.get_bool("privacy.confirm_ai", True)
        if confirm_ai and (self.pending_question != question or self.pending_prompt != preview):
            self.pending_question = question
            self.pending_prompt = preview
            self.notice.show_message(
                "Clique em Enviar novamente para permitir o envio de um resumo das tarefas ao Gemini."
            )
            return

        self.pending_question = None
        self.pending_prompt = None
        self.ask_button.setEnabled(False)
        self.loading = self.window().show_loading("Consultando Gemini...")
        worker = Worker(self.services.gemini.ask, preview)
        worker.signals.finished.connect(self._ask_done)
        worker.signals.failed.connect(self._ask_failed)
        self.thread_pool.start(worker)

    def _ask_done(self, answer: object) -> None:
        self._close_loading()
        self.ask_button.setEnabled(True)
        self.messages.append(f"Gemini: {answer or 'Sem resposta retornada.'}")
        self.input.clear()

    def _ask_failed(self, error: str) -> None:
        self._close_loading()
        self.ask_button.setEnabled(True)
        question = self.input.toPlainText().strip() or self.pending_question or ""
        message = error.splitlines()[-1] if error else "Falha ao consultar Gemini."
        self.notice.show_message(message)
        if question:
            self.messages.append(f"Taskfy: Gemini indisponivel agora. Sugestao local: {self._local_answer(question)}")
            self.input.clear()

    def _close_loading(self) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None

    def _local_answer(self, question: str) -> str:
        data = self.services.analytics_service.dashboard()
        lowered = question.lower()
        if "atras" in lowered:
            return f"Você tem {data['overdue']} tarefas atrasadas."
        if "hoje" in lowered or "agora" in lowered:
            return f"Comece por uma tarefa de maior prioridade. Hoje há {data['today']} tarefas com prazo."
        if "semana" in lowered or "resumo" in lowered:
            return f"Conclusão atual: {data['completion_rate']}%. Categoria mais ativa: {data['top_category']}."
        return "Posso resumir o dia, listar atrasos ou sugerir a próxima tarefa com base em prioridade e prazo."
