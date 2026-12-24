from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import QSignalBlocker, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import format_day, local_now, local_today
from taskfy.integrations.agents.tools_google import FREE_SETTING
from taskfy.integrations.google.calendar_service import Event, period
from taskfy.integrations.google.gmail_service import Mail
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    last_line,
    page_layout,
    refills,
    row,
    run_busy,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.utils.file_picker import pick_google_oauth_client
from taskfy.ui.utils.worker import run_in_background

DAYS = 7
WHOLE = 0  # The length that stands for the whole day.
CONSOLE = "https://console.cloud.google.com"
APIS = f"{CONSOLE}/flows/enableapi?apiid=calendar-json.googleapis.com,gmail.googleapis.com"
DRIVE_API = f"{CONSOLE}/flows/enableapi?apiid=drive.googleapis.com"
STEPS = (
    ("1. Crie um projeto com o nome Taskfy", "É grátis e não pede cartão. Entre com a sua conta do Google.", f"{CONSOLE}/projectcreate"),
    ("2. Ative a agenda e o Gmail no projeto", "Confira se o projeto Taskfy está escolhido e confirme.", APIS),
    (
        "3. Em Google Auth Platform, comece a configuração",
        "Nome Taskfy e o seu e-mail. Em público (Audience), escolha Personal: só a sua conta entra. Se essa opção não "
        "aparecer, escolha External e depois Publish app, ou o acesso vence a cada 7 dias.",
        f"{CONSOLE}/auth/overview",
    ),
    (
        "4. Em Clients, crie um cliente do tipo App para computador e baixe o JSON",
        "O Google só entrega esse arquivo na hora em que cria o cliente. Não o mostre a ninguém.",
        f"{CONSOLE}/auth/clients",
    ),
)  # fmt: skip
PARTS = (
    ("calendar", "Agenda", "Ver, criar e mudar eventos da sua agenda principal. O Taskfy não apaga eventos nem convida pessoas."),
    ("mail", "E-mails importantes", "Ver só quem mandou e o assunto. O Taskfy não lê o texto, não envia e não apaga e-mails."),
    ("drive", "Cópias no Google Drive", "Guardar as cópias de segurança que você mandar. O Taskfy só vê os arquivos que ele criou."),
)
LENGTHS = (("30 minutos", 30), ("1 hora", 60), ("1 hora e meia", 90), ("2 horas", 120), ("3 horas", 180), ("O dia todo", WHOLE))


def hours(event: Event, day: date) -> str:
    """The time of an event as seen from one day."""
    if event.all_day:
        return "Dia todo"
    starts, ends = event.start.date() == day, event.end.date() == day
    if starts and ends:
        return f"{event.start:%H:%M} às {event.end:%H:%M}"
    return f"Desde {event.start:%H:%M}" if starts else f"Até {event.end:%H:%M}" if ends else "Dia todo"


def event_from(values: dict, before: Event | None = None) -> dict[str, str]:
    """What the calendar service receives from the form. Raises when the title or the time is not good."""
    if not values["title"].strip():
        raise TaskfyError("Escreva um título.")
    day = date.fromisoformat(values["day"])
    if values["length"] == WHOLE:
        days = (before.end.date() - before.start.date()).days if before and before.all_day else 1
        start, end = day.isoformat(), (day + timedelta(days=days - 1)).isoformat()
    else:
        begins = datetime.combine(day, values["hour"]).astimezone()
        start, end = begins.isoformat(), (begins + timedelta(minutes=values["length"])).isoformat()
    period(start, end)
    return {"title": values["title"], "start": start, "end": end, "place": values["place"], "notes": values["notes"]}


def _browse(address: str) -> None:
    if address.startswith("https://"):
        QDesktopServices.openUrl(QUrl(address))


