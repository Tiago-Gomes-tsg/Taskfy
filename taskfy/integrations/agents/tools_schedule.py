"""The schedule of study for the agents. Everything here can also be done by hand in its page.

The same tools are in `celular/src/agente/cronograma.js`: change both.
"""

from __future__ import annotations

from datetime import date, timedelta

from taskfy.core.errors import ValidationError
from taskfy.core.planner import DATA, clock, days_of
from taskfy.core.services.schedule_service import FOCUS, LIMITS, TIMES, duration
from taskfy.core.text import fold
from taskfy.core.time_utils import format_day, local_today
from taskfy.integrations.agents.tools_format import flag, number, text, texts, tool

DAYS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
KINDS = {fold(kind["name"]): kind["key"] for kind in DATA["kinds"]}
USUAL = {kind["key"]: kind for kind in DATA["kinds"]}
LEVELS = {"foco": 4, "normal": 2, "manter": 1, "pausada": 0}
ADJUSTMENTS = {
    "minutos_por_estudo": "block_minutes", "pausa": "break_minutes", "maximo_em_dia_cheio": "busy_max",
    "maximo_em_dia_livre": "free_max", "lazer_por_dia": "leisure_minutes", "materias_por_dia": "per_day",
    "minutos_de_cartoes": "light_minutes", "dias_de_antecedencia": "days_ahead",
}  # fmt: skip
BEST = {fold(name): key for key, name in TIMES.items()}
MOVES = ("feito", "atrasar", "passar", "pular", "desfazer")
STATES = {"done": "hoje já conta", "due": "falta o de hoje", "free": "hoje não é dia"}
MOST = 40
DAY = "Dia, AAAA-MM-DD. Vazio é hoje"
HOUR = "Hora, como 07:30"
INTERVIEW = (
    "Para montar o cronograma com a pessoa, comece por aqui: a resposta diz o que ela ainda não contou. Pergunte uma coisa "
    "de cada vez, com palavras simples, e nunca invente horários: sono, trabalho, faculdade, almoço, jantar, academia, lazer, "
    "quanto leva para se arrumar, ir e voltar, se alguma hora varia ou costuma atrasar, o que cai em um dia ou outro, escala e folga, o que mais existe na semana, o que ela "
    "estuda e qual é o foco agora. Guarde com guardar_rotina e guardar_materias, que já montam a semana, mostre como ficou e pergunte o que mudar."
)


def _list(description: str, required: tuple[str, ...], **fields: dict) -> dict:
    return {
        "type": "array", "maxItems": MOST, "description": description,
        "items": {"type": "object", "properties": fields, "required": list(required)},
    }  # fmt: skip


def _days(description: str) -> dict:
    return {"type": "array", "maxItems": 7, "items": {"type": "string", "enum": list(DAYS)}, "description": description}


