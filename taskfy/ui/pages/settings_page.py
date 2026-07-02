from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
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
        title = QLabel("Configurações")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        profile_row = QHBoxLayout()
        self.profile_name = QLabel()
        self.photo_path = QLineEdit()
        self.photo_path.setPlaceholderText("Caminho da foto de perfil")
        self.photo_path.setMaxLength(MAX_FILE_PATH_LENGTH)
        choose_photo = QPushButton("Escolher foto")
        choose_photo.setProperty("buttonRole", "edit")
        choose_photo.clicked.connect(self.choose_photo)
        photo_button = QPushButton("Salvar foto")
        photo_button.setProperty("buttonRole", "toolbar")
        photo_button.clicked.connect(self.save_photo)
        profile_row.addWidget(self.profile_name, 1)
        profile_row.addWidget(self.photo_path, 2)
        profile_row.addWidget(choose_photo)
        profile_row.addWidget(photo_button)
        root.addLayout(profile_row)
        photo_hint = QLabel("Foto: PNG, JPG, JPEG ou WEBP, entre 256 x 256 e 4096 x 4096 px.")
        photo_hint.setObjectName("Muted")
        root.addWidget(photo_hint)

        preferences = QHBoxLayout()
        self.theme_combo = QComboBox()
        for value, label in [("dark", "Escuro"), ("light", "Claro"), ("system", "Seguir sistema")]:
            self.theme_combo.addItem(label, value)
        self.theme_combo.currentIndexChanged.connect(lambda _index: self.save_profile())
        self.accent_combo = QComboBox()
        for value, label in [
            ("#FF79A8", "Rosa Taskfy"),
            ("#7FD7FF", "Azul pop"),
            ("#55D48B", "Verde foco"),
            ("#FFC170", "Dourado"),
        ]:
            self.accent_combo.addItem(label, value)
        self.accent_combo.currentIndexChanged.connect(lambda _index: self.save_personalization())
        self.privacy_mode = QCheckBox("Modo privacidade")
        self.privacy_mode.stateChanged.connect(lambda _state: self.save_profile())
        self.motion_enabled = QCheckBox("Motion e animacoes")
        self.motion_enabled.setText("Motion e animações")
        self.motion_enabled.stateChanged.connect(lambda _state: self.save_personalization())
        save_profile = QPushButton("Salvar perfil")
        save_profile.setObjectName("PrimaryButton")
        save_profile.clicked.connect(self.save_profile)
        preferences.addWidget(self.theme_combo)
        preferences.addWidget(self.accent_combo)
        preferences.addWidget(self.privacy_mode)
        preferences.addWidget(self.motion_enabled)
        preferences.addWidget(save_profile)
        root.addLayout(preferences)

        notifications = QHBoxLayout()
        notifications.addWidget(QLabel("Antecedência de notificação"))
        self.lead_minutes = QSpinBox()
        self.lead_minutes.setRange(5, 24 * 60)
        self.lead_minutes.setValue(15)
        self.lead_minutes.setSuffix(" min")
        self.lead_minutes.valueChanged.connect(lambda _value: self.save_notifications())
        save_notifications = QPushButton("Salvar notificações")
        save_notifications.setProperty("buttonRole", "toolbar")
        save_notifications.clicked.connect(self.save_notifications)
        notifications.addWidget(self.lead_minutes)
        notifications.addWidget(save_notifications)
        notifications.addStretch(1)
        root.addLayout(notifications)

        hint = QLabel(
            "Arraste categorias e prioridades para reordenar. Isso é sublista editável; tarefas ficam na aba Tarefas."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        lists = QHBoxLayout()
        self.category_list = QListWidget()
        self.priority_list = QListWidget()
        self.category_list.currentItemChanged.connect(lambda _current, _previous: self._fill_category())
        self.priority_list.currentItemChanged.connect(lambda _current, _previous: self._fill_priority())
        lists.addWidget(self._category_manager(), 1)
        lists.addWidget(self._priority_manager(), 1)
        root.addLayout(lists, 1)

    def _category_manager(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("Categorias"))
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
        save = QPushButton("Salvar edição")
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
        layout.addWidget(QLabel("Prioridades"))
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
        self.priority_description.setPlaceholderText("Descrição")
        self.priority_description.setMaxLength(MAX_PRIORITY_DESCRIPTION_LENGTH)
        layout.addWidget(self.priority_name)
        layout.addWidget(self.priority_color)
        layout.addWidget(self.priority_palette)
        layout.addWidget(self.priority_weight)
        layout.addWidget(self.priority_description)
        row = QHBoxLayout()
        add = QPushButton("Adicionar")
        save = QPushButton("Salvar edição")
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
        self._set_combo(self.theme_combo, profile.theme_preference)
        self._set_combo(self.accent_combo, self.services.settings_service.get("ui.accent", "#FF79A8") or "#FF79A8")
        privacy_blocked = self.privacy_mode.blockSignals(True)
        self.privacy_mode.setChecked(profile.privacy_mode)
        self.privacy_mode.blockSignals(privacy_blocked)
        motion_blocked = self.motion_enabled.blockSignals(True)
        self.motion_enabled.setChecked(self.services.settings_service.get_bool("ui.motion", True))
        self.motion_enabled.blockSignals(motion_blocked)
        lead_blocked = self.lead_minutes.blockSignals(True)
        self.lead_minutes.setValue(int(self.services.settings_service.get("notifications.lead_minutes", "15") or 15))
        self.lead_minutes.blockSignals(lead_blocked)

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
        text = self.photo_path.text().strip()
        if text:
            from pathlib import Path

            path = Path(text)
        else:
            path = None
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

    def save_profile(self) -> None:
        self.services.profile_service.update_profile(
            name=None,
            theme_preference=self.theme_combo.currentData(),
            privacy_mode=self.privacy_mode.isChecked(),
        )
        self.notice.show_message("Personalização aplicada em tempo real.")
        self.data_changed.emit()

    def save_personalization(self) -> None:
        self.services.settings_service.set("ui.accent", self.accent_combo.currentData())
        self.services.settings_service.set_bool("ui.motion", self.motion_enabled.isChecked())
        self.notice.show_message("Preferências visuais salvas.")
        self.data_changed.emit()

    def save_notifications(self) -> None:
        self.services.settings_service.set("notifications.lead_minutes", str(self.lead_minutes.value()))
        self.notice.show_message("Preferências de notificação salvas.")
        self.data_changed.emit()

    def add_category(self) -> None:
        name = self.category_name.text().strip()
        if not name:
            return
        try:
            self.services.category_service.create_category(name, self.category_color.text().strip() or "#EFA1B5")
            self.category_name.clear()
            self.notice.show_message("Categoria criada. Você pode arrastar itens da lista para reordenar.")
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
            self.notice.show_message("Categoria excluída.")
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
            self.notice.show_message("Prioridade criada. Você pode arrastar prioridades para mudar a ordem/peso.")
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
            self.notice.show_message("Prioridade excluída.")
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
