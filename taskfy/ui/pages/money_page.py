from __future__ import annotations

from datetime import date

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QProgressBar, QWidget

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.models.entities import MoneyBill, MoneyEntry, MoneyGoal, MoneySaving
from taskfy.core.services.money_service import (
    APART,
    GOALS,
    MOST_TIMES,
    REPEATS,
    Imported,
    Progress,
    categories,
    goal_text,
    money_text,
    plan_text,
)
from taskfy.core.statement import (
    LARGEST_FILE,
    LONGEST_TITLE,
    Statement,
    parse_cents,
    parse_day,
    read_statement,
)
from taskfy.core.time_utils import format_day, local_today
from taskfy.ui.components.chart_widgets import BarList, DayBars
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, FormDialog, open_form
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    page_layout,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.pages.worth_panel import ALREADY, WorthPanel, line_row, month_text, saving_text
from taskfy.ui.utils.file_picker import pick_files
from taskfy.ui.utils.outside import plain_tip

MONTHS = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro",
    "Dezembro",
)  # fmt: skip
SHOWN = 40
IDLE = 5 * 60 * 1000  # Without a touch for this long, a password closes the page again.
TOUCHES = (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel)
LAST_SAVINGS = 3
NOT_SAID = 0  # Where the money of a goal is.
GUESS = ""
STATEMENTS = {".ofx", ".csv", ".txt"}


class MoneyPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.money = services.money_service
        self.lock = services.money_lock
        self.code_form: FormDialog | None = None
        self.worth = WorthPanel(self)
        self.opened: set[int] = set()  # Goals that show all of their history.
        self.view = "month"
        self.month = ""  # Empty is the current one, also after midnight.
        self.shown = SHOWN
        self.tabs = tab_bar(
            [
                ("month", "Mês", "calendar"), ("bills", "Contas", "notification"), ("goals", "Metas", "star"),
                ("worth", "Patrimônio", "wallet"),
            ],
            self.open_view,
        )
        self.lock_button = button("", self.set_lock, "lock", tooltip="Bloqueio com senha")
        root = page_layout(self, "Finanças", *self.tabs.values(), self.lock_button)
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.setInterval(IDLE)
        self.idle.timeout.connect(self.close_again)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar neste mês")
        self.search.setAccessibleName("Buscar lançamentos deste mês")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(200)
        self.search.textChanged.connect(self._search_changed)
        self.before = button("", lambda: self.move_month(-1), "left", tooltip="Mês anterior")
        self.after = button("", lambda: self.move_month(1), "right", tooltip="Mês seguinte")
        self.month_label = label("", "SectionTitle", wrap=False)
        self.month_label.setMinimumWidth(130)
        self.month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.month_bar = QWidget()
        bar = QHBoxLayout(self.month_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addLayout(
            row(
                self.before, self.month_label, self.after, self.search, 1,
                button("Importar extrato", self.import_statement, "upload"),
                button("Lançar", self.edit_entry, "plus", primary=True),
            )
        )  # fmt: skip
        root.addWidget(self.month_bar)
        self.typed = QLineEdit()
        self.typed.setPlaceholderText("Lançar rápido: almoço 25,90 ontem")
        self.typed.setAccessibleName("Lançar rápido, com o que foi, quanto e, se quiser, o dia")
        self.typed.setMaxLength(LONGEST_TITLE)
        self.typed.returnPressed.connect(self.save_typed)
        root.addWidget(self.typed)
        self.scroll, self.content = scroll_column()
        self.content.setSpacing(12)
        root.addWidget(self.scroll, 1)

    def open_view(self, view: str) -> None:
        self.view = view
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh()

    def refresh(self) -> None:
        check_tab(self.tabs, self.view)
        shown = self.lock.is_open()
        for item in (*self.tabs.values(), self.lock_button):
            item.setVisible(shown)
        self.month_bar.setVisible(shown and self.view == "month")
        self.typed.setVisible(shown and self.view == "month")
        self._watch(shown and self.lock.on())
        place = self.scroll.verticalScrollBar().value()
        clear_layout(self.content)
        if not shown:
            self._draw_locked()
            return
        {
            "month": self._draw_month, "bills": self._draw_bills, "goals": self._draw_goals, "worth": self.worth.draw,
        }[self.view]()  # fmt: skip
        self.content.addStretch(1)
        QTimer.singleShot(0, self, lambda: self.scroll.verticalScrollBar().setValue(place))

    # The password

    def _watch(self, on: bool) -> None:
        """Count the time without a touch, only while there is something open to close."""
        if on == self.idle.isActive():
            return
        app = QApplication.instance()
        if on:
            app.installEventFilter(self)
            self.idle.start()
        else:
            app.removeEventFilter(self)
            self.idle.stop()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in TOUCHES:
            self.idle.start()
        return super().eventFilter(watched, event)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self.idle.isActive():
            self.close_again()

    def close_again(self) -> None:
        self.lock.close()
        self.search.clear()
        self.typed.clear()
        for overlay in self.window().findChildren(ModalOverlay):  # A form shows amounts too.
            if isinstance(overlay.content, FormDialog | ConfirmDialog) and overlay.content is not self.code_form:
                overlay.close()
        self.refresh()

    def _draw_locked(self) -> None:
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Senha")
        self.password.setAccessibleName("Senha de Finanças")
        self.password.setMaximumWidth(320)
        self.password.returnPressed.connect(self.unlock)
        buttons = row(
            button("Abrir", self.unlock, "check", primary=True), button("Esqueci a senha", self.recover), 1
        )
        text = label("Digite a senha que você criou. Ela fecha de novo ao sair daqui ou depois de 5 minutos parado.")
        self.content.addWidget(card("Finanças está bloqueada", text, self.password, buttons)[0])
        self.content.addStretch(1)
        QTimer.singleShot(0, self.password, self.password.setFocus)

    def unlock(self) -> None:
        try:
            self.lock.open(self.password.text())
        except TaskfyError as exc:
            self.password.clear()
            toast(self, str(exc))
            return
        self.refresh()

    def recover(self) -> None:
        def save(values: dict) -> None:
            self.lock.recover(values["code"])
            self.saved()
            toast(self, "Bloqueio desligado. Se quiser, crie outra senha no cadeado.")

        note = "Digite o código que apareceu quando você criou a senha. Ele desliga o bloqueio, e nada se apaga."
        fields = [Field("about", "", note, "note"), Field("code", "Código de recuperação", limit=40)]
        open_form(self, "Esqueci a senha", fields, save, "Desligar o bloqueio")

    def set_lock(self) -> None:
        if self.lock.on():
            self._change_lock()
            return

        def save(values: dict) -> None:
            self._show_code(self.lock.turn_on(values["password"], values["again"]))

        note = (
            "Com senha, só você abre Finanças, aqui e nos seus outros aparelhos. "
            "A Irmã Olho deixa de ver e de lançar, e o resumo do dia não diz o nome das contas."
        )
        fields = [
            Field("about", "", note, "note"),
            Field("password", "Senha nova", "", "secret", 64),
            Field("again", "Repita a senha", "", "secret", 64),
        ]
        open_form(self, "Bloquear Finanças", fields, save, "Ligar bloqueio")

    def _change_lock(self) -> None:
        def save(values: dict) -> None:
            if values["what"] == "off":
                self.lock.turn_off(values["current"])
                self.saved()
                toast(self, "Bloqueio desligado.")
            else:
                self._show_code(self.lock.change(values["current"], values["password"], values["again"]))

        choices = (("Trocar a senha", "change"), ("Desligar o bloqueio", "off"))
        fields = [
            Field("what", "O que fazer", "change", "choice", options=choices),
            Field("current", "Senha atual", "", "secret", 64),
            Field("password", "Senha nova", "", "secret", 64, "Só para trocar"),
            Field("again", "Repita a senha nova", "", "secret", 64, "Só para trocar"),
        ]
        open_form(self, "Bloqueio de Finanças", fields, save)

    def _show_code(self, code: str) -> None:
        self.saved()
        note = (
            "Anote fora do Taskfy: é o único jeito de abrir Finanças se você esquecer a senha. "
            "Ele não aparece outra vez."
        )
        fields = [Field("about", "", note, "note"), Field("code", "Código de recuperação", code)]

        def show() -> None:
            form = open_form(self, "Guarde este código", fields, lambda _values: None, "Já guardei")
            form.inputs["code"].setReadOnly(True)
            self.code_form = form  # It is shown only once, and the person may have gone to write it down.

        QTimer.singleShot(0, self, show)  # After the form of the password closes.

    def saved(self) -> None:
        self.refresh()
        self.data_changed.emit()

    def change(self, action, *values) -> None:
        try:
            action(*values)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.saved()

    def empty(self, title: str, text: str, action_text: str, action) -> None:
        empty = EmptyState(title, text, action_text)
        empty.action_requested.connect(action)
        self.content.addWidget(empty)

    # Month

    def _month(self) -> str:
        return self.month or local_today().isoformat()[:7]

    def move_month(self, step: int) -> None:
        year, month = map(int, self._month().split("-"))
        year, month = divmod(year * 12 + month - 1 + step, 12)
        chosen = f"{year:04d}-{month + 1:02d}"
        self.month = "" if chosen == local_today().isoformat()[:7] else chosen
        self.shown = SHOWN
        self.refresh()

    def _search_changed(self) -> None:
        self.shown = SHOWN
        self.refresh()

    def _draw_month(self) -> None:
        month = self._month()
        year, number = map(int, month.split("-"))
        self.month_label.setText(f"{MONTHS[number - 1]} {year}")
        if not self.money.entries():
            self.empty(
                "Comece pelo que você gastou hoje",
                "Lance à mão, ou baixe o extrato no site do banco, em OFX ou CSV, e importe aqui. "
                "Tudo fica nos seus aparelhos: o Taskfy não pede a senha nem fala com o banco.",
                "Importar extrato",
                self.import_statement,
            )
            return
        total, current = self.money.month(month), month == local_today().isoformat()[:7]
        if current:
            self.content.addWidget(self._plan_card())
        cards = [
            StatCard("Entrou", money_text(total.entered)),
            StatCard("Saiu", money_text(total.spent)),
            StatCard("Diferença", money_text(total.entered - total.spent), "Entrou menos saiu"),
        ]
        self.content.addLayout(_even(cards))
        if total.categories:
            limits = {item.goal.category: item.goal.cents for item in self.money.goals() if item.goal.kind == "limit"}
            bars = BarList("Gastos do mês por categoria")
            bars.set_rows([
                (name, cents, money_text(cents) + (f" de {money_text(limits[name])}" if current and name in limits else ""))
                for name, cents in total.categories
            ])  # fmt: skip
            self.content.addWidget(card("Para onde foi", bars)[0])
        compared, history = self.money.compared(month), self.money.history(month)
        if compared or len(history) > 1:
            frame, layout = card("Nos últimos meses")
            if compared:
                layout.addWidget(label(compared, ""))
            if len(history) > 1:
                chart = DayBars("Gastos de cada mês")
                chart.set_rows([(month_text(name), cents, money_text(cents)) for name, cents in history])
                layout.addWidget(chart)
            self.content.addWidget(frame)
        found = self.money.entries(month, self.search.text())
        frame, layout = card("Lançamentos")
        for item in found[: self.shown]:
            layout.addLayout(self._entry_row(item))
        if not found:
            layout.addWidget(label("Nada encontrado neste mês." if self.search.text() else "Nada lançado neste mês."))
        if len(found) > self.shown:
            layout.addWidget(button(f"Mostrar mais ({len(found) - self.shown})", self._more))
        self.content.addWidget(frame)

    def _plan_card(self) -> QWidget:
        title, amount, details = plan_text(self.money.plan())
        frame, layout = card()
        if title:
            layout.addWidget(label(title, "StatTitle", wrap=False))
            layout.addWidget(ElidedLabel(amount, "StatValue"))
        if details:
            layout.addWidget(label(details))
        for text in self.money.limit_warnings():
            layout.addWidget(label(text, ""))
        return frame

    def save_typed(self) -> None:
        if not self.typed.text().strip():
            return
        try:
            entry = self.money.save_typed(self.typed.text())
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.typed.clear()
        self.month = "" if entry.day[:7] == local_today().isoformat()[:7] else entry.day[:7]
        self.saved()
        day = format_day(date.fromisoformat(entry.day))
        toast(self, f"Lançado: {entry.title}, {money_text(entry.cents, plus=True)}, {entry.category}, {day}.")

    def _more(self) -> None:
        self.shown += 100
        self.refresh()

    def _entry_row(self, item: MoneyEntry):
        day = label(f"{item.day[8:]}/{item.day[5:7]}", wrap=False)
        day.setFixedWidth(44)
        title = ElidedLabel(item.title, "")
        title.setToolTip(plain_tip(item.title))
        found = row(day)
        found.addWidget(title, 1)
        for widget in (
            label(item.category, wrap=False),
            label(money_text(item.cents, plus=True), "", wrap=False),
            button("", lambda: self.edit_entry(item), "edit", tooltip=f"Editar {item.title}"),
            button("", lambda: self.remove_entry(item), "delete", tooltip=f"Apagar {item.title}"),
        ):
            found.addWidget(widget)
        return found

    def edit_entry(self, item: MoneyEntry | None = None) -> None:
        def save(values: dict) -> None:
            cents = abs(parse_cents(values["amount"]))
            sign = -1 if values["kind"] == "out" else 1
            self.money.save_entry(values["title"], sign * cents, values["day"], values["category"], item and item.id)
            self.saved()

        guess = () if item else (("O Taskfy escolhe", GUESS),)
        open_form(
            self,
            "Editar lançamento" if item else "Novo lançamento",
            [
                Field("amount", "Valor", item.cents if item else 0, "money", hint="Ex.: R$ 25,90"),
                Field("title", "Descrição", item.title if item else "", limit=LONGEST_TITLE, hint="Ex.: Almoço"),
                Field(
                    "kind", "Tipo", "in" if item and item.cents > 0 else "out", "choice",
                    options=(("Gasto", "out"), ("Entrada", "in")),
                ),
                _category_field(item.category if item else GUESS, *guess),
                Field("day", "Dia", item.day if item else local_today().isoformat(), "date"),
            ],
            save,
        )  # fmt: skip

    def remove_entry(self, item: MoneyEntry) -> None:
        text = "Ele não volta quando você importar o mesmo extrato." if item.bank else "Ele também sai dos outros aparelhos."
        confirm(
            self, f"Apagar {item.title}?", text, "Apagar", lambda: self.change(self.money.remove_entry, item.id)
        )  # fmt: skip

    def import_statement(self) -> None:
        for path in pick_files(self, "Extrato do banco", STATEMENTS, several=False):
            try:
                if path.stat().st_size > LARGEST_FILE:
                    raise ValidationError("Este arquivo é grande demais para um extrato.")
                self.review(read_statement(path.read_bytes()))
            except TaskfyError as exc:
                toast(self, str(exc))
            except OSError:
                toast(self, "Não consegui abrir este arquivo.")

    def review(self, found: Statement) -> None:
        """Show what the file has before anything is saved."""
        days = sorted(line.day for line in found.lines)
        first, last = (f"{day[8:]}/{day[5:7]}/{day[:4]}" for day in (days[0], days[-1]))
        sample = found.lines[0]
        note = (
            f"{len(found.lines)} {'lançamento' if len(found.lines) == 1 else 'lançamentos'}, de {first} a {last}. "
            f"O primeiro é {sample.title}, com valor {money_text(sample.cents)} no arquivo. O que já está aqui não se repete."
        )
        if found.card:
            note += (
                f" É uma fatura de cartão: para não contar duas vezes, ponha o pagamento dela na categoria {APART}."
            )

        def save(values: dict) -> None:
            result = self.money.import_lines(found.lines, values["invert"])
            if result.added:
                self.month = "" if last[3:] == f"{local_today():%m/%Y}" else days[-1][:7]
            self.saved()
            toast(self, imported_text(result))

        choices = (("Negativos, com o sinal de menos", False), ("Positivos, como em algumas faturas", True))
        open_form(
            self,
            "Importar extrato",
            [
                Field("about", "", note, "note"),
                Field("invert", "Gastos no arquivo", found.inverted, "choice", options=choices),
            ],
            save,
            "Importar",
        )

    # Bills

    def _draw_bills(self) -> None:
        bills = self.money.bills()
        if not bills:
            self.empty(
                "Nenhuma conta a vencer",
                "Anote as contas do mês e as parcelas. Elas aparecem no resumo do dia quando estiver perto de vencer.",
                "Nova conta",
                self.edit_bill,
            )
            return
        total, _unknown = self.money.to_pay()
        text = f"A pagar até o fim do mês: {money_text(total)}" if total else ""
        self.content.addLayout(
            row(label(text, wrap=False), 1, button("Nova conta", self.edit_bill, "plus", primary=True))
        )
        frame, layout = card()
        for bill in bills:
            layout.addLayout(self._bill_row(bill))
        self.content.addWidget(frame)

    def _bill_row(self, bill: MoneyBill):
        due, today = date.fromisoformat(bill.due), local_today()
        when = f"Atrasada, venceu {format_day(due)}" if due < today else f"Vence {format_day(due)}"
        facts = [when, REPEATS[bill.repeats].lower() if bill.repeats else "", f"faltam {bill.times}" if bill.times else ""]
        title = ElidedLabel(bill.title, "SectionTitle")
        title.setToolTip(plain_tip(bill.title))
        found = row()
        found.addWidget(title, 1)
        for widget in (
            label(", ".join(fact for fact in facts if fact), "" if due <= today else "Muted", wrap=False),
            label(money_text(bill.cents) if bill.cents else "Valor muda", "", wrap=False),
            button("Paguei", lambda: self.pay(bill), "check"),
            button("", lambda: self.edit_bill(bill), "edit", tooltip=f"Editar {bill.title}"),
            button("", lambda: self.remove_bill(bill), "delete", tooltip=f"Apagar {bill.title}"),
        ):
            found.addWidget(widget)
        return found

    def edit_bill(self, bill: MoneyBill | None = None) -> None:
        def save(values: dict) -> None:
            cents = abs(parse_cents(values["amount"])) if values["amount"].strip() else 0
            self.money.save_bill(
                values["title"], cents, values["due"], values["repeats"], values["times"], values["category"],
                bill and bill.id,
            )  # fmt: skip
            self.saved()

        guess = () if bill else (("O Taskfy escolhe", GUESS),)
        open_form(
            self,
            "Editar conta" if bill else "Nova conta",
            [
                Field("title", "Nome", bill.title if bill else "", limit=LONGEST_TITLE, hint="Ex.: Internet"),
                Field("amount", "Valor", bill.cents if bill else 0, "money", hint="Vazio, se muda todo mês"),
                Field("due", "Vencimento", bill.due if bill else local_today().isoformat(), "date"),
                Field(
                    "repeats", "Repete", bill.repeats if bill else "month", "choice",
                    options=tuple((text, key) for key, text in REPEATS.items()),
                ),
                Field(
                    "times", "Parcelas que faltam", bill.times if bill else 0, "number", MOST_TIMES,
                    "Use 0 quando a conta não tem fim",
                ),
                _category_field(bill.category if bill else GUESS, *guess),
            ],
            save,
        )  # fmt: skip

    def pay(self, bill: MoneyBill) -> None:
        def save(values: dict) -> None:
            known = self.money.pay_bill(bill.id, abs(parse_cents(values["amount"])), values["day"])
            self.saved()
            toast(self, "Conta paga. O pagamento já estava no extrato." if known else "Conta paga e lançada no mês.")

        open_form(
            self,
            f"Paguei {bill.title}",
            [
                Field("about", "", "Só anota o pagamento que você já fez. O Taskfy não move dinheiro.", "note"),
                Field("amount", "Valor pago", bill.cents, "money", hint="Ex.: R$ 99,90"),
                Field("day", "Dia", local_today().isoformat(), "date"),
            ],
            save,
        )

    def remove_bill(self, bill: MoneyBill) -> None:
        confirm(
            self,
            f"Apagar {bill.title}?",
            "O que já foi pago continua nos lançamentos.",
            "Apagar",
            lambda: self.change(self.money.remove_bill, bill.id),
        )

    # Goals

    def _draw_goals(self) -> None:
        goals = self.money.goals()
        if not goals:
            self.empty(
                "Nenhuma meta ainda",
                "Junte para algo que você quer, ou defina o máximo que pretende gastar por mês em uma categoria.",
                "Nova meta",
                self.edit_goal,
            )
            return
        self.content.addLayout(row(1, button("Nova meta", self.edit_goal, "plus", primary=True)))
        for item in goals:
            self.content.addWidget(self._goal_card(item))

    def _goal_card(self, item: Progress) -> QWidget:
        goal, share = item.goal, round(item.cents * 100 / item.goal.cents)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(max(0, min(100, share)))
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        bar.setAccessibleName(f"{goal.name}: {share}%")
        title = ElidedLabel(goal.name, "SectionTitle")
        top = row()
        top.addWidget(title, 1)
        if goal.kind == "save":
            top.addWidget(button("Guardar", lambda: self.put(goal), "plus"))
            taking = button("Retirar", lambda: self.put(goal, out=True), "minus")
            taking.setEnabled(item.cents > 0)
            top.addWidget(taking)
        top.addWidget(button("", lambda: self.edit_goal(goal), "edit", tooltip=f"Editar {goal.name}"))
        top.addWidget(button("", lambda: self.remove_goal(goal), "delete", tooltip=f"Apagar {goal.name}"))
        frame, layout = card("", top, bar, label(goal_text(item)))
        if goal.kind == "save":
            self._draw_savings(layout, goal)
        return frame

    def _draw_savings(self, layout, goal: MoneyGoal) -> None:
        found, places = self.money.savings(goal.id), {key: name for name, key in self.worth.places()}
        for item in found if goal.id in self.opened else found[:LAST_SAVINGS]:
            layout.addLayout(
                line_row(
                    item.day, saving_text(item, places), money_text(item.cents, plus=True),
                    button("", lambda item=item: self.put(goal, item), "edit", tooltip="Editar este lançamento"),
                    button("", lambda item=item: self.remove_saving(item), "delete", tooltip="Apagar este lançamento"),
                )
            )  # fmt: skip
        if len(found) > LAST_SAVINGS:
            text = "Mostrar menos" if goal.id in self.opened else f"Ver os {len(found)} lançamentos"
            layout.addLayout(row(button(text, lambda: self._toggle(goal.id)), 1))

    def _toggle(self, goal_id: int) -> None:
        self.opened ^= {goal_id}
        self.refresh()

    def remove_saving(self, item: MoneySaving) -> None:
        text = f"{money_text(item.cents)}{f', {item.note}' if item.note else ''}. O total da meta muda."
        confirm(
            self, "Apagar este lançamento?", text, "Apagar", lambda: self.change(self.money.remove_saving, item.id)
        )

    def edit_goal(self, goal: MoneyGoal | None = None) -> None:
        def save(values: dict) -> None:
            self.money.save_goal(
                goal.kind if goal else values["kind"], abs(parse_cents(values["amount"])), values.get("name", ""),
                values.get("category", ""), goal and goal.id, _deadline(values.get("due", "")),
            )  # fmt: skip
            self.saved()

        amount = Field("amount", "Valor", goal.cents if goal else 0, "money", hint="Ex.: R$ 1.500,00")
        name = Field("name", "Nome", goal.name if goal else "", limit=60, hint="Para juntar. Ex.: Viagem")
        limit = _category_field(goal.category if goal else "", ("Tudo o que gasto", ""), title="Categoria do limite")
        due = "/".join(reversed(goal.due.split("-"))) if goal else ""
        due = Field("due", "Prazo", due, limit=10, hint="Para juntar. Ex.: 30/06/2027, ou vazio")
        kind = Field("kind", "Tipo", "save", "choice", options=tuple((text, key) for key, text in GOALS.items()))
        fields = [kind, amount, name, due, limit] if not goal else [name, amount, due] if goal.kind == "save" else [amount, limit]
        open_form(self, "Editar meta" if goal else "Nova meta", fields, save)

    def put(self, goal: MoneyGoal, item: MoneySaving | None = None, out: bool = False) -> None:
        """Put money in a goal, or take it out. With `item`, change what was already written."""
        out = item.cents < 0 if item else out
        # The next one goes to the same place as the last.
        last = item or next(iter(self.money.savings(goal.id)), None)
        where = (last.place_id or (ALREADY if last.counted else NOT_SAID)) if last else NOT_SAID

        def save(values: dict) -> None:
            cents, chosen = abs(parse_cents(values["amount"])), values["place"]
            self.money.put_in_goal(
                goal.id, -cents if out else cents, values["note"], values["day"], chosen if chosen > 0 else None,
                chosen == ALREADY, item and item.id,
            )  # fmt: skip
            self.saved()

        hint = "Ex.: Reparo do banheiro" if out else "Ex.: Sobrou da compra do mês"
        nowhere = "Sem dizer onde"
        open_form(
            self,
            f"{'Retirar de' if out else 'Guardar em'} {goal.name}",
            [
                Field("amount", "Valor", item.cents if item else 0, "money", hint="Ex.: R$ 500,00"),
                Field("note", "Motivo" if out else "Descrição", item.note if item else "", limit=LONGEST_TITLE, hint=hint),
                Field("day", "Dia", item.day if item else local_today().isoformat(), "date"),
                Field(
                    "place", "De onde sai" if out else "Onde fica", where, "choice",
                    options=((nowhere, NOT_SAID), *self.worth.places(), ("Já está nos valores que anotei", ALREADY)),
                ),
            ],
            save,
        )  # fmt: skip

    def remove_goal(self, goal: MoneyGoal) -> None:
        confirm(
            self,
            f"Apagar {goal.name}?",
            "O histórico da meta some. O dinheiro que você disse onde está continua lá, no Patrimônio.",
            "Apagar",
            lambda: self.change(self.money.remove_goal, goal.id),
        )


def _category_field(value: str, *first: tuple[str, str], title: str = "Categoria") -> Field:
    return Field("category", title, value, "choice", options=(*first, *((name, name) for name in categories())))


def _even(widgets: list[QWidget]) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(12)
    for widget in widgets:
        layout.addWidget(widget, 1)
    return layout


def _deadline(text: str) -> str:
    if text.strip() and not parse_day(text):
        raise ValidationError("Escreva o prazo como 30/06/2027, ou deixe vazio.")
    return parse_day(text)


def imported_text(result: Imported) -> str:
    parts = [f"{result.added} {'novo' if result.added == 1 else 'novos'}"]
    if result.known:
        parts.append(f"{result.known} já {'estava' if result.known == 1 else 'estavam'} aqui")
    if result.matched:
        parts.append(f"{result.matched} você já tinha lançado")
    return f"Extrato importado: {', '.join(parts)}."
