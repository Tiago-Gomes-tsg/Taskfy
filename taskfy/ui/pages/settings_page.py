from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.file_validation import (
    MAX_CATEGORY_NAME_LENGTH,
    MAX_FILE_PATH_LENGTH,
    MAX_PRIORITY_DESCRIPTION_LENGTH,
    MAX_PRIORITY_NAME_LENGTH,
)
from taskfy.ui.components.color_palette import ColorPalette
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.utils.file_picker import pick_profile_photo


class SettingsPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Configuracoes")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        self.notice = InlineNotice()
        root.addWidget(self.notice)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        profile_card, profile_layout = self._section("Perfil")
        self.profile_name = QLabel()
        self.profile_name.setObjectName("Muted")
        self.photo_path = QLineEdit()
        self.photo_path.setPlaceholderText("Caminho da foto de perfil")
        self.photo_path.setMaxLength(MAX_FILE_PATH_LENGTH)
        choose_photo = QPushButton("Escolher foto")
        choose_photo.setProperty("buttonRole", "edit")
        choose_photo.clicked.connect(self.choose_photo)
        photo_button = QPushButton("Salvar foto")
        photo_button.setProperty("buttonRole", "toolbar")
        photo_button.clicked.connect(self.save_photo)
        self.remove_photo_button = QPushButton("Remover foto")
        self.remove_photo_button.setProperty("buttonRole", "danger")
        self.remove_photo_button.clicked.connect(self.remove_photo)
        profile_row = QHBoxLayout()
        profile_row.addWidget(self.profile_name, 1)
        profile_row.addWidget(self.photo_path, 2)
        profile_row.addWidget(choose_photo)
        profile_row.addWidget(photo_button)
        profile_row.addWidget(self.remove_photo_button)
        profile_layout.addLayout(profile_row)
        photo_hint = QLabel("Foto: PNG, JPG, JPEG ou WEBP, entre 256 x 256 e 4096 x 4096 px.")
        photo_hint.setObjectName("Muted")
        photo_hint.setWordWrap(True)
        profile_layout.addWidget(photo_hint)

        appearance_card, appearance_layout = self._section("Aparencia")
        self.theme_combo = QComboBox()
        for value, label in [("dark", "Escuro"), ("light", "Claro"), ("system", "Seguir sistema")]:
            self.theme_combo.addItem(label, value)
        self.theme_combo.currentIndexChanged.connect(lambda _index: self.save_profile())
        self.accent_combo = QComboBox()
        for value, label in [
            ("#FF79A8", "Rosa Taskfy"),
            ("#7FD7FF", "Azul"),
            ("#55D48B", "Verde"),
            ("#FFC170", "Dourado"),
        ]:
            self.accent_combo.addItem(label, value)
        self.accent_combo.currentIndexChanged.connect(lambda _index: self.save_personalization())
        self.privacy_mode = QCheckBox("Ocultar nome, foto e email na interface")
        self.privacy_mode.stateChanged.connect(lambda _state: self.save_profile())
        privacy_mode_hint = QLabel(
            "Mascara seus dados pessoais na sidebar. Nao apaga conta, foto ou conexoes salvas."
        )
        privacy_mode_hint.setObjectName("Muted")
        privacy_mode_hint.setWordWrap(True)
        self.motion_enabled = QCheckBox("Motion e animacoes")
        self.motion_enabled.stateChanged.connect(lambda _state: self.save_personalization())
        save_profile = QPushButton("Salvar perfil")
        save_profile.setObjectName("PrimaryButton")
        save_profile.clicked.connect(self.save_profile)
        for widget in (
            self.theme_combo,
            self.accent_combo,
            self.privacy_mode,
            privacy_mode_hint,
            self.motion_enabled,
            save_profile,
        ):
            appearance_layout.addWidget(widget)

        notifications_card, notifications_layout = self._section("Notificacoes")
        notifications = QHBoxLayout()
        notifications.addWidget(QLabel("Antecedencia"))
        self.lead_minutes = QSpinBox()
        self.lead_minutes.setRange(5, 24 * 60)
        self.lead_minutes.setValue(15)
        self.lead_minutes.setSuffix(" min")
        self.lead_minutes.valueChanged.connect(lambda _value: self.save_notifications())
        save_notifications = QPushButton("Salvar notificacoes")
        save_notifications.setProperty("buttonRole", "toolbar")
        save_notifications.clicked.connect(self.save_notifications)
        notifications.addWidget(self.lead_minutes)
        notifications.addWidget(save_notifications)
        notifications.addStretch(1)
        notifications_layout.addLayout(notifications)

        privacy_card, privacy_layout = self._section("Privacidade")
        self.offline_mode = QCheckBox("Modo totalmente offline")
        self.offline_mode.stateChanged.connect(lambda _state: self.save_privacy_settings())
        offline_hint = QLabel("Bloqueia Gemini, Google Calendar, Drive e Gmail ate ser desativado.")
        offline_hint.setObjectName("Muted")
        offline_hint.setWordWrap(True)
        self.confirm_ai = QCheckBox("Confirmar antes de enviar dados para IA")
        self.confirm_ai.stateChanged.connect(lambda _state: self.save_privacy_settings())
        confirm_ai_hint = QLabel("Quando ligado, o chat pede um segundo clique antes de mandar resumo das tarefas.")
        confirm_ai_hint.setObjectName("Muted")
        confirm_ai_hint.setWordWrap(True)
        self.block_external = QCheckBox("Bloquear conexoes externas opcionais")
        self.block_external.stateChanged.connect(lambda _state: self.save_privacy_settings())
        external_hint = QLabel("Mantem o app local e desativa chamadas opcionais a servicos externos.")
        external_hint.setObjectName("Muted")
        external_hint.setWordWrap(True)
        for widget in (
            self.offline_mode,
            offline_hint,
            self.confirm_ai,
            confirm_ai_hint,
            self.block_external,
            external_hint,
        ):
            privacy_layout.addWidget(widget)

        runtime_card, runtime_layout = self._section("Segundo plano")
        runtime_hint = QLabel(
            "Desativado por padrao. Quando ligado, fechar a janela mantem o Taskfy na bandeja para notificacoes, foco e musica."
        )
        runtime_hint.setObjectName("Muted")
        runtime_hint.setWordWrap(True)
        self.keep_running = QCheckBox("Manter rodando ao fechar")
        self.keep_running.stateChanged.connect(lambda _state: self.save_runtime_settings())
        self.start_minimized = QCheckBox("Iniciar minimizado na bandeja")
        self.start_minimized.stateChanged.connect(lambda _state: self.save_runtime_settings())
        self.background_notifications = QCheckBox("Exibir notificacoes em segundo plano")
        self.background_notifications.stateChanged.connect(lambda _state: self.save_runtime_settings())
        runtime_layout.addWidget(runtime_hint)
        for widget in (self.keep_running, self.start_minimized, self.background_notifications):
            runtime_layout.addWidget(widget)

        integrations_card, integrations_layout = self._section("Integracoes")
        self.google_status = QLabel()
        self.google_status.setObjectName("Muted")
        self.google_status.setWordWrap(True)
        self.gemini_status = QLabel()
        self.gemini_status.setObjectName("Muted")
        self.gemini_status.setWordWrap(True)
        integrations_layout.addWidget(self.google_status)
        integrations_layout.addWidget(self.gemini_status)

        backup_card, backup_layout = self._section("Backup")
        self.backup_status = QLabel()
        self.backup_status.setObjectName("Muted")
        self.backup_status.setWordWrap(True)
        backup_layout.addWidget(self.backup_status)

        data_card, data_layout = self._section("Dados locais")
        self.data_dir_label = QLabel()
        self.data_dir_label.setObjectName("Muted")
        self.data_dir_label.setWordWrap(True)
        data_layout.addWidget(self.data_dir_label)

        music_card, music_layout = self._section("Musica")
        self.music_status = QLabel()
        self.music_status.setObjectName("Muted")
        self.music_status.setWordWrap(True)
        music_layout.addWidget(self.music_status)

        gamification_card, gamification_layout = self._section("Progresso")
        self.gamification_status = QLabel()
        self.gamification_status.setObjectName("Muted")
        self.gamification_status.setWordWrap(True)
        gamification_layout.addWidget(self.gamification_status)

        categories_card, categories_layout = self._section("Categorias")
        hint = QLabel("Arraste categorias e prioridades para reordenar.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        categories_layout.addWidget(hint)

        self.category_list = QListWidget()
        self.priority_list = QListWidget()
        self.category_list.currentItemChanged.connect(lambda _current, _previous: self._fill_category())
        self.priority_list.currentItemChanged.connect(lambda _current, _previous: self._fill_priority())
        categories_layout.addWidget(self._category_manager())

        priorities_card, priorities_layout = self._section("Prioridades")
        priorities_layout.addWidget(self._priority_manager())

        cards = [
            profile_card,
            appearance_card,
            notifications_card,
            privacy_card,
            runtime_card,
            integrations_card,
            backup_card,
            data_card,
            music_card,
            gamification_card,
            categories_card,
            priorities_card,
        ]
        for index, card in enumerate(cards):
            grid.addWidget(card, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

    def _section(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("SettingsSection")
        card.setMinimumWidth(320)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
        return card, layout

    def _category_manager(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        self.category_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        layout.addWidget(self.category_list)
        self.category_name = QLineEdit()
        self.category_name.setPlaceholderText("Nome")
        self.category_name.setMaxLength(MAX_CATEGORY_NAME_LENGTH)
        self.category_color = QLineEdit("#EFA1B5")
        self.category_color.setPlaceholderText("#RRGGBB")
        self.category_color.setMaxLength(7)
        self.category_palette = ColorPalette("#EFA1B5")
        self.category_palette.color_changed.connect(self.category_color.setText)
        self.category_color.textChanged.connect(self.category_palette.set_color)
        layout.addWidget(self.category_name)
        layout.addWidget(self.category_color)
        layout.addWidget(self.category_palette)
        row = QHBoxLayout()
        add = QPushButton("Adicionar")
        save = QPushButton("Salvar edicao")
        delete = QPushButton("Excluir")
        save_order = QPushButton("Salvar ordem")
        add.setProperty("buttonRole", "create")
        save.setProperty("buttonRole", "edit")
        delete.setProperty("buttonRole", "danger")
        save_order.setProperty("buttonRole", "toolbar")
        add.clicked.connect(self.add_category)
        save.clicked.connect(self.save_category)
        delete.clicked.connect(self.delete_category)
        save_order.clicked.connect(self.save_order)
        row.addWidget(add)
        row.addWidget(save)
        row.addWidget(delete)
        row.addWidget(save_order)
        layout.addLayout(row)
        return panel

    def _priority_manager(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        self.priority_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        layout.addWidget(self.priority_list)
        self.priority_name = QLineEdit()
        self.priority_name.setPlaceholderText("Nome")
        self.priority_name.setMaxLength(MAX_PRIORITY_NAME_LENGTH)
        self.priority_color = QLineEdit("#FF79A8")
        self.priority_color.setPlaceholderText("#RRGGBB")
        self.priority_color.setMaxLength(7)
        self.priority_palette = ColorPalette("#FF79A8")
        self.priority_palette.color_changed.connect(self.priority_color.setText)
        self.priority_color.textChanged.connect(self.priority_palette.set_color)
        self.priority_weight = QSpinBox()
        self.priority_weight.setRange(0, 999)
        self.priority_weight.setValue(50)
        self.priority_description = QLineEdit()
        self.priority_description.setPlaceholderText("Descricao")
        self.priority_description.setMaxLength(MAX_PRIORITY_DESCRIPTION_LENGTH)
        layout.addWidget(self.priority_name)
        layout.addWidget(self.priority_color)
        layout.addWidget(self.priority_palette)
        layout.addWidget(self.priority_weight)
        layout.addWidget(self.priority_description)
        row = QHBoxLayout()
        add = QPushButton("Adicionar")
        save = QPushButton("Salvar edicao")
        delete = QPushButton("Excluir")
        save_order = QPushButton("Salvar ordem")
        add.setProperty("buttonRole", "create")
        save.setProperty("buttonRole", "edit")
        delete.setProperty("buttonRole", "danger")
        save_order.setProperty("buttonRole", "toolbar")
        add.clicked.connect(self.add_priority)
        save.clicked.connect(self.save_priority)
        delete.clicked.connect(self.delete_priority)
        save_order.clicked.connect(self.save_order)
        row.addWidget(add)
        row.addWidget(save)
        row.addWidget(delete)
        row.addWidget(save_order)
        layout.addLayout(row)
        return panel

    def refresh(self) -> None:
        profile = self.services.profile_service.get_profile()
        self.profile_name.setText(f"Perfil local: {profile.name}")
        self.photo_path.setText(profile.photo_path or "")
        self.remove_photo_button.setEnabled(bool(profile.photo_path))
        self._set_combo(self.theme_combo, profile.theme_preference)
        self._set_combo(
            self.accent_combo,
            self.services.settings_service.get("ui.accent", "#FF79A8") or "#FF79A8",
        )
        privacy_blocked = self.privacy_mode.blockSignals(True)
        self.privacy_mode.setChecked(profile.privacy_mode)
        self.privacy_mode.blockSignals(privacy_blocked)
        motion_blocked = self.motion_enabled.blockSignals(True)
        self.motion_enabled.setChecked(self.services.settings_service.get_bool("ui.motion", True))
        self.motion_enabled.blockSignals(motion_blocked)
        lead_blocked = self.lead_minutes.blockSignals(True)
        self.lead_minutes.setValue(
            int(self.services.settings_service.get("notifications.lead_minutes", "15") or 15)
        )
        self.lead_minutes.blockSignals(lead_blocked)

        offline_blocked = self.offline_mode.blockSignals(True)
        self.offline_mode.setChecked(self.services.settings_service.get_bool("privacy.offline_mode", False))
        self.offline_mode.blockSignals(offline_blocked)
        confirm_ai_blocked = self.confirm_ai.blockSignals(True)
        self.confirm_ai.setChecked(self.services.settings_service.get_bool("privacy.confirm_ai", True))
        self.confirm_ai.blockSignals(confirm_ai_blocked)
        external_blocked = self.block_external.blockSignals(True)
        self.block_external.setChecked(
            self.services.settings_service.get_bool("privacy.block_external", False)
        )
        self.block_external.blockSignals(external_blocked)
        keep_running_blocked = self.keep_running.blockSignals(True)
        self.keep_running.setChecked(
            self.services.settings_service.get_bool("runtime.keep_running_on_close", False)
        )
        self.keep_running.blockSignals(keep_running_blocked)
        start_minimized_blocked = self.start_minimized.blockSignals(True)
        self.start_minimized.setChecked(
            self.services.settings_service.get_bool("runtime.start_minimized", False)
        )
        self.start_minimized.blockSignals(start_minimized_blocked)
        background_notifications_blocked = self.background_notifications.blockSignals(True)
        self.background_notifications.setChecked(
            self.services.settings_service.get_bool("runtime.background_notifications", True)
        )
        self.background_notifications.blockSignals(background_notifications_blocked)

        if self.services.google_auth.is_connected():
            email = self.services.google_auth.connected_email() or ""
            self.google_status.setText(f"Google conectado: {email}".strip())
        else:
            self.google_status.setText("Google desconectado. Integracoes online sao opcionais.")
        self.google_status.setText(
            f"{self.google_status.text()}\nOAuth local: {self.services.google_auth.client_secret_label()}"
        )
        gemini_status = self.services.gemini.status()
        self.gemini_status.setText(f"Gemini: {gemini_status}")
        self.backup_status.setText(f"Pasta de backups: {self.services.config.backups_dir}")
        self.data_dir_label.setText(f"Pasta de dados: {self.services.config.data_dir}")
        playlist = self.services.settings_service.get("audio.playlist", "[]") or "[]"
        self.music_status.setText(
            "Pagina Musica ativa com fila, progresso, seek, shuffle e loop."
            if playlist != "[]"
            else "Sem musicas locais. Use a pagina Musica para importar arquivos."
        )
        gamification = self.services.gamification_service.snapshot()
        self.gamification_status.setText(
            f"Nivel {gamification['level']} | {gamification['xp']} XP | "
            f"{len([item for item in gamification['achievements'] if item['unlocked']])} conquistas | "
            f"streak max {max(gamification['streaks'].values()) if gamification['streaks'] else 0}d"
        )

        self.category_list.clear()
        for category in self.services.category_service.list_categories():
            item = QListWidgetItem(f"{category.name} ({category.task_count})")
            item.setData(1, category.id)
            item.setData(2, category.name)
            item.setData(3, category.color)
            self.category_list.addItem(item)
        self.priority_list.clear()
        for priority in self.services.priority_service.list_priorities():
            item = QListWidgetItem(f"{priority.name} | peso {priority.weight}")
            item.setData(1, priority.id)
            item.setData(2, priority.name)
            item.setData(3, priority.color)
            item.setData(4, priority.weight)
            item.setData(5, priority.description or "")
            self.priority_list.addItem(item)

    def _set_combo(self, combo: QComboBox, value: str) -> None:
        was_blocked = combo.blockSignals(True)
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                combo.blockSignals(was_blocked)
                return
        combo.blockSignals(was_blocked)

    def save_photo(self) -> None:
        path = Path(self.photo_path.text().strip()) if self.photo_path.text().strip() else None
        try:
            if not path:
                self.notice.show_message("Selecione uma imagem PNG, JPG, JPEG ou WEBP.")
                return
            self.services.profile_service.update_profile(photo_source=path)
            self.notice.show_message("Foto salva.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def choose_photo(self) -> None:
        path = pick_profile_photo(self)
        if not path:
            return
        self.photo_path.setText(str(path))
        self.save_photo()

    def remove_photo(self) -> None:
        self.services.profile_service.remove_profile_photo()
        self.photo_path.clear()
        self.notice.show_message("Foto de perfil removida.")
        self.data_changed.emit()
        self.refresh()

    def save_profile(self) -> None:
        try:
            self.services.profile_service.update_profile(
                name=None,
                theme_preference=self.theme_combo.currentData(),
                privacy_mode=self.privacy_mode.isChecked(),
            )
            self.notice.show_message("Personalizacao aplicada.")
            self.data_changed.emit()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def save_personalization(self) -> None:
        self.services.settings_service.set("ui.accent", self.accent_combo.currentData())
        self.services.settings_service.set_bool("ui.motion", self.motion_enabled.isChecked())
        self.notice.show_message("Preferencias visuais salvas.")
        self.data_changed.emit()

    def save_notifications(self) -> None:
        self.services.settings_service.set("notifications.lead_minutes", str(self.lead_minutes.value()))
        self.notice.show_message("Preferencias de notificacao salvas.")
        self.data_changed.emit()

    def save_privacy_settings(self) -> None:
        self.services.settings_service.set_bool("privacy.offline_mode", self.offline_mode.isChecked())
        self.services.settings_service.set_bool("privacy.confirm_ai", self.confirm_ai.isChecked())
        self.services.settings_service.set_bool("privacy.block_external", self.block_external.isChecked())
        self.notice.show_message("Preferencias de privacidade salvas.")
        self.data_changed.emit()

    def save_runtime_settings(self) -> None:
        self.services.settings_service.set_bool(
            "runtime.keep_running_on_close", self.keep_running.isChecked()
        )
        self.services.settings_service.set_bool("runtime.start_minimized", self.start_minimized.isChecked())
        self.services.settings_service.set_bool(
            "runtime.background_notifications", self.background_notifications.isChecked()
        )
        self.notice.show_message("Preferencias de segundo plano salvas.")
        self.data_changed.emit()

    def add_category(self) -> None:
        name = self.category_name.text().strip()
        if not name:
            return
        try:
            self.services.category_service.create_category(
                name, self.category_color.text().strip() or "#EFA1B5"
            )
            self.category_name.clear()
            self.notice.show_message("Categoria criada.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def save_category(self) -> None:
        item = self.category_list.currentItem()
        if not item:
            return
        try:
            self.services.category_service.update_category(
                item.data(1),
                self.category_name.text().strip() or item.data(2),
                self.category_color.text().strip() or item.data(3),
            )
            self.notice.show_message("Categoria atualizada.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def delete_category(self) -> None:
        item = self.category_list.currentItem()
        if item:
            self.services.category_service.delete_category(item.data(1))
            self.notice.show_message("Categoria excluida.")
            self.data_changed.emit()
            self.refresh()

    def add_priority(self) -> None:
        name = self.priority_name.text().strip()
        if not name:
            return
        try:
            self.services.priority_service.create_priority(
                name,
                self.priority_color.text().strip() or "#FF79A8",
                self.priority_weight.value(),
                self.priority_description.text().strip() or "Prioridade personalizada",
            )
            self.priority_name.clear()
            self.notice.show_message("Prioridade criada.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def save_priority(self) -> None:
        item = self.priority_list.currentItem()
        if not item:
            return
        try:
            self.services.priority_service.update_priority(
                item.data(1),
                self.priority_name.text().strip() or item.data(2),
                self.priority_color.text().strip() or item.data(3),
                self.priority_weight.value(),
                self.priority_description.text().strip() or item.data(5),
            )
            self.notice.show_message("Prioridade atualizada.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def delete_priority(self) -> None:
        item = self.priority_list.currentItem()
        if item:
            self.services.priority_service.delete_priority(item.data(1))
            self.notice.show_message("Prioridade excluida.")
            self.data_changed.emit()
            self.refresh()

    def save_order(self) -> None:
        category_ids = [self.category_list.item(i).data(1) for i in range(self.category_list.count())]
        priority_ids = [self.priority_list.item(i).data(1) for i in range(self.priority_list.count())]
        self.services.category_service.reorder(category_ids)
        self.services.priority_service.reorder(priority_ids)
        self.notice.show_message("Ordem salva.")
        self.data_changed.emit()
        self.refresh()

    def _fill_category(self) -> None:
        item = self.category_list.currentItem()
        if not item:
            return
        self.category_name.setText(item.data(2))
        self.category_color.setText(item.data(3))
        self.category_palette.set_color(item.data(3))

    def _fill_priority(self) -> None:
        item = self.priority_list.currentItem()
        if not item:
            return
        self.priority_name.setText(item.data(2))
        self.priority_color.setText(item.data(3))
        self.priority_palette.set_color(item.data(3))
        self.priority_weight.setValue(int(item.data(4) or 0))
        self.priority_description.setText(item.data(5))
