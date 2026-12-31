"""The tools Taskfy lends to the agents: tasks, notes, study, files, music and the computer.

It is a Model Context Protocol server over stdio. The agent starts it as `Taskfy --agent-tools`. What needs the open
window, such as music, is asked to it through `bridge`.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import date

from taskfy import __version__
from taskfy.app.config import AppConfig
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.quick_add import parse_quick_task
from taskfy.core.services.money_lock import AI_REFUSED
from taskfy.core.services.world_service import LAYERS
from taskfy.core.shelf import CATEGORIES, category_of
from taskfy.core.text import fold
from taskfy.core.time_utils import format_due
from taskfy.core.tools import health
from taskfy.integrations.agents import bridge
from taskfy.integrations.agents.tools_care import TOOLS as CARE
from taskfy.integrations.agents.tools_care import CareTools
from taskfy.integrations.agents.tools_format import flag, number, part, text, tool
from taskfy.integrations.agents.tools_google import TOOLS as GOOGLE
from taskfy.integrations.agents.tools_google import GoogleTools
from taskfy.integrations.agents.tools_house import IN_WINDOW as HOUSE_NAMES
from taskfy.integrations.agents.tools_house import TOOLS as HOUSE
from taskfy.integrations.agents.tools_manage import TOOLS as MANAGE
from taskfy.integrations.agents.tools_manage import ManageTools
from taskfy.integrations.agents.tools_more import TOOLS as MORE
from taskfy.integrations.agents.tools_more import MoreTools
from taskfy.integrations.agents.tools_notes import TOOLS as NOTES
from taskfy.integrations.agents.tools_notes import NoteTools
from taskfy.integrations.agents.tools_schedule import TOOLS as SCHEDULE
from taskfy.integrations.agents.tools_schedule import ScheduleTools
from taskfy.integrations.agents.tools_screen import IMAGE
from taskfy.integrations.agents.tools_screen import TOOLS as SCREEN
from taskfy.integrations.agents.tools_study import HARMLESS as STUDY_HARMLESS
from taskfy.integrations.agents.tools_study import TOOLS as STUDY
from taskfy.integrations.agents.tools_study import StudyTools
from taskfy.integrations.system import probe

FLAG = "--agent-tools"
VAULT_SETTING = "agent.vault"
SCREENS = {
    "hoje": "dashboard", "agenda": "google", "tarefas": "tasks", "calendario": "calendar", "foco": "focus", "relatorios": "reports",
    "estudar": "study", "cronograma": "schedule", "cadernos": "notebooks", "notas": "notes", "estante": "bookshelf", "musica": "music", "anime": "anime",
    "mundo": "world", "academia": "gym", "financas": "money", "github": "github", "rotinas": "routines", "agente": "agent", "conta": "account", "backup": "backup", "lixeira": "trash",
    "arquivos": "files", "aparelhos": "devices", "celular": "phone", "tela remota": "remote", "oficina": "workshop", "ferramentas": "tools", "manutencao": "care", "camera": "camera",
    "seguranca": "security", "ciberseguranca": "cyber", "jogos": "games", "papeis de parede": "wallpapers", "spotify": "spotify", "discord e obs": "live", "casa": "home",
    "configuracoes": "settings",
}  # fmt: skip
# Privacy, permissions and the locks of the self-improvement are not here: only the person changes them.
ADJUSTMENTS = {
    "avisar_sobre_prazos": "runtime.background_notifications",
    "continuar_na_bandeja": "runtime.keep_running_on_close",
    "iniciar_minimizado": "runtime.start_minimized",
    "abrir_com_o_windows": "runtime.start_with_windows",
    "ler_respostas_em_voz_alta": "agent.voice_answer",
    "olho_em_todas_as_paginas": "ui.eye",
    "modo_ameaca_sem_avisar": "threat.on",
    "girar_o_globo": "world.spin",
    "vento_no_globo": "world.wind",
    **{f"globo_{fold(layer.title).split(',')[0].replace(' ', '_')}": f"world.layer.{layer.key}" for layer in LAYERS},
}
# These take a value, and the open window knows which ones it accepts.
VALUES = {
    "antecedencia_dos_avisos": "minutos, de 5 a 1440", "aviso_de_disco_cheio": "GB livres, 0 desliga", "nome_da_ia": "até 24 letras",
    "nome_deste_computador": "até 60 letras", "pintura_do_globo": "nenhuma, temperatura, chuva, nuvens, vento ou aurora",
    "frequencia_do_modo_ameaca": "raramente, as vezes ou toda hora", "jogo_do_modo_ameaca": "nave, musica ou sortear",
    "volume_do_modo_ameaca": "de 0 a 100",
}  # fmt: skip
WALLPAPER_ACTIONS = {"continuar": "play", "pausar": "pause", "parar": "stop", "mudo": "mute", "com_som": "unmute"}
POWER_ACTIONS = {"bloquear": "lock", "suspender": "sleep", "reiniciar": "restart", "desligar": "shutdown"}
KINDS = {"livro": "book", "musica": "music", "video": "video", "imagem": "image", "documento": "document"}


TOOLS = [
    tool(
        "listar_tarefas",
        "Lista as tarefas do Taskfy, com id, título, situação e prazo.",
        True,
        busca=text("Texto para filtrar"),
        situacao=text("Situação", "abertas", "concluidas", "todas"),
    ),
    tool(
        "criar_tarefa",
        "Cria uma tarefa no Taskfy a partir de uma linha, como 'Pagar luz amanhã 18h #casa !alta todo mês'. "
        "Prazo, categoria (#), prioridade (!) e repetição são reconhecidos no texto.",
        False,
        ("texto",),
        texto=text("A tarefa em uma linha"),
        descricao=text("Detalhes, opcional"),
    ),
    tool(
        "concluir_tarefa",
        "Marca uma tarefa do Taskfy como concluída.",
        False,
        ("id",),
        id={"type": "integer", "description": "Id mostrado por listar_tarefas"},
    ),
    *NOTES,
    tool(
        "reagendar_tarefa",
        "Muda o dia de uma tarefa do Taskfy.",
        False,
        ("id", "dia"),
        id=number("Id mostrado por listar_tarefas"),
        dia=text("Dia no formato AAAA-MM-DD, ou vazio para tirar o prazo"),
    ),
    tool("listar_cadernos", "Lista os Cadernos de estudo do Taskfy, com as fontes de cada um.", True),
    tool(
        "ler_caderno",
        "Lê o texto das fontes e as notas de um Caderno, em partes.",
        True,
        ("id",),
        id=number("Id mostrado por listar_cadernos"),
        inicio=number("Posição em que a leitura começa, dita no fim da parte anterior"),
    ),
    tool(
        "anotar_no_caderno",
        "Salva uma nota em um Caderno do Taskfy. O Caderno é criado se não existir.",
        False,
        ("caderno", "titulo", "texto"),
        caderno=text("Nome do Caderno"),
        titulo=text("Título da nota"),
        substituir=flag("Verdadeiro troca a nota que já tem esse título"),
        texto=text("Conteúdo em Markdown"),
    ),
    tool("listar_baralhos", "Lista os baralhos de cartões de estudo e quantos há para revisar hoje.", True),
    tool(
        "criar_cartoes",
        "Adiciona cartões de estudo a um baralho do Taskfy, criado se não existir. Cartões repetidos são ignorados.",
        False,
        ("baralho", "cartoes"),
        baralho=text("Nome do baralho"),
        cartoes={
            "type": "array",
            "maxItems": 200,
            "items": {
                "type": "object",
                "properties": {"frente": text("Pergunta"), "verso": text("Resposta")},
                "required": ["frente", "verso"],
            },
        },
    ),
    tool("listar_livros", "Lista os livros da Estante, com id, pasta, coleção e progresso.", True, busca=text("Título, autor ou coleção"),
         estante=text("Só os desta pasta", *CATEGORIES.values())),
    tool(
        "ler_livro",
        "Lê o texto de um livro da Estante, em partes.",
        True,
        ("id",),
        id=number("Id mostrado por listar_livros"),
        inicio=number("Posição em que a leitura começa, dita no fim da parte anterior"),
    ),
    tool(
        "buscar_arquivos",
        "Procura arquivos nas pastas compartilhadas de todos os aparelhos do usuário e diz em qual aparelho cada um está.",
        True,
        busca=text("Palavras do nome"),
        tipo=text("Tipo de arquivo", *KINDS),
    ),
    tool("saude_do_computador", "Analisa este computador: disco, memória, bateria, temperatura e avisos.", True),
    # Below, what the open window does.
    tool("listar_musicas", "Lista as músicas da fila do Taskfy.", True, busca=text("Palavras do nome")),
    tool(
        "tocar_musica",
        "Toca uma música da fila do Taskfy pelo nome, ou continua a atual se nada for dito.",
        False,
        busca=text("Palavras do nome"),
    ),
    tool(
        "controlar_musica",
        "Pausa, troca ou muda o volume da música do Taskfy, ou como a fila toca.",
        False,
        ("acao",),
        acao=text("O que fazer", "pausar", "proxima", "anterior", "volume", "aleatorio", "repetir_lista", "repetir_musica"),
        volume=number("De 0 a 100, para a ação volume"),
        ligado=flag("Para as três últimas. Falso desliga"),
    ),
    tool(
        "ajustar_som",
        "Muda o volume geral do computador ou deixa o som mudo.",
        False,
        volume=number("De 0 a 100"),
        mudo={"type": "boolean", "description": "Liga ou desliga o mudo"},
    ),
    tool("listar_programas", "Lista os programas do menu Iniciar.", True, busca=text("Palavras do nome")),
    tool(
        "abrir_programa",
        "Abre um programa do menu Iniciar pelo nome.",
        False,
        ("nome",),
        nome=text("Nome do programa, como em listar_programas"),
    ),
    tool("listar_rotinas", "Lista as rotinas, que preparam o computador com programas, volume e papel de parede.", True),
    tool("usar_rotina", "Prepara o computador com uma rotina da pessoa.", False, ("nome",),
         nome=text("Nome da rotina, como em listar_rotinas")),  # fmt: skip
    tool("listar_janelas", "Lista as janelas abertas neste computador.", True),
    tool(
        "mostrar_janela",
        "Traz uma janela aberta para a frente, ou a minimiza.",
        False,
        ("nome",),
        nome=text("Palavras do título ou do programa, como em listar_janelas"),
        minimizar={"type": "boolean", "description": "Minimiza em vez de trazer para a frente"},
    ),
    tool(
        "fechar_janela",
        "Pede para uma janela aberta fechar. O programa ainda pode perguntar se deve salvar.",
        False,
        ("nome",),
        True,
        nome=text("Palavras do título ou do programa, como em listar_janelas"),
    ),
    tool("listar_jogos", "Lista os jogos da Steam e diz quais estão instalados.", True, busca=text("Palavras do nome")),
    tool(
        "abrir_jogo",
        "Abre um jogo da Steam instalado neste computador.",
        False,
        ("nome",),
        nome=text("Nome do jogo, como em listar_jogos"),
    ),
    tool("listar_papeis_de_parede", "Lista os papéis de parede do Wallpaper Engine.", True, busca=text("Palavras do nome")),
    tool(
        "trocar_papel_de_parede",
        "Troca o papel de parede pelo Wallpaper Engine, ou o controla. Sem nome nem ação, sorteia um.",
        False,
        nome=text("Nome, como em listar_papeis_de_parede"),
        acao=text("Para o que está em uso", *WALLPAPER_ACTIONS),
        monitor=number("Qual monitor. O normal é 1"),
    ),
    tool(
        "foco",
        "Controla o cronômetro de foco do Taskfy.",
        False,
        ("acao",),
        acao=text("O que fazer. ver mostra as sessões recentes", "iniciar", "pausar", "continuar", "parar", "ver"),
        minutos=number("Duração, ao iniciar"),
        tarefa=number("Id da tarefa em que focar, ao iniciar"),
    ),
    tool("abrir_tela", "Mostra uma tela do Taskfy no computador.", False, ("tela",), tela=text("Tela", *SCREENS)),
    tool("listar_aparelhos", "Lista os aparelhos do usuário e diz quais estão ligados agora.", True),
    tool("tocar_celular", "Faz o celular do usuário tocar bem alto para ele achar, ou parar de tocar.", False,
         parar=flag("Verdadeiro para parar")),
    tool("copiar_para_o_celular", "Deixa um texto ou link copiado no celular do usuário, pronto para colar.", False, ("texto",),
         texto=text("O que copiar")),
    tool(
        "baixar_arquivo",
        "Copia para este computador um arquivo que está em outro aparelho do usuário.",
        False,
        ("nome",),
        nome=text("Nome completo do arquivo, como em buscar_arquivos"),
    ),
    tool(
        "abrir_arquivo",
        "Abre no Windows um livro, música, vídeo, imagem ou documento das pastas compartilhadas deste computador.",
        False,
        ("nome",),
        nome=text("Nome completo do arquivo, como em buscar_arquivos"),
    ),
    tool("abrir_site", "Abre um site no navegador do usuário.", False, ("endereco",), online=True,
         endereco=text("Endereço completo, começando com https://")),
    tool("abrir_livro", "Abre um livro da Estante para leitura no Taskfy.", False, ("id",),
         id=number("Id mostrado por listar_livros")),
    tool("assistir_anime", "Toca o próximo episódio de um anime, ou o episódio pedido.", False, ("anime",),
         anime=number("Id mostrado por listar_animes"), episodio=number("Número do episódio")),
    tool("mudar_aparencia", "Troca o tema e a cor de destaque do Taskfy. Sem nada, lista as opções.", False,
         tema=text("Nome do tema"), cor=text("Nome da cor")),
    tool("mudar_ajuste", "Muda um ajuste do Taskfy: liga, desliga ou dá um valor.", False, ("ajuste",),
         ajuste=text("Ajuste", *ADJUSTMENTS, *VALUES), ligado=flag("Verdadeiro para ligar"),
         valor=text("; ".join(f"{name}: {about}" for name, about in VALUES.items()))),
    tool(
        "energia",
        "Bloqueia, suspende, reinicia ou desliga o computador, ou cancela um desligamento em andamento. "
        "Reiniciar e desligar esperam 30 segundos. Use só quando o usuário pedir.",
        False,
        ("acao",),
        True,
        acao=text("O que fazer", *POWER_ACTIONS, "cancelar"),
    ),
    tool("mudar_voz", "Muda a voz com que você fala no computador e no celular. Só o que vier muda. Sem nada, conta como ela está.", False,
         velocidade=number("De 50 a 200 por cento. O normal é 100"), tom=number("De 0, grave, a 100, agudo. O normal é 50"),
         robo=number("De 0, quase uma pessoa, a 100, só máquina. O normal é 100")),
    *SCREEN,
    *MORE,
    *GOOGLE,
    *SCHEDULE,
    *STUDY,
    *CARE,
    *MANAGE,
    *HOUSE,
]  # fmt: skip
IN_WINDOW = frozenset(
    ("listar_musicas", "tocar_musica", "controlar_musica", "ajustar_som", "listar_programas", "abrir_programa")
    + ("listar_janelas", "mostrar_janela", "fechar_janela", "listar_jogos", "abrir_jogo")
    + ("listar_papeis_de_parede", "trocar_papel_de_parede", "foco", "abrir_tela", "energia")
    + ("listar_aparelhos", "baixar_arquivo", "abrir_arquivo", "abrir_site", "abrir_livro", "assistir_anime", "usar_material")
    + ("mudar_aparencia", "mudar_ajuste", "listar_rotinas", "usar_rotina", "tocar_celular", "copiar_para_o_celular")
    + ("ver_tela", "usar_mouse", "usar_teclado")
    + HOUSE_NAMES
)
# These change nothing that is lost, so Claude Code does not stop to ask. The others wait for the user's yes.
# A routine asks when it touches the microphone, a recording or the house: see `AgentService._may`.
HARMLESS = (
    "tocar_musica", "controlar_musica", "ajustar_som", "abrir_programa", "mostrar_janela", "abrir_jogo",
    "trocar_papel_de_parede", "foco", "abrir_tela", "abrir_livro", "assistir_anime", "mudar_aparencia",
    "tocar_celular", "mudar_voz", "lembrar",
)  # fmt: skip
# What a password in Finanças closes to every AI.
OF_MONEY = {
    "ver_financas", "lancar_dinheiro", "criar_conta_a_pagar", "marcar_conta_paga", "criar_meta", "guardar_na_meta",
    "ver_patrimonio", "anotar_patrimonio", "atualizar_patrimonio", "editar_financas", "importar_extrato",
}  # fmt: skip
MONEY_DELETABLE = {"conta_a_pagar", "meta", "patrimonio", "lancamento", "guardado", "movimento"}
FREE = tuple(tool["name"] for tool in TOOLS if tool["annotations"]["readOnlyHint"]) + HARMLESS + STUDY_HARMLESS


class ToolBox(MoreTools, GoogleTools, NoteTools, StudyTools, CareTools, ScheduleTools, ManageTools):
    def __init__(self, services, window: Callable[[str, dict], str] | None = None):
        self.services = services
        self._window = window or bridge.ask

    def call(self, name: str, arguments: dict) -> str:
        if name not in {tool["name"] for tool in TOOLS}:
            raise ValidationError(f"Ferramenta desconhecida: {name}")
        if (name in OF_MONEY or (name == "apagar" and arguments.get("tipo") in MONEY_DELETABLE)) and self.services.money_lock.on():
            raise ValidationError(AI_REFUSED)  # Also while the person has the page open.
        if name in IN_WINDOW:
            return self._window(name, arguments)
        return getattr(self, name)(**arguments)

    def mudar_voz(self, velocidade: int | None = None, tom: int | None = None, robo: int | None = None) -> str:
        voice = self.services.voice_service
        asked = {name: int(value) for name, value in (("speed", velocidade), ("pitch", tom), ("robot", robo)) if value is not None}
        if asked:
            voice.set_tone(replace(voice.tone(), **asked))
        tone = voice.tone()
        return f"Velocidade {tone.speed}%, tom {tone.pitch}, robô {tone.robot}."

    def listar_tarefas(self, busca: str = "", situacao: str = "abertas") -> str:
        tasks = self.services.task_service.list_tasks(search=busca or None, sort_by="due")
        closed = {"done", "archived"}
        if situacao != "todas":
            tasks = [task for task in tasks if (task.status in closed) == (situacao == "concluidas")]
        lines = []
        for task in tasks[:100]:
            due = format_due(task)
            lines.append(f"{task.id}. {task.title} [{task.status}]" + (f", prazo {due}" if due else ""))
        return "\n".join(lines) or "Nenhuma tarefa encontrada."

    def criar_tarefa(self, texto: str, descricao: str = "") -> str:
        parsed = parse_quick_task(
            texto,
            categories=self.services.category_service.list_categories(),
            priorities=self.services.priority_service.list_priorities(),
        )
        task = self.services.task_service.create_task(parsed.payload() | {"description": descricao})
        return f"Tarefa {task.id} criada: {task.title}" + (f" ({', '.join(parsed.chips)})" if parsed.chips else "")

    def concluir_tarefa(self, id: int) -> str:  # noqa: A002
        service = self.services.task_service
        before = service.get(int(id)).status
        title = service.complete_task(int(id)).title
        note = service.gym_note(int(id)) if before != "done" else ""
        return f"Tarefa concluída: {title}" + (f". {note}" if note else "")

    def reagendar_tarefa(self, id: int, dia: str) -> str:  # noqa: A002
        task = self.services.task_service.reschedule(int(id), date.fromisoformat(dia) if dia.strip() else None)
        due = format_due(task)
        return f"{task.title}: " + (f"prazo {due}" if due else "sem prazo")

    # Study

    def listar_cadernos(self) -> str:
        service = self.services.notebook_service
        lines = []
        for item in service.list_notebooks():
            sources = ", ".join(source.title for source in service.sources(item.id) if source.for_ai)
            lines.append(f"{item.id}. {item.name}: {sources or 'sem fontes'}")
        return "\n".join(lines) or "Nenhum Caderno ainda."

    def ler_caderno(self, id: int, inicio: int = 0) -> str:  # noqa: A002
        service = self.services.notebook_service
        notebook = service.get(int(id))
        parts = [f"[{item.title}{', ' + item.place if item.place else ''}] {item.text}" for item in service.passages(notebook.id, for_ai=True)]
        parts += [f"[Nota: {entry.title}] {entry.body}" for entry in service.entries(notebook.id, for_ai=True)]
        return part("\n\n".join(parts) or "Este Caderno está vazio.", inicio)

    def anotar_no_caderno(self, caderno: str, titulo: str, texto: str, substituir: bool = False) -> str:
        service = self.services.notebook_service
        name = " ".join(caderno.split())
        found = next((item for item in service.list_notebooks() if item.name.casefold() == name.casefold()), None)
        notebook = found or service.create(name)
        old = None
        if substituir:
            notes = [item for item in service.entries(notebook.id, for_ai=True) if item.kind == "note" and item.title.casefold() == titulo.strip().casefold()]
            if len(notes) != 1:
                raise ValidationError(f"Há {len(notes)} notas com esse título neste Caderno.")
            old = notes[0].id
        service.save_note(notebook.id, titulo, texto, old)
        return f"Nota “{titulo}” salva no Caderno {notebook.name}" + ("." if found else ", que foi criado agora.")

    def listar_baralhos(self) -> str:
        decks = self.services.flashcard_service.list_decks()
        lines = [f"{deck.name}: {deck.card_count} cartões, {deck.due_count} para revisar" for deck in decks]
        return "\n".join(lines) or "Nenhum baralho ainda."

    def criar_cartoes(self, baralho: str, cartoes: list[dict]) -> str:
        pairs = [(str(item.get("frente", "")).strip(), str(item.get("verso", "")).strip()) for item in cartoes[:200]]
        pairs = [pair for pair in pairs if all(pair)]
        if not pairs:
            raise ValidationError("Cada cartão precisa de frente e verso.")
        deck, added = self.services.flashcard_service.import_cards(baralho.strip(), pairs)
        return f"{added} cartões adicionados ao baralho {deck.name}."

    def listar_livros(self, busca: str = "", estante: str = "") -> str:
        books = self.services.book_service.list_books(search=busca or None)
        if estante:
            books = [book for book in books if CATEGORIES[category_of(book)] == estante]
        lines = [
            f"{book.id}. {book.title}" + (f", de {book.author}" if book.author else "") + f" ({' › '.join(filter(None, (CATEGORIES[category_of(book)], book.collection)))}, {book.progress_percent}%)"
            for book in books[:100]
        ]
        if len(books) > 100:
            lines.append(f"e mais {len(books) - 100}. Use a busca.")
        return "\n".join(lines) or "Nenhum livro encontrado."

    def ler_livro(self, id: int, inicio: int = 0) -> str:  # noqa: A002
        return part(self.services.book_service.read_text(int(id), None), inicio)

    # Files and computer

    def buscar_arquivos(self, busca: str = "", tipo: str = "") -> str:
        link = self.services.link
        names = {device.device_id: device.name for device in link.devices()}
        items = self.services.material_service.open_to_ai(link.library.items(search=busca, kind=KINDS.get(tipo, "")))
        lines = []
        for item in items[:80]:
            places = [f"este computador ({c.path})" if c.path else names.get(c.device_id, "outro aparelho") for c in item.copies]
            lines.append(f"{item.name}, {item.size / 1e6:.1f} MB: {'; '.join(places)}")
        if len(items) > 80:
            lines.append(f"(e mais {len(items) - 80})")
        return "\n".join(lines) or "Nenhum arquivo encontrado nas pastas compartilhadas."

    def saude_do_computador(self) -> str:
        checks = health.evaluate(probe.collect())
        return "\n".join([health.summary(checks), *(f"- {check.title}: {check.value}. {check.advice}".rstrip(" .") for check in checks)])


def needs_yes(name: str) -> bool:
    """Whether the open window is asked before the tool runs. It knows the mode, and what the person already allowed."""
    return name not in FREE


# What is asked for most. Claude reads these with the conversation, and looks for the others when it needs them.
AT_HAND = {"listar_tarefas", "criar_tarefa", "concluir_tarefa", "abrir_tela", "abrir_programa", "tocar_musica", "controlar_musica", "foco"}


def tools_at_hand() -> list[dict]:
    return [item | {"_meta": {"anthropic/alwaysLoad": True}} if item["name"] in AT_HAND else item for item in TOOLS]


def respond(message: dict, call: Callable[[str, dict], str], tools: list[dict] | None = None) -> dict | None:
    """Answer one JSON-RPC message. Notifications have no answer."""
    if "id" not in message:
        return None
    method, params = message.get("method"), message.get("params") or {}
    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion") or "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "taskfy", "version": __version__},
        }
    elif method == "tools/list":
        result = {"tools": tools or TOOLS}
    elif method == "ping":
        result = {}
    elif method == "tools/call":
        failed = False
        try:
            text = call(str(params.get("name")), params.get("arguments") or {})
        except (TaskfyError, TypeError, ValueError, OSError) as exc:
            text, failed = str(exc), True
        content = [{"type": "text", "text": text}]
        if not failed and text.startswith(IMAGE):
            data, _line, text = text.removeprefix(IMAGE).partition("\n")
            content = [{"type": "image", "data": data, "mimeType": "image/jpeg"}, {"type": "text", "text": text}]
        result = {"content": content, "isError": failed}
    else:
        error = {"code": -32601, "message": "Método não encontrado."}
        return {"jsonrpc": "2.0", "id": message["id"], "error": error}
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def _streams():
    """The pipes of this process. The windowed executable has them, but leaves sys.stdin empty."""
    if sys.stdin is not None and sys.stdout is not None:
        return sys.stdin.buffer, sys.stdout.buffer
    import ctypes
    import msvcrt

    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    source = msvcrt.open_osfhandle(kernel.GetStdHandle(-10), os.O_RDONLY)
    target = msvcrt.open_osfhandle(kernel.GetStdHandle(-11), os.O_WRONLY)
    return os.fdopen(source, "rb"), os.fdopen(target, "wb")


def main() -> int:
    from taskfy.app.bootstrap import build_services

    source, target = _streams()
    toolbox: list[ToolBox] = []

    def call(name: str, arguments: dict) -> str:
        if not toolbox:
            toolbox.append(ToolBox(build_services(AppConfig.load())))
        if os.environ.get(bridge.QUESTIONS) and needs_yes(name):
            bridge.ask(name, arguments, bridge.QUESTIONS)  # Refused, it raises, and nothing is done.
        return toolbox[0].call(name, arguments)

    for line in source:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        answer = respond(message, call) if isinstance(message, dict) else None
        if answer is not None:
            target.write(json.dumps(answer, ensure_ascii=False).encode() + b"\n")
            target.flush()
    return 0
