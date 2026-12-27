"""What Taskfy lends to the agents to help the person study: looking in the sources, adding them and quizzing.

The rest of the study tools, which came first, is in `tools_server` and `tools_more`.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.services.homework_service import KINDS as HOMEWORK
from taskfy.core.services.homework_service import is_late
from taskfy.core.text import fold
from taskfy.core.time_utils import format_moment
from taskfy.integrations.agents.tools_format import flag, number, text, tool
from taskfy.integrations.agents.tools_more import only

FOUND = 12
SLOTS = 8
OUTLINE = 12  # Passages of the start of the sources, when there is no summary yet.
HOMEWORK_KINDS = {fold(name): key for key, name in HOMEWORK.items()}
RATINGS = {"errei": "again", "dificil": "hard", "bom": "good", "facil": "easy"}

TOOLS = [
    tool("buscar_no_caderno", "Acha nas fontes de um Caderno os trechos que mais combinam com uma pergunta, com a fonte e a página. "
         "Use para explicar uma matéria ou conferir uma resposta, em vez de ler o Caderno inteiro.", True, ("id", "pergunta"),
         id=number("Id mostrado por listar_cadernos"), pergunta=text("Pergunta ou palavras")),
    tool("adicionar_ao_caderno", "Adiciona uma fonte a um Caderno, criado se não existir: um livro da Estante, um arquivo das pastas "
         "compartilhadas deste computador (PDF, EPUB, Word ou texto), uma nota ou um texto. Informe só um deles.", False, ("caderno",),
         caderno=text("Nome do Caderno"), livro=number("Id mostrado por listar_livros"),
         arquivo=text("Nome completo do arquivo, como em buscar_arquivos"),
         nota=text("Caminho ou nome da nota"), texto=text("Texto da fonte"), titulo=text("Título do texto")),
    tool("responder_cartao", "Registra como a pessoa se saiu em um cartão de estudo, e marca a próxima revisão. "
         "Use só depois que ela responder à pergunta do cartão.", False, ("id", "resultado"),
         id=number("Id mostrado por listar_cartoes"), resultado=text("Como ela se saiu", *RATINGS)),
    tool("resumo_do_caderno", "Dá o resumo guardado de um Caderno, ou uma amostra curta das fontes se não houver resumo. "
         "Comece por aqui: custa muito menos do que ler_caderno.", True, ("id",), id=number("Id mostrado por listar_cadernos")),
    tool("ver_materiais", "Lista as videoaulas e os outros arquivos da pasta de materiais, na ordem das aulas, com o Caderno de cada um "
         "e o que já foi visto. O que a pessoa guardou só para ela não aparece.", True, curso=text("Nome do curso, se quiser só um")),
    tool("usar_material", "Transcreve uma videoaula, ou lê uma foto ou documento da pasta de materiais, e adiciona o texto a um Caderno. "
         "É feito no computador, sem gastar o plano, e pode demorar.", False, ("id", "caderno"),
         id=number("Id mostrado por ver_materiais"), caderno=text("Nome de um Caderno que existe")),
    tool("marcar_aula", "Marca uma aula da pasta de materiais como vista ou não vista, ou diz de qual Caderno ela é.", False, ("id",),
         id=number("Id mostrado por ver_materiais"), vista=flag("Verdadeiro para vista"), caderno=text("Nome do Caderno, ou nenhum para soltar")),
    tool("ver_deveres", "Mostra os deveres de casa e os próximos horários livres da pessoa para um novo.", True,
         tipo=text("Tipo do novo dever", *HOMEWORK_KINDS), minutos=number("Duração do novo dever")),
    tool("passar_dever", "Passa um dever de casa, como um professor: cria uma tarefa com dia e hora, ligada ao Caderno. "
         "Veja antes os horários livres em ver_deveres. Intervalo curto fora de casa serve só para cartões. "
         "Escreva os exercícios em o_que, a partir das fontes.", False, ("caderno", "tipo", "inicio"),
         caderno=text("Nome do Caderno"), tipo=text("O que fazer", *HOMEWORK_KINDS), inicio=text("Dia e hora locais: AAAA-MM-DDTHH:MM"),
         minutos=number("Duração. Sem ela, usa a comum do tipo"), o_que=text("Os exercícios ou a instrução"),
         aula=number("Id da videoaula, mostrado por ver_materiais")),
    tool("mudar_dever", "Muda o dia e a hora de um dever de casa, mesmo atrasado, ou marca como feito.", False, ("id",),
         id=number("Id mostrado por ver_deveres"), inicio=text("Novo dia e hora locais: AAAA-MM-DDTHH:MM"), feito=flag("Verdadeiro se já foi feito")),
    tool("ver_estudos", "Conta como vão os estudos: revisões por baralho, cartões mais errados, aulas vistas e deveres. "
         "Use antes de sugerir o que estudar ou de criar conquistas de estudo com criar_conquista.", True),
]  # fmt: skip
TITLES = {
    "buscar_no_caderno": "Procurar em um Caderno",
    "adicionar_ao_caderno": "Adicionar fonte a um Caderno",
    "responder_cartao": "Registrar resposta de um cartão",
    "resumo_do_caderno": "Ver o resumo de um Caderno",
    "ver_materiais": "Ver os materiais de estudo",
    "usar_material": "Ler um material para um Caderno",
    "marcar_aula": "Marcar uma aula",
    "ver_deveres": "Ver os deveres de casa",
    "passar_dever": "Passar um dever de casa",
    "mudar_dever": "Mudar um dever de casa",
    "ver_estudos": "Ver como vão os estudos",
}
# The person has just answered the card, so asking again would only stop the quiz.
HARMLESS = ("responder_cartao",)


class StudyTools:
    """Part of the ToolBox. The names of the methods are the names of the tools."""

    def buscar_no_caderno(self, id: int, pergunta: str) -> str:  # noqa: A002
        service = self.services.notebook_service
        found = service.find(service.get(int(id)).id, pergunta, FOUND)
        parts = [f"[{', '.join(filter(None, (item.title, item.place)))}] {item.text}" for item in found]
        return "\n\n".join(parts) or "Nenhum trecho das fontes tem estas palavras. Tente outras, ou use ler_caderno."

    def adicionar_ao_caderno(self, caderno: str, livro: int | None = None, arquivo: str = "", texto: str = "", titulo: str = "", nota: str = "") -> str:
        if sum(bool(item) for item in (livro, arquivo.strip(), texto.strip(), nota.strip())) != 1:
            raise ValidationError("Informe um livro, um arquivo, uma nota ou um texto, e só um deles.")
        # Found before the notebook is made, so a wrong name does not leave an empty one behind.
        book = self.services.book_service.get(int(livro)) if livro else None
        path = self._shared_file(arquivo) if arquivo.strip() else None
        service = self.services.notebook_service
        name = " ".join(caderno.split())
        found = next((item for item in service.list_notebooks() if fold(item.name) == fold(name)), None)
        notebook = found or service.create(name)
        try:
            if book:
                source = service.add_book(notebook.id, book)
            elif path:
                source = service.add_file(notebook.id, path)
            elif nota.strip():
                source = service.add_note(notebook.id, nota)
            else:
                source = service.add_text(notebook.id, titulo, texto)
        except Exception:
            if not found:
                service.delete(notebook.id)
            raise
        return f"“{source.title}” adicionado ao Caderno {notebook.name}" + ("." if found else ", que foi criado agora.")

    def _shared_file(self, name: str) -> Path:
        """Only what the person shared: any other path of the computer stays out."""
        link = self.services.link
        item = only(name, self.services.material_service.open_to_ai(link.library.items(search=name.strip())), lambda item: item.name, "Arquivo")
        copy = item.copy_on(link.device_id)
        if not copy or not Path(copy.path).is_file():
            raise NotFoundError(f"{item.name} não está neste computador. Use baixar_arquivo antes.")
        return Path(copy.path)

    def responder_cartao(self, id: int, resultado: str) -> str:  # noqa: A002
        if resultado not in RATINGS:
            raise ValidationError(f"O resultado é um destes: {', '.join(RATINGS)}.")
        card = self.services.flashcard_service.review_card(int(id), RATINGS[resultado])
        days = card.interval_days
        return "Registrado. O cartão volta " + ("ainda hoje." if not days else "amanhã." if days == 1 else f"em {days} dias.")

    def resumo_do_caderno(self, id: int) -> str:  # noqa: A002
        service = self.services.notebook_service
        notebook = service.get(int(id))
        if summary := service.summary(notebook.id):
            return summary.body
        found = service.outline(notebook.id, OUTLINE)
        if not found:
            return "Este Caderno não tem fontes que você possa ler."
        parts = [f"[{', '.join(filter(None, (item.title, item.place)))}] {item.text[:300]}" for item in found]
        return "Ainda não há resumo. Amostra das fontes:\n\n" + "\n\n".join(parts)

    def _materials(self) -> list:
        """In the order of the classes, without what the person kept from the AI."""
        return [(course, [item for item in items if item.for_ai]) for course, items in self.services.material_service.courses()]

    def _material(self, material_id: int):
        item = self.services.material_service.get(int(material_id))
        if not item.for_ai:
            raise NotFoundError("Este material não está na lista. Veja ver_materiais.")
        return item

    def ver_materiais(self, curso: str = "") -> str:
        notebooks = {item.id: item.name for item in self.services.notebook_service.list_notebooks()}
        lines = []
        for course, items in self._materials():
            if not items or fold(curso.strip()) not in fold(course):
                continue
            lines.append(f"{course or 'Sem curso'}:")
            for item in items:
                about = [item.kind == "video" and ("vista" if item.seen_at else "não vista"), notebooks.get(item.notebook_id)]
                lines.append(f"- {item.id}. {item.title} ({', '.join(filter(None, about)) or item.kind})")
        return "\n".join(lines[:300]) or "Nenhum material nesta pasta. A pessoa escolhe a pasta em Cadernos, Materiais."

    def marcar_aula(self, id: int, vista: bool | None = None, caderno: str = "") -> str:  # noqa: A002
        item, done = self._material(id), []
        if vista is None and not caderno.strip():
            raise ValidationError("Diga se a aula foi vista ou de qual Caderno ela é.")
        if caderno.strip():
            free = fold(caderno.strip()) == "nenhum"
            notebook = None if free else only(caderno, self.services.notebook_service.list_notebooks(), lambda known: known.name, "Caderno")
            self.services.material_service.tie(item, notebook.id if notebook else None)
            done.append(f"no Caderno {notebook.name}" if notebook else "sem Caderno")
        if vista is not None:
            self.services.material_service.mark_seen(item, bool(vista))
            done.append(f"marcada como {'vista' if vista else 'não vista'}")
        return f"“{item.title}” {', '.join(done)}."

    def ver_deveres(self, tipo: str = "", minutos: int = 0) -> str:
        service = self.services.homework_service
        lines = []
        for item in service.open_items():
            late = ", atrasado" if is_late(item) else ""
            lines.append(f"{item.id}. {item.title}: {format_moment(item.start_datetime or item.due_datetime)}{late}")
        lines = lines or ["Nenhum dever aberto."]
        slots = service.suggest(HOMEWORK_KINDS.get(fold(tipo), "exercises"), minutos)[:SLOTS]
        lines.append("Horários livres:" if slots else "Sem horários livres conhecidos. Pergunte à pessoa quando ela prefere.")
        lines += [f"- {slot.start:%Y-%m-%dT%H:%M} {slot.label}".rstrip() for slot in slots]
        return "\n".join(lines)

    def passar_dever(self, caderno: str, tipo: str, inicio: str, minutos: int = 0, o_que: str = "", aula: int | None = None) -> str:
        if fold(tipo) not in HOMEWORK_KINDS:
            raise ValidationError(f"O tipo é um destes: {', '.join(HOMEWORK_KINDS)}.")
        notebook = only(caderno, self.services.notebook_service.list_notebooks(), lambda item: item.name, "Caderno")
        lesson = self._material(aula) if aula else None
        made = self.services.homework_service.give(
            notebook.id, HOMEWORK_KINDS[fold(tipo)], _moment(inicio), minutos, o_que, lesson
        )
        return f"Dever {made.id} marcado para {format_moment(made.start_datetime)}: {made.title}. A pessoa pode mudar o horário."

    def mudar_dever(self, id: int, inicio: str = "", feito: bool | None = None) -> str:  # noqa: A002
        service = self.services.homework_service
        if inicio.strip():
            service.change_time(int(id), _moment(inicio))
        if feito is not None:
            service.set_done(int(id), bool(feito))
        item = service.get(int(id))
        return f"{item.title}: " + ("feito." if item.status == "done" else f"{format_moment(item.start_datetime)}.")

    def ver_estudos(self) -> str:
        return self.services.study_review.text()


def _moment(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValidationError("O início precisa ser AAAA-MM-DDTHH:MM.") from exc
