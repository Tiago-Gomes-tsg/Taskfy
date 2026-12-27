from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from taskfy import __version__
from taskfy.app.config import project_root
from taskfy.core.about import RELEASES
from taskfy.core.errors import TaskfyError
from taskfy.core.file_validation import (
    MAX_CATEGORY_NAME_LENGTH,
    MAX_PRIORITY_DESCRIPTION_LENGTH,
    MAX_PRIORITY_NAME_LENGTH,
)
from taskfy.core.persona import DEFAULT_NAME, LONGEST_NAME, NAME_SETTING, clean_name
from taskfy.integrations.speech.tone import Tone
from taskfy.ui import motion
from taskfy.ui.components.companion import EVERYWHERE
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    button,
    card,
    confirm,
    label,
    page_layout,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes.palettes import PALETTES, palette_for
from taskfy.ui.threat.mode import GAME, GAMES, ON, PACE, PACES, game_of, pace_of
from taskfy.ui.threat.voice import VOLUME, volume_of
from taskfy.ui.voice import NO_SOUND, Speaker

ACCENTS = [("Cor do tema", ""), ("Rosa", "#FF79A8"), ("Azul", "#7FD7FF"), ("Verde", "#55D48B"), ("Dourado", "#FFC170"), ("Lilás", "#D7A4FF")]
LICENCES = "https://github.com/Tiago-Gomes-tsg/Taskfy/blob/main/docs/licencas.md"
THEMES = [(palette.name, key) for key, palette in PALETTES.items()] + [("Seguir o sistema", "system")]