TOOLS = [
    tool("ver_cronograma", f"Mostra a rotina, as matérias, a semana de estudo, os estudos dos próximos dias, com id, e as "
         f"sequências de dias seguidos. {INTERVIEW}", True,
         dia=text(DAY), dias=number("Quantos dias de estudos mostrar, de 1 a 14. O normal é 3")),
    tool("guardar_rotina", "Guarda o que a pessoa faz toda semana e monta o cronograma em volta. Um compromisso com o id de "
         "ver_cronograma muda, e sem id é criado. Em um novo, diga dias e horas, senão valem os comuns do tipo. Tempo de se arrumar, de "
         "ida e de volta só entra se for dito.", False, (), True,
         compromissos=_list(
             "O que existe na semana", ("tipo",), id=number("Id, para mudar um que existe"), tipo=text("Tipo", *KINDS),
             nome=text("Nome, quando o tipo não basta"), dias=_days("Dias da semana. No sono de sempre, os dias em que acorda. Na noite sem hora, as noites em que se deita"), comeca=text(f"{HOUR}. No sono, a de deitar"),
             termina=text(f"{HOUR}. No sono, a de acordar"),
             se_arrumar=number("Minutos para se arrumar antes. No sono, para desacelerar"), ida=number("Minutos de ida"),
             volta=number("Minutos de volta. No sono, da hora de acordar até estar pronto"),
             horario_varia=flag("Acontece em algum momento entre comeca e termina, como um almoço das 11:30 às 13:00. No tipo dormir, é "
                                "a noite sem hora: nenhum estudo depois de comeca nem antes de termina, que vale na manhã seguinte a cada noite de dias, "
                                "e o sono normal continua em outro compromisso"),
             folga_depois=number("Minutos sem estudo depois, para quem costuma sair mais tarde"),
             um_so_dia=text("Acontece em um só dos dias marcados, e este é o mais comum. Confirme a semana com mudar_dia", *DAYS),
             sem_estudo_depois=flag("Nenhum estudo depois dele, até o fim do dia"),
             a_cada_semanas=number("De quantas em quantas semanas, para escala. 1 é toda semana"),
             desde=text("Uma data em que acontece, AAAA-MM-DD, para contar a_cada_semanas"),
             no_lugar_de=text("Nome do compromisso da rotina que não acontece nos dias deste. Guarde o outro antes"),
             folga=flag("É uma folga: não ocupa horário, só tira o que está em no_lugar_de"),
             revisar_cartoes=flag("Uns cartões leves durante, como no almoço. Só se a pessoa quiser")),
         nao_tem={"type": "array", "maxItems": MOST, "items": {"type": "string", "enum": list(KINDS)},
                  "description": "Tipos que a pessoa disse não ter, para ninguém perguntar de novo"},
         tirar={"type": "array", "maxItems": MOST, "items": {"type": "integer"}, "description": "Ids do que sai da rotina"}),
    tool("guardar_materias", "Guarda o que a pessoa estuda e monta o cronograma. Uma matéria com o mesmo nome muda. A que está em "
         "foco ganha mais tempo, e as outras diminuem.", False, (), True,
         materias=_list(
             "Matérias", ("nome",), nome=text("Nome"), foco=text("Quanto importa agora", *LEVELS), dias=_days("Dias em que pode cair"),
             minutos=number("Minutos de cada estudo. 0 usa o de sempre"),
             minutos_por_semana=number("Minutos por semana. 0 divide pelo foco"),
             caderno=text("Nome do caderno dela"), baralho=text("Nome do baralho de cartões dela")),
         tirar=texts("Nomes das matérias que saem", MOST)),
    tool("ajustar_estudo", "Muda como o cronograma é montado, e o monta de novo. Só o que vier muda.", False, (),
         **{name: number(f"{LIMITS[key]['name']}, de {LIMITS[key]['min']} a {LIMITS[key]['max']}") for name, key in ADJUSTMENTS.items()},
         melhor_hora=text("Quando a pessoa rende mais", *BEST), dias_de_descanso=_days("Dias sem estudo"),
         criar_tarefas=flag("Se os estudos viram tarefas sozinhos")),
    tool("montar_cronograma", "Monta a semana de estudo de novo. O que a pessoa pôs à mão fica, a menos que ela peça para refazer "
         "tudo.", False, (), True, refazer_tudo=flag("Refaz também o que ela pôs à mão. Só se ela pedir")),
    tool("mudar_semana_de_estudo", "Põe, muda ou tira um horário de estudo de toda semana.", False, ("acao",), True,
         acao=text("O que fazer. soltar deixa o cronograma mover de novo um horário posto à mão", "por", "mudar", "tirar", "soltar"),
         id=number("Id do horário, mostrado por ver_cronograma. Só não serve para por"),
         materia=text("Nome da matéria"), dia=text("Dia da semana", *DAYS), comeca=text(HOUR), minutos=number("Duração"),
         so_cartoes=flag("Só revisar cartões")),
    tool("remarcar_estudo", "Marca um estudo como feito, atrasa, passa para outro dia, pula ou desfaz. Vale só para aquela vez.",
         False, ("id", "acao"), id=text("Id do estudo, mostrado por ver_cronograma"), acao=text("O que fazer", *MOVES),
         minutos=number("Quanto atrasar, ou quanto foi estudado de verdade"), dia=text("Novo dia, AAAA-MM-DD, para passar"),
         comeca=text(f"{HOUR}, para passar. Vazio acha um lugar livre")),
    tool("mudar_dia", "Muda a rotina em uma data só, como o almoço mais tarde, um dia sem trabalho ou um dentista. Os estudos que "
         "ficarem no caminho acham outro lugar. Se a pessoa saiu mais tarde hoje, mande só termina.", False, ("dia", "compromisso"), dia=text("Dia, AAAA-MM-DD"),
         compromisso=text("Nome do que muda, como em ver_cronograma, ou o nome de algo que só acontece nesse dia"),
         comeca=text(HOUR), termina=text(HOUR), nao_tem=flag("Nesse dia não acontece"),
         e_neste_dia=flag("Para o que cai em um dia ou outro: nesta semana é, ou foi, neste dia"), voltar=flag("Volta ao horário de sempre")),
    tool("registrar_estudo", "Anota algo que a pessoa estudou fora do plano, ou que ela treinou. Conta para as sequências.", False, (),
         materia=text("Nome da matéria. Vazio para o treino"), minutos=number("Quanto tempo estudou"), dia=text(DAY),
         treino=flag("Foi um treino na academia")),
    tool("horarios_livres", "Mostra os horários livres de um dia, já sem a rotina, os estudos e as tarefas com hora.", True,
         dia=text(DAY)),
    tool("configurar_sequencia", "Ajusta uma sequência de dias seguidos, o foguinho. Dia que ela não pede nunca a quebra.", False,
         ("sequencia",), sequencia=text("Estudo, Academia ou o nome da matéria"), dias=_days("Dias que ela pede"),
         seguir_cronograma=flag("Volta a pedir os dias do cronograma"), perdoa=number("Faltas perdoadas por semana, de 0 a 6"),
         minimo=number("Minutos para o dia contar. 0 aceita qualquer tempo"), mostrar=flag("Se ela aparece"),
         compensa=flag("Só na academia: treinar em outro dia da mesma semana cobre uma falta")),
    tool("pausar_cronograma", "Pausa os estudos em férias, doença ou feriado, sem perder nenhuma sequência.", False, ("de", "ate"),
         de=text("Primeiro dia, AAAA-MM-DD"), ate=text("Último dia, AAAA-MM-DD"), motivo=text("Motivo"),
         cancelar=flag("Verdadeiro desfaz as pausas desses dias")),
]  # fmt: skip
TITLES = {
    "ver_cronograma": "Ver o cronograma", "guardar_rotina": "Guardar a rotina", "guardar_materias": "Guardar as matérias",
    "ajustar_estudo": "Ajustar o cronograma", "montar_cronograma": "Montar o cronograma",
    "mudar_semana_de_estudo": "Mudar a semana de estudo", "remarcar_estudo": "Remarcar um estudo", "mudar_dia": "Mudar um dia da rotina",
    "registrar_estudo": "Registrar um estudo", "horarios_livres": "Ver os horários livres",
    "configurar_sequencia": "Configurar uma sequência", "pausar_cronograma": "Pausar o cronograma",
}  # fmt: skip