class GooglePage(QWidget):
    """The person's Google calendar and important mail, and the permission for both."""

    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.auth, self.calendar, self.gmail = services.google_auth, services.google_calendar, services.gmail
        self.view = "day"
        self._request = 0
        self._connecting = self._cancelled = False
        self.tabs = tab_bar((("day", "Próximos dias", "calendar"), ("access", "Conexão", "google")), self.set_view)
        self.reload_button = button("", self.load, "restore", tooltip="Atualizar")
        self.new_button = button("Novo evento", self.ask_event, "plus", primary=True)
        root = page_layout(self, "Agenda e e-mails", *self.tabs.values(), self.reload_button, self.new_button)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_day())
        self.stack.addWidget(self._build_access())
        root.addWidget(self.stack, 1)

    def refresh(self) -> None:
        connected = self.auth.is_connected()
        for tab in self.tabs.values():
            tab.setVisible(connected)
        self._show_access()
        self.set_view(self.view if connected else "access")

    def set_view(self, view: str) -> None:
        connected = self.auth.is_connected()
        if connected:
            self.view = view
        check_tab(self.tabs, view)
        self.stack.setCurrentIndex(0 if view == "day" else 1)
        self.reload_button.setVisible(view == "day")
        self.new_button.setVisible(view == "day" and self.auth.can("calendar"))
        if view == "day":
            self.load()

    # The next days

    def _build_day(self) -> QWidget:
        view = QWidget()
        layout = QHBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        self.agenda_card, agenda = card("Compromissos")
        self.agenda_status = label("")
        area, self.agenda_list = scroll_column()
        agenda.addWidget(self.agenda_status)
        agenda.addWidget(area, 1)
        self.mail_card, mail = card("E-mails importantes sem ler")
        self.mail_status = label("")
        area, self.mail_list = scroll_column()
        mail.addWidget(self.mail_status)
        mail.addWidget(area, 1)
        layout.addWidget(self.agenda_card, 3)
        layout.addWidget(self.mail_card, 2)
        return view

    def load(self) -> None:
        self._request += 1
        request, today = self._request, local_today()
        for part, frame, status, look, show in (
            ("calendar", self.agenda_card, self.agenda_status, lambda: self.calendar.events(today, DAYS), self._show_events),
            ("mail", self.mail_card, self.mail_status, self.gmail.important, self._show_mail),
        ):
            frame.setVisible(self.auth.can(part))
            if not self.auth.can(part):
                continue
            self._say(status, "Vendo…")

            def done(found: list, show=show) -> None:
                if request == self._request:
                    show(found)

            def failed(error: str, status=status) -> None:
                if request == self._request:
                    self._say(status, last_line(error, "O Google não respondeu."))
                    if not self.auth.is_connected():
                        self.refresh()
                        self._say(self.connect_status, last_line(error, "Conecte de novo."))

            run_in_background(self, look, done, failed)

    @staticmethod
    def _say(status: QWidget, text: str) -> None:
        status.setText(text)
        status.setVisible(bool(text))

    @refills(lambda self: self.agenda_list)
    def _show_events(self, events: list[Event]) -> None:
        clear_layout(self.agenda_list)
        self._say(self.agenda_status, "" if events else "Nenhum compromisso nos próximos sete dias.")
        now = local_now()
        for ahead in range(DAYS):
            day = now.date() + timedelta(days=ahead)
            found = [event for event in events if event.on(day)]
            if not found:
                continue
            title = label(f"{format_day(day).capitalize()}, {day:%d/%m}", "TaskTitle", wrap=False)
            title.setContentsMargins(0, 8 if self.agenda_list.count() else 0, 0, 0)
            self.agenda_list.addWidget(title)
            for event in found:
                self.agenda_list.addLayout(self._event_row(event, day, now))
        self.agenda_list.addStretch(1)

    def _event_row(self, event: Event, day: date, now: datetime) -> QHBoxLayout:
        time = label(hours(event, day), wrap=False)
        time.setFixedWidth(96)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(ElidedLabel(event.title, "Muted" if event.end <= now else ""))
        if event.place:
            texts.addWidget(ElidedLabel(event.place, "Muted"))
        line = row(
            time,
            texts,
            button("", lambda: self.ask_event(event), "edit", tooltip=f"Mudar {event.title}"),
            button("", lambda: _browse(event.link), "right", tooltip=f"Abrir {event.title} no Google"),
        )
        line.setStretch(1, 1)
        line.setAlignment(time, Qt.AlignmentFlag.AlignVCenter)
        return line

    @refills(lambda self: self.mail_list)
    def _show_mail(self, found: list[Mail]) -> None:
        clear_layout(self.mail_list)
        self._say(self.mail_status, "" if found else "Nenhum nos últimos três dias.")
        for mail in found:
            texts = QVBoxLayout()
            texts.setSpacing(0)
            texts.addWidget(ElidedLabel(mail.subject, ""))
            texts.addWidget(ElidedLabel(f"{mail.sender}, {format_day(mail.when.date())} às {mail.when:%H:%M}", "Muted"))
            line = row(texts, button("", lambda link=mail.link: _browse(link), "right", tooltip=f"Abrir no Gmail: {mail.subject}"))
            line.setStretch(0, 1)
            self.mail_list.addLayout(line)
        self.mail_list.addStretch(1)

    # Creating and changing

    def ask_event(self, event: Event | None = None, typed: dict | None = None, problem: str = "") -> None:
        soon = local_now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        length, lengths = 60, list(LENGTHS)
        if event:
            length = WHOLE if event.all_day else round((event.end - event.start).total_seconds() / 60)
            if length not in dict(LENGTHS).values():
                lengths.insert(0, ("Como está agora", length))
        start = event.start if event else soon
        values = typed or {
            "title": event.title if event else "",
            "day": start.date().isoformat(),
            "hour": (soon if event and event.all_day else start).time(),
            "length": length,
            "place": event.place if event else "",
            "notes": event.notes if event else "",
        }

        def save(new: dict) -> None:
            ready = event_from(new, event)
            if event and new["notes"] == event.notes:
                ready["notes"] = None  # What came may be cut, so it only goes back when it was changed.
            if event and new["place"] == event.place:
                ready["place"] = None
            if event and all(new[key] == values[key] for key in ("day", "hour", "length")):
                ready["start"] = ready["end"] = ""

            def failed(error: str) -> None:
                loading.close()
                self.ask_event(event, new, last_line(error, "O Google não guardou o evento."))

            def done(saved: Event) -> None:
                loading.close()
                toast(self, f"{'Evento mudado' if event else 'Evento criado'}: {saved.title}")
                self.load()
                self.data_changed.emit()

            loading = self.window().show_loading("Guardando na agenda...")
            work = (lambda: self.calendar.change(event.id, **ready)) if event else (lambda: self.calendar.create(**ready))
            run_in_background(self, work, done, failed)

        form = open_form(
            self,
            "Mudar evento" if event else "Novo evento",
            [
                Field("title", "Título", values["title"], hint="Como Consulta no dentista"),
                Field("day", "Dia", values["day"], "date"),
                Field("hour", "Começa às", values["hour"], "time"),
                Field("length", "Duração", values["length"], "choice", options=tuple(lengths)),
                Field("place", "Local", values["place"], limit=500),
                Field("notes", "Detalhes", values["notes"], "text"),
            ],
            save,
            "Salvar" if event else "Criar",
        )
        hour, choice = form.inputs["hour"], form.inputs["length"]
        choice.currentIndexChanged.connect(lambda _index: hour.setEnabled(choice.currentData() != WHOLE))
        hour.setEnabled(choice.currentData() != WHOLE)
        if problem:
            form.notice.show_message(problem, timeout_ms=0)
        elif event and event.repeats:
            form.notice.show_message("Este evento se repete. A mudança vale só para este dia.", timeout_ms=0)

    # Permission

    def _build_access(self) -> QWidget:
        area, column = scroll_column()
        column.setSpacing(12)
        self.account = label("", "TaskTitle")
        self.leave_button = button("Desconectar", self.confirm_leave)
        account = row(self.account, self.leave_button)
        account.setStretch(0, 1)
        self.free = QCheckBox("Criar e mudar eventos sem perguntar")
        self.free.clicked.connect(lambda on: self.services.settings_service.set_bool(FREE_SETTING, on))
        self.account_card, _layout = card(
            "",
            account,
            self.free,
            label("Vale para a assistente deste computador. Desligado, ela mostra o evento e espera o seu sim."),
        )
        column.addWidget(self.account_card)

        self.steps_card, steps = card("Cadastro no Google, uma vez só")
        for title, detail, address in STEPS:
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(label(title, "TaskTitle"))
            texts.addWidget(label(detail))
            open_site = button("Abrir", lambda url=address: _browse(url), "right")
            open_site.setAccessibleName(f"Abrir o site do passo {title[0]}")
            line = row(texts, open_site, spacing=16)
            line.setStretch(0, 1)
            steps.addLayout(line)
        self.client_status = label("")
        self.file_button = button("Escolher o arquivo JSON", self.choose_client, "upload")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("5. Escolha aqui o arquivo que você baixou", "TaskTitle"))
        texts.addWidget(self.client_status)
        line = row(texts, self.file_button, spacing=16)
        line.setStretch(0, 1)
        steps.addLayout(line)
        column.addWidget(self.steps_card)

        self.parts_card, parts = card("O que conectar")
        self.parts = {}
        for key, name, detail in PARTS:
            choice = self.parts[key] = QCheckBox(name)
            choice.setChecked(key != "drive")
            choice.setAccessibleDescription(detail)
            choice.clicked.connect(lambda _on: self._show_connect())
            text = label(detail)
            text.setContentsMargins(26, 0, 0, 0)
            both = QVBoxLayout()
            both.setSpacing(0)
            both.addWidget(choice)
            both.addWidget(text)
            parts.addLayout(both)
        self.drive_api = button("Ativar o Drive no projeto", lambda: _browse(DRIVE_API), "right")
        self.connect_button = button("Conectar", self.toggle_connect, "check", primary=True)
        parts.addLayout(row(self.connect_button, self.drive_api, 1))
        self.connect_status = label("")
        self.connect_status.hide()
        parts.addWidget(self.connect_status)
        column.addWidget(self.parts_card)
        column.addStretch(1)
        return area

    def _show_access(self) -> None:
        connected = self.auth.is_connected()
        self.account_card.setVisible(connected)
        hidden = self.services.profile_service.get_profile().privacy_mode
        email = "" if hidden else self.auth.connected_email()
        self.account.setText(f"Conectado a {email}" if email else "Conectado")
        self.free.setVisible(self.auth.can("calendar"))
        with QSignalBlocker(self.free):
            self.free.setChecked(self.services.settings_service.get_bool(FREE_SETTING))
        self.steps_card.setVisible(not connected)
        ready = self.auth.has_client_secret()
        self.client_status.setText("Arquivo guardado neste computador." if ready else "O Taskfy guarda uma cópia, fora dos backups.")
        self.file_button.setText("Trocar o arquivo JSON" if ready else "Escolher o arquivo JSON")
        if connected and not self._connecting:
            for key, choice in self.parts.items():
                choice.setChecked(self.auth.can(key))
        self._show_connect()

    def _show_connect(self) -> None:
        chosen = [key for key, choice in self.parts.items() if choice.isChecked()]
        text = "Cancelar" if self._connecting else "Conectar de novo" if self.auth.is_connected() else "Conectar"
        self.connect_button.setText(text)
        self.connect_button.setEnabled(self._connecting or bool(chosen and self.auth.has_client_secret()))
        self.drive_api.setVisible("drive" in chosen)

    def choose_client(self) -> None:
        if not (path := pick_google_oauth_client(self)):
            return
        try:
            self.auth.configure_client_secret(path)
        except TaskfyError as exc:
            self.client_status.setText(str(exc))
            return
        self._show_access()
        self.connect_button.setFocus()

    def toggle_connect(self) -> None:
        if self._connecting:
            self._cancelled = True
            return
        chosen = [key for key, choice in self.parts.items() if choice.isChecked()]
        self._connecting, self._cancelled = True, False
        self._say(
            self.connect_status, "Escolha a sua conta na página que abriu no navegador, marque todas as caixas e continue."
        )
        self._show_connect()

        def finish(message: str) -> None:
            self._connecting = False
            self._say(self.connect_status, message)
            self.refresh()

        def done(allowed: list[str]) -> None:
            missing = [name for key, name, _detail in PARTS if key in chosen and key not in allowed]
            finish(f"Ficou de fora: {', '.join(missing)}. Conecte de novo e marque todas as caixas." if missing else "")
            if not missing:
                toast(self, "Google conectado.")
                self.set_view("day" if {"calendar", "mail"} & set(allowed) else "access")
            self.data_changed.emit()

        run_in_background(
            self,
            lambda: self.auth.connect(chosen, lambda: self._cancelled),
            done,
            lambda error: finish(last_line(error, "A conexão não foi concluída.")),
        )

    def confirm_leave(self) -> None:
        def leave() -> None:
            run_busy(self, "Desconectando...", self.auth.disconnect, lambda _nothing: left())

        def left() -> None:
            self.refresh()
            self.data_changed.emit()

        confirm(
            self,
            "Desconectar o Google?",
            "O Taskfy apaga o acesso guardado neste computador. O celular continua conectado. Para tirar o acesso de "
            "todos, remova o Taskfy em Segurança, na página da sua conta do Google.",
            "Desconectar",
            leave,
        )