class SettingsPage(QWidget):
    data_changed = Signal()
    tease_requested = Signal()
    quit_requested = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self._loading = False
        self._switches: list[tuple[QCheckBox, str, bool]] = []
        root = page_layout(self, "Configurações")
        scroll, content = scroll_column()
        root.addWidget(scroll, 1)
        columns = QHBoxLayout()
        columns.setSpacing(12)
        content.addLayout(columns)
        content.addStretch(1)
        left, right = QVBoxLayout(), QVBoxLayout()
        for column in (left, right):
            column.setSpacing(12)
            columns.addLayout(column, 1)
        for column, section in (
            (left, self._appearance()),
            (left, self._companion()),
            (left, self._voice()),
            (left, self._threat()),
            (left, self._privacy()),
            (left, self._background()),
            (left, self._data()),
            (right, self._categories()),
            (right, self._priorities()),
        ):
            column.addWidget(section)
        left.addStretch(1)
        right.addStretch(1)

    def _appearance(self) -> QWidget:
        self.theme_combo = QComboBox()
        for text, value in THEMES:
            self.theme_combo.addItem(_theme_swatch(value), text, value)
        self.theme_combo.setIconSize(QSize(40, 18))
        self.theme_combo.setMaxVisibleItems(len(THEMES))
        self.accent_combo = QComboBox()
        for text, value in ACCENTS:
            self.accent_combo.addItem(_swatch(value) if value else QIcon(), text, value)
        self.theme_combo.currentIndexChanged.connect(lambda _index: self._change_theme())
        self.accent_combo.currentIndexChanged.connect(
            lambda _index: self._save("ui.accent", self.accent_combo.currentData())
        )
        animations = self._switch("Animações", motion.SETTING, True)
        animations.toggled.connect(motion.use)
        return card(
            "Aparência",
            row(label("Tema", "", wrap=False), 1, self.theme_combo),
            row(label("Cor de destaque", "", wrap=False), 1, self.accent_combo),
            animations,
        )[0]

    def _companion(self) -> QWidget:
        self.agent_name = QLineEdit()
        self.agent_name.setMaxLength(LONGEST_NAME)
        self.agent_name.setPlaceholderText(DEFAULT_NAME)
        self.agent_name.setAccessibleName("Nome da IA")
        self.agent_name.editingFinished.connect(self._save_name)
        return card(
            "Sua IA",
            row(label("Nome", "", wrap=False), 1, self.agent_name),
            self._switch("Olho visível em todas as páginas", EVERYWHERE, True),
            label("Arraste o olho para onde preferir. Ele desvia dos botões. O nome novo vale nas próximas conversas."),
        )[0]

    def _voice(self) -> QWidget:
        self.speaker = Speaker(self.services.voice_service, self)
        self.speaker.changed.connect(self._heard)
        self.tone_sliders: dict[str, QSlider] = {}
        lines = []
        for key, text, low, high, shown in (
            ("speed", "Velocidade", 50, 200, lambda value: f"{value}%"),
            ("pitch", "Tom", 0, 100, lambda value: "grave" if value < 35 else "agudo" if value > 65 else "médio"),
            ("robot", "Nível de robô", 0, 100, lambda value: f"{value}%"),
        ):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(low, high)
            slider.setSingleStep(5)
            slider.setPageStep(10)
            slider.setAccessibleName(f"{text} da voz")
            value = label("", "", wrap=False)
            value.setFixedWidth(48)
            slider.valueChanged.connect(lambda number, value=value, shown=shown: value.setText(shown(number)))
            slider.valueChanged.connect(lambda _number: self._tone_wait.start())
            self.tone_sliders[key] = slider
            title = label(text, "", wrap=False)
            title.setMinimumWidth(92)
            lines.append(row(title, slider, value))
        # Dragging writes only once, when the hand stops.
        self._tone_wait = QTimer(self, singleShot=True, interval=250)
        self._tone_wait.timeout.connect(self._save_tone)
        self.hear_button = button("Ouvir", lambda: self._hear(False), "play")
        self.hear_threat_button = button("Ouvir no modo ameaça", lambda: self._hear(True), "gamepad")
        return card(
            "Voz da sua IA",
            label("Feita dentro do Taskfy, sem internet e sem a voz do Windows. Vale também no celular conectado."),
            *lines,
            row(self.hear_button, self.hear_threat_button, 1, button("Voltar ao normal", self._usual_tone)),
        )[0]

    def _tone(self) -> Tone:
        return Tone(**{key: slider.value() for key, slider in self.tone_sliders.items()})

    def _save_tone(self) -> None:
        self._tone_wait.stop()
        if not self._loading and self._tone() != self.services.voice_service.tone():
            self.services.voice_service.set_tone(self._tone())

    def _show_tone(self, tone: Tone) -> None:
        for key, slider in self.tone_sliders.items():
            slider.setValue(getattr(tone, key))
            slider.valueChanged.emit(slider.value())  # The text beside it, also when the value is the same.

    def _usual_tone(self) -> None:
        self._show_tone(Tone())
        self._save_tone()

    def _hear(self, threat: bool) -> None:
        if self.speaker.speaking:
            self.speaker.hush()
            return
        self._save_tone()
        self.window().day_teller.silence()  # One voice at a time.
        if threat:
            heard = self.speaker.growl("Eu vejo tudo o que você faz. Você não vai escapar.", (volume_of(self.services.settings_service) or 45) / 100)
        else:
            name = clean_name(self.services.settings_service.get(NAME_SETTING))
            heard = self.speaker.say(f"Olá. Eu sou a {name}. Estou pronta para ajudar você.")
        if not heard:
            toast(self, NO_SOUND)

    def _heard(self, on: bool) -> None:
        self.hear_button.setText("Calar" if on else "Ouvir")
        self.hear_button.setIcon(icon("stop" if on else "play", "text"))
        self.hear_threat_button.setDisabled(on)

    def hideEvent(self, event) -> None:  # noqa: N802
        if self._tone_wait.isActive():
            self._save_tone()
        self.speaker.hush()
        super().hideEvent(event)

    def _threat(self) -> QWidget:
        self.threat_pace = QComboBox()
        for key, (text, _average, _fewest) in PACES.items():
            self.threat_pace.addItem(text, key)
        self.threat_pace.setAccessibleName("De quanto em quanto tempo")
        self.threat_pace.currentIndexChanged.connect(lambda _index: self._save(PACE, self.threat_pace.currentData()))
        self.threat_game = QComboBox()
        self.threat_game.addItem("Sortear", "")
        for key, (text, _best) in GAMES.items():
            self.threat_game.addItem(text, key)
        self.threat_game.setAccessibleName("Jogo do modo ameaça")
        self.threat_game.currentIndexChanged.connect(lambda _index: self._save(GAME, self.threat_game.currentData()))
        self.threat_volume = QSlider(Qt.Orientation.Horizontal)
        self.threat_volume.setRange(0, 100)
        self.threat_volume.setPageStep(10)
        self.threat_volume.setTracking(False)
        self.threat_volume.setAccessibleName("Volume dos sons do modo ameaça")
        self.threat_volume.valueChanged.connect(lambda value: self._save(VOLUME, str(value)))
        return card(
            "Modo ameaça",
            label("De vez em quando ela se vira contra você e a tela vira um jogo de nave ou de música. Esc sai na hora, e nada do que você fazia se perde."),
            self._switch("Aparecer sem avisar", ON, True),
            row(label("Frequência", "", wrap=False), 1, self.threat_pace),
            row(label("Jogo", "", wrap=False), 1, self.threat_game),
            row(label("Volume dos sons", "", wrap=False), self.threat_volume),
            label("Tem sons assustadores. Fica desativado durante foco, estudo, treino, vídeo, conversa e outras tarefas, com um aviso no canto. Sem animações, só aparece quando você chama."),
            row(1, button("Provocar agora", self.tease_requested.emit, "gamepad")),
        )[0]

    def _save_name(self) -> None:
        name = clean_name(self.agent_name.text())
        self.agent_name.setText(name)
        if name != clean_name(self.services.settings_service.get(NAME_SETTING)):
            self._save(NAME_SETTING, name)

    def _privacy(self) -> QWidget:
        self.privacy_mode = QCheckBox("Ocultar nome, foto e email na tela")
        self.privacy_mode.toggled.connect(lambda _checked: self._save_theme())
        return card(
            "Privacidade",
            self.privacy_mode,
            self._switch("Modo totalmente offline", "privacy.offline_mode", False),
            self._switch("Bloquear conexões externas opcionais", "privacy.block_external", False),
            label("Os dois últimos impedem o uso da Google Agenda, do Gmail, do Drive e dos repositórios de leitura."),
        )[0]

    def _background(self) -> QWidget:
        self.background_notifications = self._switch(
            "Avisar sobre prazos", "runtime.background_notifications", True
        )
        self.lead_minutes = QSpinBox()
        self.lead_minutes.setRange(5, 24 * 60)
        self.lead_minutes.setSingleStep(5)
        self.lead_minutes.setSuffix(" min antes")
        self.lead_minutes.setKeyboardTracking(False)
        self.lead_minutes.valueChanged.connect(
            lambda value: self._save("notifications.lead_minutes", str(value))
        )
        self.keep_running = self._switch(
            "Continuar ligado ao fechar a janela, no ícone ao lado do relógio", "runtime.keep_running_on_close", True
        )
        self.start_minimized = self._switch("Abrir sem mostrar a janela", "runtime.start_minimized", False)
        self.with_windows = self._switch("Abrir junto com o Windows, sem mostrar a janela", "runtime.start_with_windows", False)
        return card(
            "Avisos e segundo plano",
            self.background_notifications,
            row(label("Antecedência", "", wrap=False), 1, self.lead_minutes),
            self.keep_running,
            self.start_minimized,
            self.with_windows,
            label(
                "Com o Taskfy ligado, o celular e os outros computadores não perdem a conexão com este. "
                "Se o computador suspender, ela volta quando ele acordar."
            ),
            row(button("Sair do Taskfy", self.quit_requested.emit, "close"), 1),
        )[0]

    def _data(self) -> QWidget:
        folder = str(self.services.config.data_dir)
        licences = project_root() / "licencas" / "LICENCAS.txt"  # Only the program that is given out has it.
        address = QUrl.fromLocalFile(str(licences)) if licences.is_file() else QUrl(LICENCES)
        return card(
            "Seus dados",
            label(f"Tudo fica neste computador, em {folder}"),
            row(
                button("Abrir pasta", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder))),
                button("Licenças", lambda: QDesktopServices.openUrl(address)),
                button("Procurar versão nova", lambda: QDesktopServices.openUrl(QUrl(RELEASES))),
                1,
                label(f"Taskfy {__version__}", wrap=False),
            ),
        )[0]

    def _categories(self) -> QWidget:
        self.category_list = self._sortable_list(self._save_category_order)
        self.category_list.itemActivated.connect(lambda _item: self.edit_category())
        return self._manager("Categorias", self.category_list, self.edit_category, self.delete_category)

    def _priorities(self) -> QWidget:
        self.priority_list = self._sortable_list(self._save_priority_order)
        self.priority_list.itemActivated.connect(lambda _item: self.edit_priority())
        return self._manager("Prioridades", self.priority_list, self.edit_priority, self.delete_priority)

    def _manager(self, title: str, items: QListWidget, edit, delete) -> QWidget:
        return card(
            title,
            label("Arraste para mudar a ordem. Clique duas vezes para editar."),
            items,
            row(
                button("Adicionar", lambda: edit(new=True), "plus"),
                button("Editar", edit, "edit"),
                button("Excluir", delete, "delete", danger=True),
                1,
            ),
        )[0]

    def _sortable_list(self, save_order) -> QListWidget:
        items = QListWidget()
        items.setMinimumHeight(196)
        items.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        items.model().rowsMoved.connect(lambda *_args: save_order())
        return items

    def _switch(self, text: str, key: str, default: bool) -> QCheckBox:
        box = QCheckBox(text)
        box.toggled.connect(lambda checked: self._save(key, "true" if checked else "false"))
        self._switches.append((box, key, default))
        return box

    def refresh(self) -> None:
        self._loading = True
        settings = self.services.settings_service
        profile = self.services.profile_service.get_profile()
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(profile.theme_preference)))
        accent = settings.get("ui.accent", "")
        self.accent_combo.setCurrentIndex(max(0, self.accent_combo.findData(accent)))
        self.privacy_mode.setChecked(profile.privacy_mode)
        self.agent_name.setText(clean_name(settings.get(NAME_SETTING)))
        self.threat_pace.setCurrentIndex(self.threat_pace.findData(pace_of(settings)))
        self.threat_game.setCurrentIndex(self.threat_game.findData(game_of(settings)))
        self.threat_volume.setValue(volume_of(settings))
        self._show_tone(self.services.voice_service.tone())
        self._tone_wait.stop()
        for box, key, default in self._switches:
            box.setChecked(settings.get_bool(key, default))
        self.lead_minutes.setValue(min(24 * 60, settings.get_int("notifications.lead_minutes", 15)))
        self._loading = False
        self._refresh_lists()

    def _refresh_lists(self) -> None:
        self._fill(
            self.category_list,
            [
                (item, f"{item.name}  ({item.task_count})")
                for item in self.services.category_service.list_categories()
            ],
        )
        self._fill(
            self.priority_list,
            [(item, item.name) for item in self.services.priority_service.list_priorities()],
        )

    def _fill(self, widget: QListWidget, entries) -> None:
        current = widget.currentRow()
        widget.clear()
        for value, text in entries:
            item = QListWidgetItem(_swatch(value.color), text)
            item.setData(Qt.ItemDataRole.UserRole, value.id)
            widget.addItem(item)
        widget.setCurrentRow(min(max(0, current), widget.count() - 1))

    def _save(self, key: str, value: str) -> None:
        if self._loading:
            return
        self.services.settings_service.set(key, value)
        self.data_changed.emit()

    def _change_theme(self) -> None:
        """Each theme has its own accent, so an accent chosen for the previous one is dropped."""
        if self._loading:
            return
        self.services.settings_service.set("ui.accent", "")
        self.accent_combo.blockSignals(True)
        self.accent_combo.setCurrentIndex(0)
        self.accent_combo.blockSignals(False)
        self._save_theme()

    def _save_theme(self) -> None:
        if self._loading:
            return
        self.services.profile_service.update_profile(
            theme_preference=self.theme_combo.currentData(), privacy_mode=self.privacy_mode.isChecked()
        )
        self.data_changed.emit()

    def _selected(self, widget: QListWidget, items: list):
        current = widget.currentItem()
        wanted = current.data(Qt.ItemDataRole.UserRole) if current else None
        return next((item for item in items if item.id == wanted), None)

    def _lists_changed(self) -> None:
        self._refresh_lists()
        self.data_changed.emit()

    def edit_category(self, new: bool = False) -> None:
        service = self.services.category_service
        item = None if new else self._selected(self.category_list, service.list_categories())

        def save(values: dict) -> None:
            if item:
                service.update_category(item.id, values["name"], values["color"])
            else:
                service.create_category(values["name"], values["color"])
            self._lists_changed()

        open_form(
            self,
            "Editar categoria" if item else "Nova categoria",
            [
                Field("name", "Nome", item.name if item else "", limit=MAX_CATEGORY_NAME_LENGTH),
                Field("color", "Cor", item.color if item else "#7FD7FF", "color"),
            ],
            save,
        )

    def edit_priority(self, new: bool = False) -> None:
        service = self.services.priority_service
        item = None if new else self._selected(self.priority_list, service.list_priorities())

        def save(values: dict) -> None:
            fields = (values["name"], values["color"], values["weight"], values["description"])
            if item:
                service.update_priority(item.id, *fields)
            else:
                service.create_priority(*fields)
            self._lists_changed()

        open_form(
            self,
            "Editar prioridade" if item else "Nova prioridade",
            [
                Field("name", "Nome", item.name if item else "", limit=MAX_PRIORITY_NAME_LENGTH),
                Field("color", "Cor", item.color if item else "#FF79A8", "color"),
                Field("weight", "Peso", item.weight if item else 50, "number", 999, "Peso maior aparece antes"),
                Field(
                    "description",
                    "Descrição",
                    (item.description or "") if item else "",
                    limit=MAX_PRIORITY_DESCRIPTION_LENGTH,
                ),
            ],
            save,
        )

    def delete_category(self) -> None:
        service = self.services.category_service
        self._delete(
            self._selected(self.category_list, service.list_categories()),
            "Excluir categoria",
            "As tarefas dela continuam existindo, sem categoria.",
            service.delete_category,
        )

    def delete_priority(self) -> None:
        service = self.services.priority_service
        self._delete(
            self._selected(self.priority_list, service.list_priorities()),
            "Excluir prioridade",
            "As tarefas dela continuam existindo, sem prioridade.",
            service.delete_priority,
        )

    def _delete(self, item, title: str, message: str, callback) -> None:
        if not item:
            return

        def run() -> None:
            try:
                callback(item.id)
            except TaskfyError as exc:
                toast(self, str(exc))
            self._lists_changed()

        confirm(self, title, f"{item.name}\n\n{message}", "Excluir", run)

    def _save_category_order(self) -> None:
        self.services.category_service.reorder(_ids(self.category_list))
        self.data_changed.emit()

    def _save_priority_order(self) -> None:
        self.services.priority_service.reorder(_ids(self.priority_list))
        self.data_changed.emit()


def _ids(widget: QListWidget) -> list[int]:
    return [widget.item(index).data(Qt.ItemDataRole.UserRole) for index in range(widget.count())]


def _swatch(color: str) -> QIcon:
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(color))
    return QIcon(pixmap)


def _theme_swatch(preference: str) -> QIcon:
    """The background, surface, accent and text of a theme, side by side."""
    pixmap = QPixmap(80, 36)
    painter = QPainter(pixmap)
    tokens = palette_for(preference).tokens()
    for index, role in enumerate(("bg", "surface_3", "primary", "text")):
        painter.fillRect(index * 20, 0, 20, 36, QColor(tokens[role]))
    painter.end()
    return QIcon(pixmap)