def _day(value: str, empty: date | None = None) -> date:
    if not value.strip() and empty:
        return empty
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValidationError("O dia precisa ser AAAA-MM-DD.") from exc


def _weekdays(names: list[str]) -> str:
    unknown = [name for name in names if name not in DAYS]
    if unknown:
        raise ValidationError(f"Os dias são: {', '.join(DAYS)}.")
    return ",".join(str(DAYS.index(name)) for name in names)


def _names(weekdays: str) -> str:
    return ", ".join(DAYS[day] for day in days_of(weekdays)) or "nenhum dia"


def _one(items: list, name: str, what: str, of=lambda item: item.name):
    found = [item for item in items if fold(of(item)) == fold(name.strip())]
    if len(found) != 1:
        raise ValidationError(f"{what} “{name}” não existe. Existem: {', '.join(of(item) for item in items) or 'nenhuma'}.")
    return found[0]


def _makeup(streak) -> str:
    if streak.key != "gym":
        return ""
    return f", treino em outro dia da semana cobre a falta: {'ligado' if streak.rule.makeup else 'desligado'}"


def _told(changes: list[str], text_: str) -> str:
    return "\n".join([text_, *changes])


def _kind(name: str) -> str:
    if name not in KINDS:
        raise ValidationError(f"Os tipos são: {', '.join(KINDS)}.")
    return KINDS[name]


class ScheduleTools:
    """Part of the ToolBox. The names of the methods are the names of the tools."""

    def ver_cronograma(self, dia: str = "", dias: int = 3) -> str:
        schedule = self.services.schedule_service
        schedule.refresh()
        routine, first = schedule.routine(), _day(dia, local_today())
        by_key = {key: name for name, key in KINDS.items()}
        lines = []
        if missing := [by_key[kind["key"]] for kind in schedule.questions()]:
            lines.append(f"Ainda falta perguntar: {', '.join(missing)}.")
        lines.append("Rotina:")
        for item in schedule.items():
            way = [f"{value} min {name}" for name, value in (("antes", item.ready), ("de ida", item.going), ("de volta", item.coming), ("de folga depois", item.spare)) if value]
            way += ["noite sem hora" if item.kind == "sleep" else "em algum momento desse horário"] if item.loose else []
            way += schedule.rhythm(item)
            lines.append(f"- [{item.id}] {item.title} ({by_key.get(item.kind, item.kind)}): {clock(item.starts)} a {clock(item.ends)}, "
                         f"{'noites de ' if item.kind == 'sleep' and item.loose else 'acorda em ' if item.kind == 'sleep' else ''}{_names(item.weekdays)}" + "".join(f", {part}" for part in way))  # fmt: skip
        values = [f"{name} {getattr(routine, key)}" for name, key in ADJUSTMENTS.items()]
        best = next(name for name, key in BEST.items() if key == routine.best_time) if routine.best_time in TIMES else "tanto faz"
        lines.append(f"Ajustes: {', '.join(values)}, melhor_hora {best}, descanso {_names(routine.rest_days)}")
        lines.append("Matérias:")
        for subject, minutes, count in schedule.balance():
            lines.append(f"- {subject.name}: {FOCUS[subject.focus]}, {duration(minutes)} por semana em {count}, pode cair em {_names(subject.weekdays)}")
        names = {subject.id: subject.name for subject in schedule.subjects()}
        lines.append(f"Semana. {schedule.summary()}")
        for block in schedule.blocks():
            what = "livre" if block.kind == "free" else f"{'cartões de ' if block.kind == 'cards' else ''}{names.get(block.subject_id, '')}"
            lines.append(f"- [{block.id}] {DAYS[block.weekday]}, {clock(block.start)}, {block.minutes} min: {what}" + (", posto à mão" if block.fixed else ""))
        for step in range(max(1, min(14, int(dias)))):
            day = first + timedelta(days=step)
            lines.append(f"{format_day(day).capitalize()} ({day.isoformat()}){', em pausa' if schedule.paused(day) else ''}:")
            if (step == 0 or not day.weekday()) and (special := schedule.special(day)):
                lines.append(f"- esta semana é diferente das outras: {', '.join(special)}")
            lines += [f"- {title}: não tem {other}" for title, other in schedule.days_off(day)]
            for one in schedule.either(day):
                if day in one.days:
                    chosen = format_day(one.chosen) if one.chosen else "não tem"
                    lines.append(f"- {one.item.title}, um dia ou outro, nesta semana: {chosen}")
            if workout := self.services.workout_days.about(day):
                lines.append(f"- academia: {workout}")
            for item in schedule.agenda(day):
                state = " [feito]" if item.done_at else " [pulado]" if item.skipped_at else ""
                lines.append(f"- [{item.mark}] {clock(item.start)}, {item.minutes} min: {schedule.title_of(item)}{state}")
        lines.append("Sequências:")
        lines += [f"- {item.title}: {item.count} dias, recorde {item.best}, {STATES[item.today]}, pede {_names(item.rule.weekdays)}, perdoa {item.rule.grace} por semana{_makeup(item)}" + (f", falta compensar {item.owed} até domingo" if item.owed else "") for item in schedule.streaks()]
        return "\n".join(lines)

    def guardar_rotina(
        self, compromissos: list[dict] | None = None, nao_tem: list[str] | None = None, tirar: list[int] | None = None
    ) -> str:
        schedule = self.services.schedule_service
        names = {"nome": "title", "comeca": "starts", "termina": "ends", "se_arrumar": "ready", "ida": "going", "volta": "coming"}
        names |= {"folga_depois": "spare", "horario_varia": "loose", "sem_estudo_depois": "closes", "a_cada_semanas": "every", "desde": "since"}
        fresh, changed = [], []
        for item in (compromissos or [])[:MOST]:
            values = {"kind": _kind(item.get("tipo", ""))} | {names[key]: value for key, value in item.items() if key in names}
            if "dias" in item:
                values["weekdays"] = _weekdays(item["dias"])
            if "revisar_cartoes" in item:
                values["light"] = item["revisar_cartoes"]
            if "um_so_dia" in item:
                values["usual"] = int(_weekdays([item["um_so_dia"]])) if item["um_so_dia"] else -1
            if "no_lugar_de" in item:
                other = item["no_lugar_de"] and _one(schedule.items(), item["no_lugar_de"], "O compromisso", lambda one: one.title)
                values["cancels"] = other.mark if other else ""
            if item.get("folga"):
                values = {"title": "Folga"} | values | {"starts": 0, "ends": 0}
            if item.get("id"):
                changed.append((values, schedule.item(int(item["id"])).id))
            else:
                fresh.append(values)
        kinds, gone = [_kind(kind) for kind in nao_tem or []], [schedule.item(int(item)).id for item in tirar or []]
        if fresh:  # First, because a wrong value here leaves everything as it was.
            schedule.save_items(fresh)
        for values, item_id in changed:
            schedule.save_item(values, item_id)
        for kind in kinds:
            schedule.answer_no(kind)
        for item_id in gone:
            schedule.remove_item(item_id)
        # Not everything has a way to go, so nobody guesses.
        away = [values.get("title") or USUAL[values["kind"]]["name"] for values in fresh if USUAL[values["kind"]]["going"]
                and not values.keys() & {"going", "coming"} and not values.get("cancels")]  # fmt: skip
        return self._after() + (f"\nSem tempo de ida e volta: {', '.join(away)}. Se tiver, pergunte e guarde." if away else "")

    def _after(self) -> str:
        schedule = self.services.schedule_service
        missing = [kind["name"].lower() for kind in schedule.questions()]
        return schedule.summary() + (f"\nAinda falta perguntar: {', '.join(missing)}." if missing else "")

    def guardar_materias(self, materias: list[dict] | None = None, tirar: list[str] | None = None) -> str:
        schedule = self.services.schedule_service
        ready = []
        for item in (materias or [])[:MOST]:
            values = {"name": item.get("nome", "")}
            if "foco" in item:
                if item["foco"] not in LEVELS:
                    raise ValidationError(f"O foco é: {', '.join(LEVELS)}.")
                values["focus"] = LEVELS[item["foco"]]
            if "dias" in item:
                values["weekdays"] = _weekdays(item["dias"])
            values |= {name: item[key] for key, name in (("minutos", "minutes"), ("minutos_por_semana", "weekly_minutes")) if key in item}
            if item.get("caderno"):
                values["notebook_id"] = _one(self.services.notebook_service.list_notebooks(), item["caderno"], "O caderno").id
            if item.get("baralho"):
                values["deck_id"] = _one(self.services.flashcard_service.list_decks(), item["baralho"], "O baralho").id
            ready.append(values)
        gone = [_one(schedule.subjects(), name, "A matéria").id for name in tirar or []]
        if ready:
            schedule.save_subjects(ready)
        for subject_id in gone:
            schedule.remove_subject(subject_id)
        return self._after()

    def ajustar_estudo(
        self, melhor_hora: str | None = None, dias_de_descanso: list[str] | None = None, criar_tarefas: bool | None = None, **values
    ) -> str:
        changes = {ADJUSTMENTS[name]: value for name, value in values.items() if name in ADJUSTMENTS and value is not None}
        if melhor_hora is not None:
            changes["best_time"] = BEST.get(melhor_hora, melhor_hora)
        if dias_de_descanso is not None:
            changes["rest_days"] = _weekdays(dias_de_descanso)
        if criar_tarefas is not None:
            changes["make_tasks"] = criar_tarefas
        if not changes:
            raise ValidationError("Diga o que mudar.")
        return self.services.schedule_service.save_routine(**changes)

    def montar_cronograma(self, refazer_tudo: bool = False) -> str:
        return self.services.schedule_service.rebuild(everything=bool(refazer_tudo))

    def mudar_semana_de_estudo(
        self, acao: str, id: int | None = None, materia: str = "", dia: str = "", comeca: str = "", minutos: int | None = None,  # noqa: A002
        so_cartoes: bool | None = None,
    ) -> str:  # fmt: skip
        schedule = self.services.schedule_service
        if acao not in ("por", "mudar", "tirar", "soltar"):
            raise ValidationError("Ações: por, mudar, tirar, soltar.")
        if acao != "por" and not id:
            raise ValidationError("Diga o id do horário, mostrado por ver_cronograma.")
        if acao == "tirar":
            return schedule.free_block(int(id))
        if acao == "soltar":
            return schedule.release_block(int(id))
        if acao == "por" and not (materia and dia and comeca):
            raise ValidationError("Diga a matéria, o dia e a hora.")
        values = {}
        if materia:
            values["subject_id"] = _one(schedule.subjects(), materia, "A matéria").id
        if dia:
            values["weekday"] = int(_weekdays([dia]))
        if comeca:
            values["start"] = comeca
        if minutos:
            values["minutes"] = minutos
        if so_cartoes is not None:
            values["kind"] = "cards" if so_cartoes else "study"
        return schedule.save_block(values, int(id) if acao == "mudar" else None)

    def remarcar_estudo(self, id: str, acao: str, minutos: int | None = None, dia: str = "", comeca: str = "") -> str:  # noqa: A002
        schedule = self.services.schedule_service
        title = schedule.title_of(schedule.find(id))
        if acao == "feito":
            schedule.finish(id, minutos)
            return f"{title}: feito."
        if acao == "atrasar":
            return _told(schedule.delay(id, 30 if minutos is None else minutos), f"{title} agora é às {clock(schedule.find(id).start)}.")
        if acao == "passar":
            changes = schedule.move(id, _day(dia, local_today()), comeca or None, minutos)
            now = schedule.find(id)
            return _told(changes, f"{title} agora é {format_day(date.fromisoformat(now.day))}, às {clock(now.start)}.")
        if acao not in ("pular", "desfazer"):
            raise ValidationError(f"Ações: {', '.join(MOVES)}.")
        (schedule.skip if acao == "pular" else schedule.reopen)(id)
        return f"{title}: {'pulado' if acao == 'pular' else 'de volta ao cronograma'}."

    def mudar_dia(
        self, dia: str, compromisso: str, comeca: str = "", termina: str = "", nao_tem: bool = False, voltar: bool = False, e_neste_dia: bool = False
    ) -> str:
        schedule, day = self.services.schedule_service, _day(dia)
        here = [part.item for part in schedule.day_items(day)] + schedule.called_off(day) + schedule.items()
        item = next((item for item in here if fold(item.title) == fold(compromisso.strip())), None)
        if voltar:
            changed = next((o for o in here if o.day and fold(o.title) == fold(compromisso.strip())), None)
            if not changed:
                raise ValidationError(f"Nada mudou em “{compromisso}” nesse dia.")
            return _told(schedule.undo_date(changed.id), f"{changed.title}: como sempre.")
        one = next((one for one in schedule.either(day) if item and one.item.mark in (item.mark, item.replaces) and day in one.days), None)
        if e_neste_dia and not one:
            raise ValidationError(f"“{compromisso}” não cai em um dia ou outro, ou não nesse dia.")
        if one and (e_neste_dia or nao_tem):
            said = f"é {format_day(day)}" if e_neste_dia else "não tem"
            return _told(schedule.choose(one.item.id, day, e_neste_dia), f"{one.item.title}: nesta semana {said}.")
        if nao_tem:
            if not item:
                raise ValidationError(f"“{compromisso}” não está na rotina. Confira com ver_cronograma.")
            if item.day and not item.replaces:
                return _told(schedule.undo_date(item.id), f"{item.title}: não está mais nesse dia.")
            return _told(schedule.change_date(item.id, day), f"{item.title}: nesse dia não tem.")
        if item and termina and not comeca:
            if day == local_today() and any(one.item.id == item.id for one in schedule.began_today()):
                return _told(schedule.leave_late(item.id, termina), f"{item.title}: até {termina} hoje.")
            comeca = clock(item.starts)
        if not comeca:
            raise ValidationError("Diga a que horas começa.")
        if item and (not item.day or item.replaces):
            return _told(schedule.change_date(item.id, day, comeca, termina or None), f"{item.title}: às {comeca} nesse dia.")
        if not termina:
            raise ValidationError("Diga a que horas termina.")
        return _told(schedule.add_date(compromisso, day, comeca, termina), f"{compromisso}: das {comeca} às {termina}.")

    def registrar_estudo(self, materia: str = "", minutos: int = 30, dia: str = "", treino: bool = False) -> str:
        schedule, day = self.services.schedule_service, _day(dia, local_today())
        if treino:
            schedule.record_gym(day)
        else:
            schedule.record(_one(schedule.subjects(), materia, "A matéria").id, minutos, day)
        return "Anotado. " + "; ".join(f"{item.title}: {item.count} dias" for item in schedule.streaks())

    def horarios_livres(self, dia: str = "") -> str:
        schedule, day = self.services.schedule_service, _day(dia, local_today())
        if not schedule.items():
            return "A pessoa ainda não contou a rotina dela. Veja ver_cronograma."
        lines = [
            f"- {slot.start:%H:%M} a {slot.end:%H:%M}" + (f", só algo leve ({slot.label})" if slot.light else "")
            for slot in schedule.free_slots(day)
        ]
        return "\n".join(lines) or "Nenhum horário livre nesse dia."

    def configurar_sequencia(
        self, sequencia: str, dias: list[str] | None = None, seguir_cronograma: bool = False, perdoa: int | None = None,
        minimo: int | None = None, mostrar: bool | None = None, compensa: bool | None = None,
    ) -> str:  # fmt: skip
        schedule = self.services.schedule_service
        item = _one(schedule.streaks(hidden=True), sequencia, "A sequência", lambda one: one.title)
        schedule.set_streak(
            item.key, weekdays=_weekdays(dias) if dias else None, follows=seguir_cronograma, grace=perdoa, minutes=minimo, active=mostrar, makeup=compensa
        )
        now = next(one for one in schedule.streaks(hidden=True) if one.key == item.key)
        return f"{now.title}: {now.count} dias, pede {_names(now.rule.weekdays)}, perdoa {now.rule.grace} por semana{_makeup(now)}."

    def pausar_cronograma(self, de: str, ate: str, motivo: str = "", cancelar: bool = False) -> str:
        if cancelar:
            schedule, first, last = self.services.schedule_service, _day(de).isoformat(), _day(ate).isoformat()
            found = [item for item in schedule.pauses() if item.first_day <= last and item.last_day >= first]
            for item in found:
                schedule.remove_pause(item.id)
            return f"Pausas desfeitas: {len(found)}." if found else "Não há pausa nesses dias."
        self.services.schedule_service.add_pause(_day(de), _day(ate), motivo)
        return "Cronograma em pausa nesses dias. As sequências ficam guardadas."
