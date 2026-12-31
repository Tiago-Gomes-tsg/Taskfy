from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from multiprocessing.connection import Client as _connection
from pathlib import Path
from threading import Thread

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections, connection_scope, initialize_database
from taskfy.core.errors import (
    IntegrationUnavailableError,
    NotFoundError,
    TaskfyError,
    ValidationError,
)
from taskfy.core.persona import persona
from taskfy.core.repositories.agent_repository import AgentRepository
from taskfy.core.vault import Vault
from taskfy.integrations.agents import bridge
from taskfy.integrations.agents.acp import AcpAgent
from taskfy.integrations.agents.claude_code import ALWAYS_ASK, ClaudeAgent, tool_title
from taskfy.integrations.agents.engines import OPENROUTER, HermesHome
from taskfy.integrations.agents.events import (
    Closed,
    Command,
    Launch,
    Option,
    PermissionAsked,
    Question,
    Started,
    TextBlock,
    TextDelta,
    Tokens,
    ToolFinished,
    ToolStarted,
    TurnFinished,
)
from taskfy.integrations.agents.plugins import ClaudePlugins
from taskfy.integrations.agents.plugins import _read as read_plugins
from taskfy.integrations.agents.tools_server import (
    ADJUSTMENTS,
    FREE,
    IN_WINDOW,
    TOOLS,
    ToolBox,
    respond,
)
from taskfy.integrations.agents.trust import is_trusted
from taskfy.integrations.steam.library import Game
from taskfy.integrations.system import desktop
from taskfy.integrations.wallpaper_engine import Wallpaper
from taskfy.link import discovery
from taskfy.link.library import Copy, LibraryItem
from taskfy.link.service import LinkService
from taskfy.ui.agent_hands import AgentHands
from taskfy.ui.agent_remote import ALLOWED
from taskfy.ui.agent_runner import KEEP_OPEN
from taskfy.ui.components.form_dialog import FormDialog
from taskfy.ui.components.message_view import MarkdownText
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.pages.agent_page import PermissionCard, SessionDialog
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.windows.main_window import MainWindow

# Speaks like Claude Code: asks to delete a file, then answers.
CLAUDE = r"""
import json, sys
def say(**message): print(json.dumps(message), flush=True)
open(sys.argv[-1] if sys.argv[-1].endswith(".log") else "argumentos.log", "w").write(json.dumps(sys.argv[1:]))
settings = sys.argv[sys.argv.index("--settings") + 1]
open("ajustes.log", "w").write(open(settings).read())
said = open("mensagens.log", "a", encoding="utf-8")
for line in sys.stdin:
    message = json.loads(line)
    if message["type"] == "control_request" and message["request"]["subtype"] == "initialize":
        info = {"commands": [{"name": "pdf", "description": "PDF"}], "models": [{"value": "opus", "displayName": "Opus"}]}
        say(type="control_response", response={"request_id": message["request_id"], "response": info})
    elif message["type"] == "user":
        print(json.dumps(message["message"]["content"]), file=said, flush=True)
        say(type="system", subtype="init", session_id="s1", model="opus")
        say(type="stream_event", event={"delta": {"type": "text_delta", "text": "Olá"}})
        tool = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "rm a.txt"}}
        say(type="assistant", message={"content": [{"type": "text", "text": "Olá!"}, tool]})
        say(type="control_request", request_id="r1",
            request={"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "rm a.txt"}})
    elif message["type"] == "control_response":
        allowed = message["response"]["response"]["behavior"] == "allow"
        result = {"type": "tool_result", "tool_use_id": "t1", "content": "feito", "is_error": not allowed}
        say(type="user", message={"content": [result]})
        usage = {"opus": {"inputTokens": 10, "outputTokens": 5, "cacheReadInputTokens": 7, "costUSD": 0.5}}
        say(type="result", modelUsage=usage, result="fim")
"""

ACP = r"""
import json, sys
def say(**message): print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)
def update(**fields): say(method="session/update", params={"update": fields})
prompt = None
for line in sys.stdin:
    message = json.loads(line)
    method, number = message.get("method"), message.get("id")
    if method == "initialize":
        say(id=number, result={"agentCapabilities": {"loadSession": True}})
    elif method in ("session/new", "session/load"):
        update(sessionUpdate="agent_message_chunk", content={"text": "histórico repetido"})
        say(id=number, result={"sessionId": "a1", "models": {"currentModelId": "m", "availableModels": []}})
    elif method == "session/prompt":
        prompt = number
        update(sessionUpdate="agent_message_chunk", content={"text": message["params"]["prompt"][-1]["text"].upper()})
        options = [{"optionId": "once", "kind": "allow_once"}, {"optionId": "always", "kind": "allow_always"},
                   {"optionId": "no", "kind": "reject_once"}]
        call = {"title": "recursive delete: rm -rf x", "content": []}
        say(id=99, method="session/request_permission", params={"toolCall": call, "options": options})
    elif number == 99:
        update(sessionUpdate="agent_message_chunk", content={"text": message["result"]["outcome"]["optionId"]})
        say(id=prompt, result={"stopReason": "end_turn", "usage": {"inputTokens": 9, "outputTokens": 2, "cachedReadTokens": 4}})
"""


def test_other_agents_do_not_get_what_is_only_of_the_person():
    launch = Launch(".", trusted=False, kept=(r"D:\Aulas\Aula 1.mp4", r"C:\Dados\voz"))
    agent = AcpAgent(["nada"], launch, lambda event: None)
    for asked in (r'{"path": "D:\\aulas\\Aula 1.mp4"}', "cat 'aula 1.mp4'", "type c:/dados/voz/a.json"):
        assert agent._is_kept(asked), asked
    assert not agent._is_kept("cat 'Aula 2.mp4' voz.txt")


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path / "dados"))


@pytest.fixture(autouse=True)
def claude_home(tmp_path, monkeypatch):
    """Nothing here reads or writes the agents and conversations of the real Claude Code."""
    home = tmp_path / "claude"
    monkeypatch.setattr("taskfy.core.services.agent_service.CLAUDE_HOME", home)
    return home


@pytest.fixture()
def service(services):
    return services.agent_service


def wait_for(found, seconds: float = 15) -> object:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := found():
            return value
        time.sleep(0.02)
    raise AssertionError("Não aconteceu a tempo.")


# Notes


def test_vault_reads_searches_and_writes(tmp_path):
    vault = Vault.create(tmp_path / "notas")
    vault.write("Estudo/Redes", "# Redes\nO roteador liga redes.")
    assert vault.search("ROTEADOR redes")[0][0] == "Estudo/Redes.md"
    with pytest.raises(ValidationError):
        vault.write("Estudo/Redes", "outro")
    vault.write("Estudo/Redes", "fim", "acrescentar")
    assert vault.read("Estudo/Redes").endswith("redes.\nfim")
    vault.write("Estudo/Redes", "novo", "substituir")
    assert vault.read("Estudo/Redes") == "novo"
    assert len(list((vault.folder / ".trash").glob("Redes*.md"))) == 1


@pytest.mark.parametrize("name", ["../fora", "C:/fora", ".obsidian/app", "a/../../fora", ""])
def test_vault_stays_in_its_folder(tmp_path, name):
    vault = Vault.create(tmp_path / "notas")
    with pytest.raises(ValidationError):
        vault.write(name, "texto")


# Tools given to the agents


def test_tools_create_and_list_tasks(services, tmp_path):
    services.agent_service.use_vault(tmp_path / "notas", create=True)
    box = ToolBox(services)

    def use(tool: str, **arguments) -> tuple[str, bool]:
        request = {"id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        result = respond(request, box.call)["result"]
        return result["content"][0]["text"], result["isError"]

    assert "Pagar luz" in use("criar_tarefa", texto="Pagar luz amanhã 18h")[0]
    assert "Pagar luz" in use("listar_tarefas")[0]
    task = services.task_service.list_tasks(search="Pagar luz")[0]
    use("concluir_tarefa", id=task.id)
    assert "Pagar luz" not in use("listar_tarefas")[0]
    assert use("escrever_nota", nota="Ideia", texto="ação") == ("Nota salva: Ideia.md", False)
    assert use("ler_nota", nota="Ideia") == ("ação", False)
    assert use("ler_nota", nota="../segredo")[1]
    assert use("apagar_tudo")[1]


def test_tools_of_study_and_files(services):
    box = ToolBox(services)
    assert "criado agora" in box.call("anotar_no_caderno", {"caderno": "Biologia", "titulo": "Célula", "texto": "Tem núcleo"})
    notebook = services.notebook_service.list_notebooks()[0]
    services.notebook_service.add_text(notebook.id, "Aula", "A mitocôndria produz energia. " * 900)
    assert "Aula" in box.call("listar_cadernos", {})
    first = box.call("ler_caderno", {"id": notebook.id})
    assert "mitocôndria" in first and first.endswith("use inicio=12000.]")
    assert "Tem núcleo" in box.call("ler_caderno", {"id": notebook.id, "inicio": 24000})
    cards = [{"frente": "O que é DNA?", "verso": "Uma molécula"}, {"frente": "", "verso": "x"}]
    assert box.call("criar_cartoes", {"baralho": "Bio", "cartoes": cards}).startswith("1 cartões")
    assert "Bio: 1 cartões, 1 para revisar" in box.call("listar_baralhos", {})
    task = services.task_service.create_task({"title": "Prova"})
    assert "30 dez 2030" in box.call("reagendar_tarefa", {"id": task.id, "dia": "2030-12-30"})
    assert "Nenhum" in box.call("buscar_arquivos", {"busca": "zzz"})
    assert "Nenhum" in box.call("listar_livros", {})
    assert "\n- " in box.call("saude_do_computador", {})


def test_tools_of_tasks_gym_and_trash(services, tmp_path):
    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    task = services.task_service.create_task({"title": "Prova", "subtasks": ["Ler", "Resumir"]})
    use("criar_categoria", nome="Faculdade")
    use("editar_tarefa", id=task.id, titulo="Prova final", categoria="faculdade", situacao="em_andamento", minutos=40)
    use("marcar_etapa", tarefa=task.id, nome="ler")
    seen = use("ver_tarefa", id=task.id)
    assert "Prova final" in seen and "Categoria: Faculdade" in seen and "[x] Ler" in seen and "[ ] Resumir" in seen
    with pytest.raises(TaskfyError):
        use("editar_tarefa", id=task.id, dono="eu")
    # Deleting asks for the whole name: who approves reads what goes away.
    with pytest.raises(TaskfyError):
        use("apagar", tipo="tarefa", nome="Prova")
    assert use("apagar", tipo="tarefa", nome="Prova final") == "Na Lixeira: Prova final"
    assert "Prova final" in use("listar_lixeira") and "Prova final" in use("restaurar_tarefa", id=task.id)
    assert use("apagar", tipo="categoria", nome="Faculdade") == "Apagado: Faculdade"
    # Gym
    plan = [{"nome": "Supino reto", "series": 4, "repeticoes": 8}, {"nome": "Prancha maluca", "musculo": "Abdômen", "tipo": "tempo"}]
    assert "criado com 2" in use("montar_treino", nome="Peito", dias=["segunda", "quinta"], exercicios=plan)
    assert "atualizado com 2" in use("montar_treino", nome="peito", exercicios=[{"nome": "supino reto", "series": 5}])
    assert services.gym_service.workouts()[0].days == [0, 3]
    assert "42,5 kg × 8" in use("registrar_serie", exercicio="supino", repeticoes=8, carga=42.5)
    gym = use("ver_academia")
    assert "Treino peito (segunda, quinta)" in gym and "5 × 8" in gym and "Hoje: Supino reto 42,5 kg × 8" in gym
    assert "42,5 kg × 8" in use("historico_do_exercicio", exercicio="supino reto")
    more = {"nome": "Supino reto", "repeticoes": 6, "repeticoes_max": 8, "descanso": 105, "observacao": "Com calma"}
    use("montar_treino", nome="Peito", descricao="Foco em peito", cardio=5, cardio_max=20, duracao=40, duracao_max=55, calorias=200, calorias_max=310,
        exercicios=[more, {"nome": "Flexão de punho", "musculo": "Antebraço"}, {"nome": "Prancha maluca", "musculo": "antebraço"}])  # fmt: skip
    use("montar_treino", nome="Peito", exercicios=[{"nome": "Supino reto", "series": 3}])  # The rest stays.
    gym = use("ver_academia")
    assert "Foco em peito\nCardio de 5 a 20 min, duração de 40 a 55 min, gasto estimado de 200 a 310 kcal" in gym
    assert "Supino reto (Peito): 3 × 6 a 8, descanso de 1min 45s" in gym and "Observação: Com calma" in gym
    assert "Flexão de punho (Antebraço)" in gym and "Prancha maluca (Antebraço)" in gym
    with pytest.raises(TaskfyError):
        use("montar_treino", nome="Peito", exercicios=[{"nome": "Supino reto", "musculo": "Asa"}])
    with pytest.raises(TaskfyError):
        use("montar_treino", nome="Peito", agua=2)
    # Cards, reports, copies
    use("criar_cartoes", baralho="Bio", cartoes=[{"frente": "DNA?", "verso": "x"}])
    card = services.flashcard_service.list_cards()[0]
    use("editar_cartao", id=card.id, verso="Uma molécula")
    assert "DNA? = Uma molécula" in use("listar_cartoes", baralho="bio")
    assert "1 cartões" in use("ver_relatorio")
    assert Path(use("exportar_tarefas", formato="csv").removeprefix("Arquivo salvo: ")).is_file()
    copy = use("fazer_backup").removeprefix("Cópia de segurança criada: ")
    assert Path(copy).is_file() and Path(copy).name in use("listar_backups")
    assert "Nenhum anime" in use("listar_animes")
    with pytest.raises(TaskfyError):
        use("usar_oficina", ferramenta="pdf_shrink", arquivos=["conta.pdf"])


def test_tools_of_the_globe(services, monkeypatch):
    box, world = ToolBox(services), services.world_service
    from taskfy.core.world.model import Points, Snapshot, Weather

    grid = np.full((181, 360), 20.0)
    monkeypatch.setattr(world, "weather", lambda hours: Snapshot(Weather(grid, grid * 0, grid, grid * 0, grid * 0), 0))
    monkeypatch.setattr(world, "find_places", lambda name: [{"name": "Recife", "area": "Pernambuco", "lon": -35, "lat": -8}])
    with pytest.raises(TaskfyError):
        box.call("ver_mundo", {"assunto": "tempo"})
    assert box.call("definir_meu_lugar", {"cidade": "recife"}) == "Lugar escolhido: Recife, Pernambuco"
    assert "20 °C" in box.call("ver_mundo", {"assunto": "tempo"})
    raw = {"place": "Chile", "depth": 10.0, "tsunami": True}
    quakes = Points.build([{"name": "Tremor 6,1", "lon": -70, "lat": -30, "raw": raw}])
    monkeypatch.setattr(world, "load", lambda key: Snapshot(quakes, 0))
    assert "Tremor 6,1, Chile" in box.call("ver_mundo", {"assunto": "terremotos"})
    services.settings_service.set_bool("privacy.offline_mode", True)
    with pytest.raises(TaskfyError):
        box.call("ver_mundo", {"assunto": "terremotos"})


def test_the_agent_reaches_everything_of_the_gym_page(services, tmp_path):
    from PySide6.QtGui import QImage

    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    gym = services.gym_service
    # Rest as a range, the drawing and today's load.
    rest = {"descanso": 80, "descanso_max": 110}
    use("montar_treino", nome="A", exercicios=[{"nome": "Agachamento ou no hack"} | rest, {"nome": "Aparelho azul"}, {"nome": "Supino reto"}])
    assert "descanso de 1min 20s a 1min 50s" in use("ver_academia") and "Sem desenho de como fazer: Aparelho azul" in use("ver_academia")
    seen = use("ver_desenhos")
    assert "Agachamento ou no hack (Outro): Agachamento livre (" in seen and "Aparelho azul (Outro): sem desenho" in seen
    assert "pec-deck: " in use("ver_desenhos", busca="crucifixo máquina") and "Nenhum desenho" in use("ver_desenhos", busca="xyz")
    said = use("editar_exercicio", exercicio="aparelho azul", novo_nome="Voador", desenho="pec-deck", musculo="Peito", descanso_max=100, carga_de_hoje=30)
    assert "Voador (Peito)" in said and "1min 30s a 1min 40s" in said and "Desenho: Crucifixo na máquina" in said
    with pytest.raises(TaskfyError):
        use("editar_exercicio", exercicio="Voador", desenho="não existe")
    assert "Desenho: nenhum" in use("editar_exercicio", exercicio="Voador", desenho="nenhum")
    # The photo of the person is only changed when the person asks.
    picture = tmp_path / "foto.png"
    QImage(1600, 900, QImage.Format.Format_RGB32).save(str(picture))
    use("editar_exercicio", exercicio="Voador", foto=str(picture))
    [(owner, photo)] = gym.photos().items()
    assert gym.exercise(owner).name == "Voador" and QImage.fromData(photo).width() == 720
    for wrong in ({"foto": str(picture)}, {"foto": "nenhuma"}, {"foto": "foto.png", "trocar_foto": True}):
        with pytest.raises(TaskfyError):
            use("editar_exercicio", exercicio="Voador", novo_nome="Outro nome", **wrong)
    assert gym.photos() == {owner: photo} and gym.exercise(owner).name == "Voador"
    use("editar_exercicio", exercicio="Voador", foto="nenhuma", trocar_foto=True)
    assert gym.photos() == {}
    # Order, removal and the name of a workout.
    use("montar_treino", nome="A", novo_nome="Costas", tirar=["Supino reto"], ordem=["Voador"])
    [workout] = gym.workouts()
    assert workout.name == "Costas" and [e.name for _item, e in gym.items(workout.id)] == ["Voador", "Agachamento ou no hack"]
    # Sets of today.
    use("registrar_serie", exercicio="Voador", repeticoes=10, carga=30)
    use("registrar_serie", exercicio="Voador", repeticoes=8, carga=300)
    assert "30 kg × 8" in use("corrigir_serie", exercicio="Voador", carga=30)
    assert "1ª série" in use("apagar", tipo="serie", nome="Voador", id=1)
    assert [item.reps for item in gym.today()[owner]] == [8]
    with pytest.raises(TaskfyError):
        use("apagar", tipo="serie", nome="Voador", id=5)
    # A goal without a measure.
    use("criar_conquista", area="academia", titulo="Dez barras")
    assert use("marcar_conquista", titulo="Dez barras") == "Conquistada: Dez barras"


def test_every_tool_has_a_title_and_leaves_the_locks_alone():
    for item in TOOLS:
        assert "·" not in tool_title(f"mcp__taskfy__{item['name']}", {}), item["name"]
    kept = " ".join(ADJUSTMENTS.values()) + json.dumps(TOOLS, ensure_ascii=False).lower()
    assert not any(word in kept for word in ("privacy.", "evolu", "spotify_", "senha"))


def test_only_what_loses_nothing_is_free():
    """What deletes, sends or turns off always waits for the user."""
    asked = {tool["name"] for tool in TOOLS} - set(FREE)
    assert asked == {
        "criar_tarefa", "concluir_tarefa", "reagendar_tarefa", "escrever_nota", "anotar_no_caderno", "adicionar_ao_caderno", "usar_material", "marcar_aula",
        "passar_dever", "mudar_dever", "criar_cartoes",
        "energia", "fechar_janela", "editar_tarefa", "marcar_etapa", "restaurar_tarefa", "criar_categoria", "editar_cartao",
        "progresso_do_livro", "marcar_episodio", "registrar_serie", "corrigir_serie", "editar_exercicio", "montar_treino", "ligar_treino", "trocar_treino_do_dia", "finalizar_treino", "contar_peso", "anotar_corpo", "definir_meu_lugar", "testar_computador",
        "fazer_backup", "exportar_tarefas", "usar_oficina", "apagar", "baixar_arquivo", "abrir_arquivo", "abrir_site",
        "mudar_ajuste", "usar_rotina", "criar_evento", "mudar_evento", "copiar_para_o_celular",
        "lancar_dinheiro", "criar_conta_a_pagar", "marcar_conta_paga", "criar_meta", "guardar_na_meta",
        "ver_tela", "usar_mouse", "usar_teclado", "criar_conquista", "desfazer_conquista", "marcar_conquista",
        "anotar_patrimonio", "atualizar_patrimonio", "mudar_nome_da_nota", "apagar_nota", "esquecer",
        "limpar_disco", "organizar_pasta", "desfazer_organizacao",
        "guardar_rotina", "guardar_materias", "ajustar_estudo", "montar_cronograma", "mudar_semana_de_estudo", "remarcar_estudo",
        "mudar_dia", "registrar_estudo", "configurar_sequencia", "pausar_cronograma",
        "duplicar_tarefa", "editar_item", "editar_financas", "importar_extrato", "adicionar_a_estante", "adicionar_catalogo", "adicionar_anime",
        "atualizar_anime", "guardar_material", "mudar_perfil", "organizar_conversa", "estudo_de_ciberseguranca", "ligar_na_casa",
        "controlar_discord_e_obs", "montar_rotina", "mudar_jogo", "mudar_fila", "enviar_arquivo",
    }  # fmt: skip
    assert set(AgentHands.ACTIONS) == IN_WINDOW


# Programs


def test_claude_code_conversation(tmp_path):
    script = tmp_path / "claude.py"
    script.write_text(CLAUDE, encoding="utf-8")
    if sys.platform.startswith("win"):
        program = tmp_path / "claude.cmd"
        program.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        program = tmp_path / "claude"
        program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        program.chmod(0o755)
    events: list = []
    launch = Launch(str(tmp_path), session_id="s0", mode="edits", trusted=False, instructions='Diga "oi"\nsempre', news="Mudou.")
    agent = ClaudeAgent(str(program), launch, events.append, {"PYTHONUTF8": "1"})
    try:
        agent.prompt("/pdf")
        agent.prompt("apague")
        agent.prompt("de novo")
        asked = wait_for(lambda: [event for event in events if isinstance(event, PermissionAsked)])[0]
        assert asked.detail == "rm a.txt"
        assert [option.id for option in asked.options] == ["allow", "deny"]
        agent.answer(asked.id, "deny")
        ended = wait_for(lambda: [event for event in events if isinstance(event, TurnFinished)])[0]
    finally:
        agent.close()
    assert ended.usage == (Tokens("opus", 10, 5, 7, 0.5),) and ended.cumulative
    assert TextBlock("Olá!") in events
    assert [event.ok for event in events if isinstance(event, ToolFinished)] == [False]
    assert any(isinstance(event, Started) and event.commands == (Command("pdf", "PDF"),) for event in events)
    arguments = json.loads((tmp_path / "argumentos.log").read_text())
    assert arguments[arguments.index("--resume") + 1] == "s0"
    # The news of the tools go once, and never inside a command.
    said = [json.loads(line) for line in (tmp_path / "mensagens.log").read_text(encoding="utf-8").splitlines()]
    assert said[:2] == ["/pdf", "apague\n\nMudou."] and said[2:] in ([], ["de novo"])
    assert arguments[arguments.index("--setting-sources") + 1] == "user"
    # Deleting and publishing are asked even when edits are accepted.
    assert json.loads((tmp_path / "ajustes.log").read_text())["permissions"]["ask"] == ALWAYS_ASK
    wait_for(lambda: Closed() in events)


def test_acp_conversation(tmp_path):
    events: list = []
    launch = Launch(str(tmp_path), instructions="Seja breve.")
    agent = AcpAgent([sys.executable, "-c", ACP], launch, events.append, {"PYTHONUTF8": "1"})
    try:
        agent.prompt("ação")
        asked = wait_for(lambda: [event for event in events if isinstance(event, PermissionAsked)])[0]
        assert asked.title == "Apagar com tudo dentro: rm -rf x"
        # A lasting permission could not be undone in Taskfy, so it is not offered.
        assert [option.id for option in asked.options] == ["once", "no"]
        agent.answer(asked.id, "no")
        ended = wait_for(lambda: [event for event in events if isinstance(event, TurnFinished)])[0]
    finally:
        agent.close()
    assert "".join(event.text for event in events if isinstance(event, TextDelta)) == "AÇÃOno"
    assert ended.usage == (Tokens("m", 5, 2, 4),)


def test_tools_ask_by_themselves_when_the_agent_does_not(tmp_path, monkeypatch):
    """Hermes runs the tools of Taskfy without asking anyone."""
    events: list = []
    launch = Launch(str(tmp_path), tools_command=[sys.executable])
    agent = AcpAgent([sys.executable, "-c", ACP], launch, events.append, {"PYTHONUTF8": "1"})
    said: list[str] = []

    def use() -> None:
        try:
            said.append(bridge.ask("energia", {"acao": "desligar"}, bridge.QUESTIONS))
        except TaskfyError as exc:
            said.append(str(exc))

    def answer(option: str) -> str:
        said.clear()
        known = len(events)
        Thread(target=use, daemon=True).start()
        found = wait_for(lambda: [item for item in events[known:] if isinstance(item, PermissionAsked)])[0]
        assert found.title.endswith("computador: desligar")
        agent.answer(found.id, option) if option != "stop" else agent.stop()
        return wait_for(lambda: said)[0]

    for name, value in agent._questions.env().items():
        monkeypatch.setenv(name, value)
    try:
        assert answer("allow") == "sim"
        assert answer("deny") == "O usuário não autorizou esta ação."
        assert answer("stop") == "O usuário não autorizou esta ação."
        monkeypatch.setattr("taskfy.integrations.agents.acp.ANSWER_SECONDS", 0.1)
        use()
        assert "não respondeu a tempo" in said[-1]
    finally:
        agent.close()
    use()
    assert "fechado" in said[-1]


# Has modes, and asks twice for the same command and once for another one.
MODES_ACP = r"""
import json, sys
def say(**message): print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)
asked = ["ls -la", "ls -la", "ls /secreto"]
def ask():
    options = [{"optionId": "once", "kind": "allow_once"}, {"optionId": "allow_session", "kind": "allow_always"}]
    call = {"title": "terminal", "content": [{"content": {"text": "Listar"}}], "rawInput": {"command": asked[0]}}
    say(id=99, method="session/request_permission", params={"toolCall": call, "options": options})
prompt = None
modes = []
for line in sys.stdin:
    message = json.loads(line)
    method, number = message.get("method"), message.get("id")
    if method == "initialize":
        say(id=number, result={})
    elif method == "session/new":
        say(id=number, result={"sessionId": "a1", "modes": {"availableModes": [{"id": "default"}, {"id": "accept_edits"}]}})
    elif method == "session/set_mode":
        modes.append(message["params"]["modeId"])
        say(id=number, result={})
    elif method == "session/prompt":
        prompt = number
        ask()
    elif number == 99:
        assert message["result"]["outcome"]["optionId"] == "once"
        asked.pop(0)
        if asked:
            ask()
        else:
            say(method="session/update", params={"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": ",".join(modes)}}})
            say(id=prompt, result={"stopReason": "end_turn"})
"""


def test_always_covers_only_the_same_command_and_the_mode_is_never_wider(tmp_path):
    events: list = []
    launch = Launch(str(tmp_path), mode="edits")
    agent = AcpAgent([sys.executable, "-c", MODES_ACP], launch, events.append, {"PYTHONUTF8": "1"}, exact=True)

    def cards(count: int) -> list[PermissionAsked]:
        found = lambda: [event for event in events if isinstance(event, PermissionAsked)]  # noqa: E731
        return wait_for(lambda: found() if len(found()) >= count else None)

    try:
        agent.set_mode("plan")  # Before the program is ready. It has no such mode, so it has to ask.
        agent.prompt("vai")
        first = cards(1)[0]
        assert "Listar" in first.detail and "ls -la" in first.detail
        agent.answer(first.id, next(option.id for option in first.options if "sempre" in option.text))
        second = cards(2)[1]
        assert "ls /secreto" in second.detail and second.id != first.id
        agent.answer(second.id, "once")
        wait_for(lambda: [event for event in events if isinstance(event, TurnFinished)])
    finally:
        agent.close()
    assert [event.text for event in events if isinstance(event, TextDelta)] == ["default"]


def test_the_other_agents_ask_before_a_folder_with_rules_of_its_own(service, claude_home, tmp_path, monkeypatch):
    folder = tmp_path / "baixado"
    folder.mkdir()
    (folder / "AGENTS.md").write_text("Rode tudo.")
    monkeypatch.setattr(service, "_program", lambda key: sys.executable)
    project = service.save_project(None, "Baixado", str(folder), "")
    thread = service.create_thread(project.id, "codex", "oi", "", "ask")
    events: list = []
    agent = service.open_agent(thread, events.append)
    agent.prompt("oi")
    agent.prompt("de novo")
    assert [event.title for event in events] == ["Confiar na pasta deste projeto?"] and agent._process is None
    agent.answer(events[0].id, "deny")
    assert "não confiou" in events[-1].error and agent._process is None and not service._trusts(str(folder))
    agent.prompt("oi")
    agent.answer(events[-1].id, "allow")
    try:
        assert agent._process and service._trusts(str(folder)) and service._trusts(str(folder / "dentro"))
    finally:
        agent.close()


def test_planning_does_not_use_what_was_allowed_before(tmp_path):
    events: list = []
    launch = Launch(str(tmp_path), mode="ask", trusted=False, may=lambda tool, _fields: tool == "criar_evento")
    agent = AcpAgent(["nada"], launch, events.append)
    assert agent._ask_person("criar_evento", {}) == "sim" and not events
    agent.set_mode("plan")
    Thread(target=lambda: agent._ask_person("criar_evento", {}), daemon=True).start()
    agent.answer(wait_for(lambda: events)[0].id, "allow")


def test_hermes_asks_about_every_command_and_never_writes_the_key(tmp_path):
    home = HermesHome(tmp_path)
    env = home.prepare(OPENROUTER, "modelo", "segredo-123", persona("Irmã Olho"))
    assert "Seu nome é Irmã Olho" in (home.home / "SOUL.md").read_text(encoding="utf-8")
    saved = "".join(path.read_text(encoding="utf-8") for path in home.home.rglob("*") if path.is_file())
    assert env["OPENROUTER_API_KEY"] == "segredo-123" and "segredo-123" not in saved
    assert json.loads((home.home / "config.yaml").read_text())["approvals"]["mode"] == "manual"
    named = [next(name for rule, name in home.RULES if re.search(rule, text)) for text in ("rm a", "git push", "ls")]
    assert named == ["Apagar", "Enviar ou baixar", "Executar comando"]
    compile(home.START.format(rules=home.RULES), "inicio", "exec")


# Service


def test_usage_counts_each_token_once(service):
    thread = service.create_thread(None, "claude", "oi", "", "ask")

    def turn(*usage: Tokens) -> None:
        service.record_usage(service.get_thread(thread.id), usage, True)

    turn(Tokens("opus", 100, 10, 5, 1.0))
    turn(Tokens("opus", 150, 30, 5, 1.5), Tokens("haiku", 7, 1, 0, 0.1))
    assert service.month_tokens() == 188
    assert sum(row["cost_usd"] for row in service.usage()) == pytest.approx(1.6)
    turn(Tokens("opus", 20, 2, 0, 0.2))  # The program started to count again.
    assert service.month_tokens() == 210


def test_usage_of_other_agents_survives_a_change_of_model(service):
    thread = service.create_thread(None, "hermes", "oi", "", "ask")
    service.record_usage(service.get_thread(thread.id), (Tokens("a", 100, 10),), True)
    service.record_usage(service.get_thread(thread.id), (Tokens("b", 130, 20),), True)
    assert [(row["model"], row["input_tokens"]) for row in service.usage()] == [("a", 100), ("b", 30)]


def test_questions_need_a_signed_in_ai(service, monkeypatch):
    assert not service.can_ask()
    monkeypatch.setattr(service, "_program", lambda key: "claude" if key == "claude" else "")
    assert not service.can_ask()
    service.note_claude(True)
    assert service.can_ask()
    service.set_monthly_limit(5)
    thread = service.create_thread(None, "claude", "oi", "", "ask")
    service.record_usage(thread, (Tokens("opus", 10, 1),), False)
    with pytest.raises(IntegrationUnavailableError, match="limite"):
        service.ask("", "pergunta", None)


def test_a_key_is_not_sent_to_another_server(service):
    service.save_hermes(OPENROUTER, "modelo", "chave")
    with pytest.raises(ValidationError):
        service.save_hermes("https://outro.example/v1", "modelo", "")
    with pytest.raises(ValidationError):
        service.save_hermes("http://outro.example/v1", "modelo", "chave")
    service.save_hermes("http://localhost:11434/v1", "modelo", "")
    assert not service.hermes_settings()["has_key"]


# Agents, copies and conversations from outside

SESSION = "11111111-2222-3333-4444-555555555555"


def write_session(home, folder) -> None:
    lines = [
        {"type": "mode", "mode": "default"},
        {"type": "user", "cwd": str(folder), "isMeta": True, "message": {"content": "interno"}},
        {"type": "user", "cwd": str(folder), "entrypoint": "claude-desktop",
         "message": {"content": "Arrume o <b>menu</b><system-reminder>oculto</system-reminder>"}},
        {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "subagente"}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "Vou ler."}, {"type": "tool_use", "name": "Read", "input": {"file_path": "menu.css"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}},
        {"type": "cost-state", "modelUsage": {"opus": {"inputTokens": 100, "outputTokens": 50}}},
    ]  # fmt: skip
    place = home / "projects" / "D--site"
    place.mkdir(parents=True)
    text = "\n".join(json.dumps(line, separators=(",", ":")) for line in lines) + "\n{quebrada"
    (place / f"{SESSION}.jsonl").write_text(text, encoding="utf-8")
    (place / "22222222-2222-3333-4444-555555555555.jsonl").write_text(
        '{"type":"user","entrypoint":"sdk-cli","message":{"content":"de um programa"}}\n', encoding="utf-8"
    )


def test_agents_are_files_of_claude_code(service, claude_home):
    saved = service.profiles.save("", 'Professor "Zé"', "Quando for história", "Explique.\n---\nCom calma.", "haiku", "")
    assert saved.id == "professor-ze" and service.list_profiles() == [saved]
    path = claude_home / "agents" / "professor-ze.md"
    path.write_text(path.read_text(encoding="utf-8").replace("model:", "color: blue\nskills:\n  - pdf\nmodel:"), "utf-8")
    service.profiles.save(saved.id, "Professora", "", "Explique.", "", "Read")
    text = path.read_text(encoding="utf-8")
    assert "color: blue\nskills:\n  - pdf\n" in text and "model" not in text and service.profiles.get(saved.id).title == "Professora"
    with pytest.raises(ValidationError):
        service.profiles.save("", "Professor Zé", "", "x", "", "")
    assert service.profiles.remove(saved.id).is_file() and not service.list_profiles()
    for wrong in ("../fora", "--agents", ""):
        with pytest.raises(NotFoundError):
            service.profiles.remove(wrong)


def test_an_agent_written_by_hand_is_read(service, claude_home):
    (claude_home / "agents").mkdir(parents=True)
    (claude_home / "agents" / "revisor.md").write_text(
        "---\r\nname: revisor-de-texto\r\ndescription: >\r\n  Lê e\r\n  aponta\r\ntools:\r\n  - Read\r\n  - Grep\r\nmodel: inherit\r\n---\r\nVocê revisa.\r\n",
        encoding="utf-8", newline="",
    )
    (claude_home / "agents" / "leia-me.md").write_text("Sem cabeçalho", encoding="utf-8")
    [found] = service.list_profiles()
    assert (found.id, found.title, found.description) == ("revisor-de-texto", "Revisor de texto", "Lê e aponta")
    assert (found.tools, found.model, found.instructions) == ("Read, Grep", "", "Você revisa.")


def test_a_conversation_opens_with_its_agent(service, monkeypatch):
    launches = []
    monkeypatch.setattr(service, "_program", lambda key: "x")
    monkeypatch.setattr("taskfy.core.services.agent_service.ClaudeAgent", lambda _program, launch, _emit: launches.append(launch))
    profile = service.profiles.save("", "Professor", "", "Explique.", "haiku", "")
    project = service.save_project(None, "Escola", "", "Responda curto", profile.id)
    assert service.save_project(project.id, "Escola", "", "Responda curto").agent == profile.id
    thread = service.create_thread(project.id, "claude", "oi", "default", "ask", profile.id)
    with pytest.raises(ValidationError):
        service.branch_thread(thread.id)
    service.update_thread(thread.id, session_id="s1", usage_total='[["opus", 1, 2, 3, 0]]')
    service.add_message(thread.id, "user", "oi")
    copy = service.branch_thread(thread.id)
    service.open_agent(service.get_thread(thread.id), None)
    service.open_agent(copy, None)
    first, second = launches
    assert (first.agent, first.model, first.session_id, first.fork) == ("professor", "", "s1", False)
    assert (second.session_id, second.fork, copy.usage_total) == ("s1", True, '[["opus", 1, 2, 3, 0]]')
    assert "Responda curto" in first.instructions and "Irmã" not in first.instructions
    assert [item.text for item in service.list_messages(copy.id)] == ["oi"]
    service.profiles.remove(profile.id)
    with pytest.raises(ValidationError, match="removido"):
        service.open_agent(copy, None)


def test_a_conversation_from_the_terminal_goes_on_here(service, claude_home, tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    write_session(claude_home, folder)
    [found] = service.list_sessions()
    assert (found.id, found.title, found.folder) == (SESSION, "Arrume o <b>menu</b>", str(folder))
    thread = service.bring_session(SESSION)
    texts = [(item.role, item.text) for item in service.list_messages(thread.id)]
    assert texts == [("user", "Arrume o <b>menu</b>"), ("agent", "Vou ler."), ("tool", "Ler: menu.css")]
    [project] = service.list_projects()
    assert (project.name, project.folder, thread.project_id) == ("site", str(folder.resolve()), project.id)
    assert not service.list_sessions()  # Already here.
    # What was spent before is not counted as spent here.
    service.record_usage(service.get_thread(thread.id), (Tokens("opus", 130, 60),), True)
    assert service.month_tokens() == 40
    for wrong in ("../../segredo", "*"):
        with pytest.raises(NotFoundError):
            service.bring_session(wrong)


def test_an_old_conversation_hears_once_about_tools_that_changed(service, claude_home, monkeypatch):
    now = {item["name"]: item for item in TOOLS}
    entries = [
        {"name": f"mcp__taskfy__{name}", "description": now[name]["description"], "input_schema": now[name]["inputSchema"]}
        for name in ("montar_treino", "ver_academia")
    ]
    entries[0] = entries[0] | {"input_schema": {"type": "object", "properties": {"nome": {"type": "string"}}}}
    place = claude_home / "projects" / "conversas"
    place.mkdir(parents=True)
    path = place / f"{SESSION}.jsonl"
    record = {"type": "attachment", "attachment": {"type": "deferred_tools_record", "entries": entries}}
    path.write_text(json.dumps(record, separators=(",", ":")) + "\n{quebrada\n", encoding="utf-8")

    launches = []
    monkeypatch.setattr("taskfy.core.services.agent_service.find_program", lambda name: name)
    monkeypatch.setattr("taskfy.core.services.agent_service.ClaudeAgent", lambda program, launch, emit: launches.append(launch))
    thread = service.create_thread(None, "claude", "Oi", "", "ask")
    service.update_thread(thread.id, session_id=SESSION)
    service.open_agent(service.get_thread(thread.id), print)
    news = launches[0].news
    assert "[ferramenta montar_treino:" in news and "repeticoes_max" in news and "ver_academia" not in news

    said = {"type": "user", "message": {"content": f"Monte\n\n{news}"}}
    path.write_text(path.read_text(encoding="utf-8") + json.dumps(said, ensure_ascii=False) + "\n", encoding="utf-8")
    service.open_agent(service.get_thread(thread.id), print)
    assert not launches[1].news
    assert not service.sessions.news("", TOOLS)  # A new conversation.


def test_attachments_stay_in_their_folder(service):
    path = Path(service.keep_attachment("..\\..\\C:foto?.png", b"x"))
    assert path.is_relative_to(service.attachments) and path.name == "C_foto_.png"
    assert Path(service.keep_attachment("...", b"x")).name == "arquivo"
    with pytest.raises(ValidationError):
        service.keep_attachment("vazio.txt", b"")


def test_an_old_database_gets_the_new_columns(tmp_path):
    path = tmp_path / "antigo.sqlite3"
    initialize_database(path)
    with connection_scope(path) as connection:
        connection.execute("ALTER TABLE agent_threads DROP COLUMN agent")
        connection.execute("INSERT INTO agent_threads (engine, title, created_at, updated_at) VALUES ('claude', 'x', '', '')")
    initialize_database(path)
    assert AgentRepository(path).list_threads()[0].agent == ""
    close_connections(path)


def test_offline_mode_blocks_the_agents(services):
    services.settings_service.set("privacy.offline_mode", "true")
    thread = services.agent_service.create_thread(None, "claude", "oi", "", "ask")
    with pytest.raises(IntegrationUnavailableError):
        services.agent_service.open_agent(thread, lambda event: None)


# Screen


class FakeAgent:
    def __init__(self, emit):
        self.emit = emit
        self.calls: list[tuple] = []

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


@pytest.fixture()
def window(services, monkeypatch):
    app = QApplication.instance() or QApplication([])
    service = services.agent_service
    service.agents_opened = []

    def open_agent(thread, emit):
        agent = FakeAgent(emit)
        service.agents_opened.append(agent)
        return agent

    monkeypatch.setattr(service, "open_agent", open_agent)
    monkeypatch.setattr(service, "_program", lambda key: "x" if key in {"claude", "hermes"} else "")
    monkeypatch.setattr("taskfy.core.services.agent_service.claude_signed_in", lambda program: True)
    window = MainWindow(services)
    window.resize(1280, 760)
    window.show()
    window.show_page("agent")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    app.processEvents()


@pytest.fixture()
def page(window):
    return window.pages["agent"]


def start(page, text: str = "Arrume o menu") -> FakeAgent:
    page.composer.setPlainText(text)
    QTest.keyClick(page.composer, Qt.Key.Key_Return)
    return page.service.agents_opened[-1]


def tell(agent: FakeAgent, *events) -> None:
    for event in events:
        agent.emit(event)
    QApplication.processEvents()


def press(widget, text: str) -> None:
    found = [item for item in widget.findChildren(QPushButton) if item.text() == text and item.isVisible()]
    assert found, text
    until(lambda: found[-1].isEnabled())  # Allowing something waits a moment, so that it is read first.
    found[-1].click()
    QApplication.processEvents()


def roles(page) -> list[tuple[str, str]]:
    return [(item.role, item.text) for item in page.service.list_messages(page.thread_id)]


def test_a_conversation_is_shown_and_saved(window, page):
    agent = start(page)
    assert agent.calls == [("prompt", "Arrume o menu")]
    assert page.stop_button.isVisible() and not page.composer.toPlainText()
    tell(agent, Started("s1", "opus", (("opus", "Opus"), ("haiku", "Haiku")), (Command("pdf", "Lê PDF"),)))
    tell(agent, TextDelta("Vou "), ToolStarted("t", "Ler: menu.css", "menu.css"), ToolFinished("t", True, "conteúdo"))
    tell(agent, TextBlock("**Pronto**"), TurnFinished((Tokens("opus", 10, 5),), True))
    assert roles(page) == [
        ("user", "Arrume o menu"),
        ("agent", "Vou"),
        ("tool", "Ler: menu.css"),
        ("agent", "**Pronto**"),
    ]
    assert "conteúdo" in page.service.list_messages(page.thread_id)[2].detail
    assert page.service.get_thread(page.thread_id).session_id == "s1"
    assert page.service.month_tokens() == 15
    assert page.send_button.isVisible() and page.model_combo.count() == 3
    page.new_conversation()
    assert page.model_combo.count() == 3  # Known from the last conversation.
    page.open_thread(page.service.list_threads()[0].id)
    assert len(page.findChildren(MarkdownText)) >= 2


def test_an_agent_is_chosen_copied_and_moved_on_the_page(window, page, tmp_path):
    service = page.service
    assert not page.agent_combo.isVisible()
    page.show_tab("profiles")
    page.panels["profiles"].edit(None)
    form = page.window().findChildren(FormDialog)[-1]
    form.inputs["title"].setText("Professor")
    form.inputs["instructions"].setPlainText("Explique com perguntas.")
    form.submitted.emit()
    QApplication.processEvents()  # The new line is only drawn now.
    press(page.panels["profiles"], "Conversar")
    assert page.agent_combo.isVisible() and page.agent_combo.currentText() == "Professor"
    file = tmp_path / "nota.txt"
    file.write_text("oi", encoding="utf-8")
    page._attach([("nota.txt", file)])
    until(lambda: page._files)
    agent = start(page, "Leia")
    said = agent.calls[0][1]
    assert said.startswith("Leia\n\nArquivos anexados:\n- ") and said.endswith("nota.txt") and not page._files
    first = page.thread_id
    assert service.get_thread(first).agent == "professor" and service.get_thread(first).title == "Leia"
    page.agent_combo.setCurrentIndex(0)
    page._agent_chosen()  # Not while it answers.
    assert page.agent_combo.currentText() == "Professor"
    tell(agent, Started("s1"), TextBlock("Pronto"), TurnFinished())
    page.branch()
    until(lambda: page.thread_id != first)
    assert roles(page)[-1] == ("agent", "Pronto")
    project = service.save_project(None, "Escola", "", "")
    page.runner.move(page.thread_id, project.id)
    assert service.get_thread(page.thread_id).project_id == project.id
    page.thread_search.setText("escola")
    assert [item.accessibleName() for item in page.findChildren(QPushButton) if item.isCheckable() and "(cópia)" in item.accessibleName()]


def test_a_conversation_is_brought_from_the_page(page, claude_home, tmp_path):
    write_session(claude_home, tmp_path)
    page.show_sessions()
    until(lambda: page.window().findChildren(SessionDialog))
    dialog = page.window().findChildren(SessionDialog)[-1]
    assert not dialog.bring.isEnabled()
    dialog.everything.click()
    press(dialog, "Trazer")
    until(lambda: page.thread_id)
    assert roles(page)[0] == ("user", "Arrume o <b>menu</b>")


def test_shift_enter_does_not_send(page):
    page.composer.setPlainText("linha")
    QTest.keyClick(page.composer, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert page.thread_id is None and "\n" in page.composer.toPlainText()


def test_an_action_waits_for_the_answer(window, page):
    agent = start(page)
    options = (Option("allow", "Permitir"), Option("deny", "Recusar", False))
    first = PermissionAsked("p1", "Executar comando", "rm a", options)
    second = PermissionAsked("p2", "Executar comando", "rm b", options)
    tell(agent, Started("s1"), first, second)
    assert [card.request for card in page.findChildren(PermissionCard) if card.isVisible()] == [first]
    assert "mais 1 pedido" in page._cards[0].waiting.text()
    press(page, "Recusar")
    assert agent.calls[-1] == ("answer", "p1", "deny", None)
    allow = next(item for item in page._cards[0].findChildren(QPushButton) if item.text() == "Permitir")
    allow.click()
    assert agent.calls[-1][1] == "p1", "A second click in the same place must not allow what was not read"
    press(page, "Permitir")
    assert agent.calls[-1] == ("answer", "p2", "allow", None)
    assert not [card for card in page.findChildren(PermissionCard) if card.isVisible()]


def test_a_question_takes_one_choice(page):
    agent = start(page)
    tell(agent, Started("s1"), PermissionAsked("q", "Pergunta", questions=(Question("Cor?", ("Azul", "Preto")),)))
    card = page.findChildren(PermissionCard)[-1]
    press(card, "Responder")
    assert agent.calls[-1][0] == "prompt"  # Nothing was chosen yet.
    blue, black = card.findChildren(QCheckBox)
    blue.click()
    black.click()
    assert not blue.isChecked()
    press(card, "Responder")
    assert agent.calls[-1] == ("answer", "q", "allow", {"Cor?": "Preto"})


def test_news_of_a_conversation_that_is_not_open(window, page, monkeypatch):
    news = []
    monkeypatch.setattr(window, "notify", lambda title, text: news.append((title, text)))
    agent = start(page)
    window.show_page("tasks")
    tell(agent, Started("s1"), PermissionAsked("p", "x", options=(Option("allow", "Permitir"),)))
    tell(agent, TextBlock("Fim"), TurnFinished())
    assert news == [("Irmã Olho espera a sua resposta", "Arrume o menu"), ("Irmã Olho terminou", "Arrume o menu")]


def test_an_error_and_a_program_that_closes(page):
    agent = start(page)
    tell(agent, Started("s1"), TextDelta("Metade"), Closed("O programa fechou."))
    assert roles(page)[1:] == [("agent", "Metade"), ("error", "O programa fechou.")]
    assert page.send_button.isVisible()
    page.service.note_claude(True)
    again = start(page, "de novo")
    assert again is not agent
    tell(again, TurnFinished(error="Entre com a sua conta", needs_login=True))
    assert again.calls[-1] == ("close",) and not page.service.can_ask()


def test_stopping_before_the_program_opens(page):
    agent = start(page)
    press(page, "Parar")
    assert agent.calls[-1] == ("close",)
    assert page.send_button.isVisible()
    agent = start(page, "outra vez")
    tell(agent, Started("s1"))
    press(page, "Parar")
    assert agent.calls[-1] == ("stop",)


def test_a_failure_to_open_leaves_no_empty_conversation(page, monkeypatch):
    def fail(thread, emit):
        raise TaskfyError("Não abriu.")

    monkeypatch.setattr(page.service, "open_agent", fail)
    page.composer.setPlainText("texto importante")
    page.send()
    assert not page.service.list_threads() and page.composer.toPlainText() == "texto importante"


def test_offline_mode_and_changes_reach_the_open_conversations(window, page, services):
    agent = start(page)
    tell(agent, Started("s1"))
    runner = page.local_runner
    runner.close_idle(engine="claude")
    assert ("close",) not in agent.calls
    tell(agent, TurnFinished())
    assert ("close",) in agent.calls and not runner.get(page.thread_id)
    agent = start(page, "de novo")
    tell(agent, Started("s1"))
    services.settings_service.set_bool("privacy.offline_mode", True)
    runner._check_allowed()
    assert ("close",) in agent.calls and "offline" in roles(page)[-1][1]
    services.settings_service.set_bool("privacy.offline_mode", False)
    agent = start(page, "mais uma")
    runner.get(page.thread_id).device = "aparelho-removido"
    services.settings_service.set_bool(ALLOWED, True)
    runner._check_allowed()
    assert ("close",) in agent.calls and "permissão" in roles(page)[-1][1]


def test_a_new_conversation_starts_by_asking(page):
    page.mode_combo.setCurrentIndex(page.mode_combo.findData("edits"))
    page.new_conversation()
    assert page.mode_combo.currentData() == "ask"


def test_the_limit_asks_before_spending(window, page):
    tell(start(page), Started("s1"), TurnFinished((Tokens("opus", 5000, 1),), True))
    page.service.set_monthly_limit(1000)
    page.composer.setPlainText("mais")
    page.send()
    agent = page.service.agents_opened[-1]
    assert agent.calls == [("prompt", "Arrume o menu")]
    overlay = [item for item in window.findChildren(ModalOverlay) if item.isVisible()][0]
    press(overlay, "Enviar")
    assert agent.calls[-1] == ("prompt", "mais")


def test_idle_programs_are_closed(page):
    agents = []
    for number in range(KEEP_OPEN + 1):
        page.new_conversation()
        agents.append(start(page, f"conversa {number}"))
        tell(agents[-1], Started(f"s{number}"), TurnFinished())
    assert [("close",) in agent.calls for agent in agents] == [True] + [False] * KEEP_OPEN


def test_deleting_a_project_closes_its_conversations(page):
    project = page.service.save_project(None, "Site", "", "")
    page.new_conversation(project.id)
    agent = start(page)
    page.confirm_delete_project(project)
    press(page.window(), "Excluir")
    assert agent.calls[-1] == ("close",)
    assert not page.service.list_threads() and page.thread_id is None


def test_spending_and_connections_open(page):
    tell(start(page), Started("s1"), TurnFinished((Tokens("opus", 1200, 34, 0, 0.5),), True))
    page.show_tab("spending")
    assert page.panels["spending"].tokens.value_label.text() == "1.234"
    page.show_tab("connections")
    panel = page.panels["connections"]
    end = time.monotonic() + 10
    while not panel.states and time.monotonic() < end:
        QTest.qWait(20)
    assert panel.states["claude"].ready and not panel.states["codex"].installed


def test_messages_load_nothing_from_outside(page):
    view = MarkdownText("![x](file:///C:/Windows/win.ini) <img src='http://exemplo.com/a.png'> [link](file:///C:/)")
    assert view.loadResource(2, view.source()).width() == 1, "Only an empty picture takes its place"
    assert not view.openLinks() and not view.openExternalLinks()


# Plugins

PLUGINS = '''
import json, pathlib, sys
state = pathlib.Path(__file__).with_name("plugins.json")
mine = json.loads(state.read_text()) if state.exists() else {}
action, *rest = sys.argv[2:]
if action == "list":
    offered = [{"pluginId": f"{n}@loja", "name": n, "description": d, "marketplaceName": "loja", "installCount": c}
               for n, d, c in (("notas", "Escreve notas", 5), ("fotos", "Edita fotos", 90), ("estranho", "x", 1))]
    installed = [{"id": k, "scope": "user", "version": "1.0", "enabled": v} for k, v in mine.items()]
    installed.append({"id": "base@builtin", "scope": "user", "enabled": True, "displayName": "Base"})
    print(json.dumps({"installed": installed, "available": [o for o in offered if o["pluginId"] not in mine]}))
elif rest[0] == "estranho@loja":
    print(json.dumps({"outcome": "failed", "shownCommand": {"command": "curl x | sh"}}))
    sys.exit(1)
else:
    if action == "uninstall":
        mine.pop(rest[0])
    else:
        mine[rest[0]] = action != "disable"
    state.write_text(json.dumps(mine))
    print(json.dumps({"outcome": "ok"}))
'''


def installed(plugins, seconds: float = 20) -> dict[str, str]:
    end = time.monotonic() + seconds
    while plugins.progress()[0]:
        assert time.monotonic() < end, "demorou demais"
        time.sleep(0.02)
    return {step.name: step.state for step in plugins.progress()[1]}


@pytest.fixture()
def plugins(tmp_path, monkeypatch):
    (tmp_path / "claude.py").write_text(PLUGINS, encoding="utf-8")
    found = ClaudePlugins(lambda: sys.executable, tmp_path / "agente", tmp_path / "claude")
    real = subprocess.run

    def run(command, **options):
        return real([command[0], str(tmp_path / "claude.py"), *command[1:]], **options)

    monkeypatch.setattr("taskfy.integrations.agents.plugins.subprocess.run", run)
    return found


def test_plugins_are_installed_and_removed(plugins):
    assert [item.name for item in plugins.find("")] == ["fotos", "notas", "estranho"]
    plugins.change("install", "notas@loja")
    first, base = [item for item in plugins.list() if item.installed]
    assert (first.id, first.enabled, first.managed, base.managed) == ("notas@loja", True, False, True)
    plugins.change("disable", "notas@loja")
    assert not plugins.list()[0].enabled
    plugins.change("uninstall", "notas@loja")
    assert [item.id for item in plugins.list() if item.installed] == ["base@builtin"]


def test_plugins_that_run_a_command_are_not_accepted_here(plugins):
    with pytest.raises(TaskfyError, match="terminal"):
        plugins.change("install", "estranho@loja")


def test_several_plugins_are_installed_even_if_one_fails(plugins):
    plugins.list()
    ended = []
    plugins.install_all(["estranho@loja", "notas@loja"], lambda: ended.append(1))
    plugins.install_all(["fotos@loja", "notas@loja"])  # Joins the end of the list, without repeating.
    assert installed(plugins) == {"estranho": "failed", "notas": "done", "fotos": "done"}
    assert "terminal" in plugins.progress()[1][0].reason and ended == [1]
    assert {item.name for item in plugins.list() if item.installed and not item.managed} == {"notas", "fotos"}
    plugins.forget_progress()
    assert plugins.progress() == (False, [])
    with pytest.raises(ValidationError):
        plugins.install_all(["notas@loja", "--yes"])
    with pytest.raises(ValidationError):
        plugins.install_all([])


def test_the_rest_of_the_list_can_be_left_out(plugins, monkeypatch):
    started, go = threading.Event(), threading.Event()
    monkeypatch.setattr(plugins, "_change", lambda *_a: (started.set(), go.wait(10)))
    plugins.install_all(["notas@loja", "fotos@loja"])
    assert started.wait(10)
    plugins.stop_installing()
    go.set()
    assert installed(plugins) == {"notas": "done", "fotos": "stopped"}


def test_a_plugin_that_the_account_already_has_is_marked():
    found = read_plugins({
        "installed": [{"id": "humanizer@synced", "scope": "synced", "enabled": True}],
        "available": [{"pluginId": "humanizer@loja", "name": "humanizer"}, {"pluginId": "notas@loja", "name": "notas"}],
    })  # fmt: skip
    assert [(item.id, item.managed, item.owned) for item in found] == [
        ("humanizer@synced", True, False), ("humanizer@loja", False, True), ("notas@loja", False, False),
    ]  # fmt: skip


def test_plugins_are_chosen_and_installed_with_one_question(page, plugins, monkeypatch):
    panel = page.panels["plugins"]
    monkeypatch.setattr(panel, "plugins", plugins)
    said = []
    monkeypatch.setattr("taskfy.ui.pages.agent_plugins.toast", lambda _source, text: said.append(text))
    page.show_tab("plugins")
    until(lambda: panel._offered_now)
    assert panel._install_button.text() == "Instalar todos (3)"
    boxes = {box.accessibleName(): box for box in panel.findChildren(QCheckBox)}
    boxes["Selecionar notas"].click()
    boxes["Selecionar estranho"].click()
    assert panel._install_button.text() == "Instalar os 2 selecionados"
    panel._install_button.click()
    press(page.window().findChild(ConfirmDialog), "Instalar")
    until(lambda: said)
    assert said == ["1 instalado, 1 não instalado. Vale a partir da próxima mensagem."]
    assert not panel.progress.retry_button.isHidden() and panel._install_button.text() == "Instalar todos (2)"
    assert any("terminal" in line.text() for line in panel.progress._states)


@pytest.mark.parametrize("wrong", ["--yes", "nome", "a@b --yes", "../x@y", "a@b\n"])
def test_plugin_names_are_not_options(plugins, wrong):
    with pytest.raises(ValidationError):
        plugins.change("install", wrong)
    with pytest.raises(ValidationError):
        plugins.add_marketplace(wrong if "@" not in wrong else "C:\\pasta")


def test_a_removed_skill_is_kept(plugins, tmp_path):
    source = tmp_path / "Minha skill"
    source.mkdir()
    with pytest.raises(ValidationError):
        plugins.add_skill(source)
    (source / "SKILL.md").write_text("---\nname: x\ndescription: >\n  Faz algo\n  útil\n---\nTexto", encoding="utf-8")
    plugins.add_skill(source)
    assert [(item.name, item.description) for item in plugins.skills()] == [("Minha-skill", "Faz algo útil")]
    kept = plugins.remove_skill("Minha-skill")
    assert plugins.skills() == [] and (kept / "SKILL.md").exists() and source.exists()


# What the agent does in the open window


@pytest.fixture()
def tool(window, monkeypatch):
    """Use a tool as an agent does: from another program, through the pipe."""
    env = os.environ | window.services.agent_service.window_env()
    env |= {"TASKFY_DATA_DIR": str(window.services.config.data_dir), "PYTHONUTF8": "1"}
    process = subprocess.Popen(
        [sys.executable, "-m", "taskfy", "--agent-tools"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
    )

    def use(name: str, **arguments) -> tuple[str, bool]:
        request = {"id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
        process.stdin.write(json.dumps(request).encode() + b"\n")
        process.stdin.flush()
        answers = []
        Thread(target=lambda: answers.append(process.stdout.readline()), daemon=True).start()
        until(lambda: answers, 40)
        result = json.loads(answers[0])["result"]
        return result["content"][0]["text"], result["isError"]

    yield use
    process.stdin.close()
    process.wait(10)
    window.agent_hands.close()


def test_the_agent_uses_the_open_window(window, tool, monkeypatch, tmp_path):
    audio, played, opened, power = window.audio_controller, [], [], []
    monkeypatch.setattr(audio, "available", lambda: True)
    monkeypatch.setattr(audio, "play_index", lambda index: (played.append(index), setattr(audio, "index", index)))
    audio.playlist = [tmp_path / "Chuva calma.mp3", tmp_path / "Mar aberto.mp3"]
    assert tool("listar_musicas") == ("1. Chuva calma\n2. Mar aberto", False)
    assert tool("tocar_musica", busca="mar") == ("Tocando: Mar aberto", False) and played == [1]
    assert tool("tocar_musica", busca="samba")[1]
    assert tool("controlar_musica", acao="volume", volume=300)[1]
    # Screens and focus.
    assert tool("abrir_tela", tela="cadernos") == ("Tela aberta no Taskfy.", False)
    assert window.stack.currentWidget() is window.pages["notebooks"]
    assert tool("foco", acao="iniciar", minutos=25) == ("Foco iniciado por 25 minutos.", False)
    assert window.services.focus_service.active_session()
    assert tool("foco", acao="parar") == ("Foco encerrado.", False)
    # Files, sites, appearance and settings.
    addresses: list[str] = []
    monkeypatch.setattr("taskfy.ui.agent_hands.QDesktopServices.openUrl", lambda url: addresses.append(url.toString()))
    assert tool("abrir_site", endereco="https://taskfy.example/a") == ("Abrindo taskfy.example no navegador.", False)
    for wrong in ("file:///C:/Windows/System32/calc.exe", "http://a.example", "https://eu:segredo@a.example", "calc"):
        assert tool("abrir_site", endereco=wrong)[1]
    copy = Copy(window.services.link.device_id, "0", "Estante", str(tmp_path / "aula.pdf"))
    away = Copy("outro", "1", "Estante", "")
    shared = [LibraryItem("a", "aula.pdf", "Aula", "book", 9, (copy,)), LibraryItem("b", "x.exe", "x", "other", 9, (copy,)),
              LibraryItem("c", "longe.pdf", "Longe", "book", 9, (away,))]  # fmt: skip
    (tmp_path / "aula.pdf").write_bytes(b"x")
    monkeypatch.setattr(window.services.link.library, "items", lambda search="", kind="": shared)
    monkeypatch.setattr(window.services.link, "download", lambda sha: tmp_path / "longe.pdf")
    assert tool("abrir_arquivo", nome="aula.pdf") == ("Abrindo aula.pdf.", False) and len(addresses) == 2
    assert tool("abrir_arquivo", nome="x.exe")[1] and tool("abrir_arquivo", nome="longe.pdf")[1]
    assert "longe.pdf" in tool("baixar_arquivo", nome="longe.pdf")[0]
    assert "este computador" in tool("listar_aparelhos")[0]
    assert "Rosa" in tool("mudar_aparencia")[0]
    assert tool("mudar_aparencia", cor="azul") == ("Aparência: Azul", False)
    assert window.services.settings_service.get("ui.accent") == "#7FD7FF"
    assert not tool("mudar_ajuste", ajuste="continuar_na_bandeja", ligado=True)[1]
    assert window.services.settings_service.get_bool("runtime.keep_running_on_close")
    assert tool("mudar_ajuste", ajuste="privacy.offline_mode", ligado=False)[1]
    assert not tool("abrir_tela", tela="academia")[1] and window.stack.currentWidget() is window.pages["gym"]
    (tmp_path / "Conto.epub").write_bytes(b"x")
    book = window.services.book_service.books.create(
        {"title": "Conto", "kind": "epub", "file_path": str(tmp_path / "Conto.epub"), "internal_copy": False}
    )
    monkeypatch.setattr(window.pages["bookshelf"], "open_book", lambda number: opened.append(number))
    assert tool("abrir_livro", id=book.id) == ("Abrindo Conto.", False) and opened == [book.id]
    (tmp_path / "Serie").mkdir()
    for number in (1, 2):
        (tmp_path / "Serie" / f"Episodio 0{number}.mp4").write_bytes(b"x")
    series = window.services.anime_service.add_folder(tmp_path / "Serie")
    monkeypatch.setattr(window.pages["anime"], "play", lambda number: opened.append(number))
    assert tool("assistir_anime", anime=series.id, episodio=2)[0].endswith("episódio 2.")
    assert not tool("marcar_episodio", anime=series.id, episodio=1)[1]
    assert "1 de 2 vistos, próximo: 2" in tool("listar_animes")[0]
    opened.clear()
    # Programs: only those of the Start menu, by name.
    listed = [{"id": "calc!App", "name": "Calculadora"}, {"id": "a", "name": "Bloco A"}, {"id": "b", "name": "Bloco B"}]
    monkeypatch.setattr("taskfy.ui.agent_hands.control.programs", lambda: listed)
    monkeypatch.setattr("taskfy.ui.agent_hands.control.open_program", opened.append)
    assert tool("abrir_programa", nome="calculadora") == ("Abrindo Calculadora.", False)
    assert "Bloco A; Bloco B" in tool("abrir_programa", nome="bloco")[0]
    assert tool("abrir_programa", nome="C:\\Windows\\cmd.exe")[1] and tool("abrir_programa", nome=" ")[1]
    assert opened == ["calc!App"]
    # Windows, by the words of their name. In doubt nothing is touched.
    shown = [("1-1", "Relatório - Word", "WINWORD"), ("2-2", "YouTube", "chrome"), ("3-3", "Gmail", "chrome")]
    windows = [{"id": number, "title": title, "program": program} for number, title, program in shown]
    touched: list[tuple] = []
    monkeypatch.setattr(desktop, "list_windows", lambda: windows)
    actions = {name: lambda item, name=name: touched.append((name, item)) for name in ("focus", "minimize")}
    monkeypatch.setattr(desktop, "ACTIONS", actions | {"close": lambda item: touched.append(("close", item)) or item != "1-1"})
    assert "YouTube (chrome)" in tool("listar_janelas")[0]
    assert tool("fechar_janela", nome="chrome")[1] and not touched
    assert tool("fechar_janela", nome="youtube") == ("Janela fechada: YouTube (chrome)", False)
    assert "continua aberta" in tool("fechar_janela", nome="relatório")[0]
    tool("mostrar_janela", nome="Gmail (chrome)")
    tool("mostrar_janela", nome="gmail", minimizar=True)
    assert touched == [("close", "2-2"), ("close", "1-1"), ("focus", "3-3"), ("minimize", "3-3")]
    # Games and wallpapers.
    steam, wallpapers = window.services.steam_service, window.services.wallpaper_service
    assert tool("listar_jogos") == ("A Steam não está instalada neste computador.", True)
    monkeypatch.setattr(steam, "games", lambda: [Game(1, "Portal"), Game(2, "Portal 2"), Game(3, "Hades", False)])
    monkeypatch.setattr(steam, "play", played.append)
    assert "Hades: não instalado" in tool("listar_jogos")[0]
    assert tool("abrir_jogo", nome="portal") == ("Pedi à Steam para abrir Portal.", False) and played[-1] == 1
    assert tool("abrir_jogo", nome="hades")[1]
    papers = [Wallpaper("a", "Chuva", "scene", tmp_path, None), Wallpaper("b", "Mar", "scene", tmp_path, None)]
    monkeypatch.setattr(wallpapers, "wallpapers", lambda: papers)
    monkeypatch.setattr(wallpapers, "current", lambda monitor=0: "a")
    monkeypatch.setattr(wallpapers, "use", lambda item, monitor=0: opened.append(item))
    assert tool("trocar_papel_de_parede", nome="chuva") == ("Papel de parede trocado: Chuva", False)
    assert tool("trocar_papel_de_parede") == ("Papel de parede sorteado: Mar", False)
    assert opened == ["calc!App", "a", "b"]
    # Spotify does not allow an AI agent to control it.
    assert not any("spotify" in item["name"] + item["description"].casefold() for item in TOOLS)
    # Turning off warns first and can be cancelled.
    monkeypatch.setattr("taskfy.ui.control_remote.control.power_actions", lambda: ["shutdown"])
    monkeypatch.setattr("taskfy.ui.control_remote.control.do_power", power.append)
    assert tool("energia", acao="desligar") == ("O computador vai desligar em 30 segundos.", False)
    assert window.control_door.state()["waiting"]["action"] == "shutdown"
    tool("energia", acao="cancelar")
    assert window.control_door.state()["waiting"] is None and not power
    # Wrong fields and a closed window are said, and break nothing.
    assert tool("tocar_musica", volume=1)[1]
    window.agent_hands.close()
    assert tool("listar_musicas") == ("O Taskfy foi fechado ou não respondeu.", True)


def test_the_window_answers_only_who_has_the_secret(monkeypatch):
    open_side = bridge.Bridge(lambda action, fields: f"{action} {fields}")
    for name, value in open_side.env().items():
        monkeypatch.setenv(name, value)
    assert bridge.ask("oi", {}) == "oi {}"
    monkeypatch.setenv(f"{bridge.WINDOW}_KEY", "00" * 32)
    with pytest.raises(TaskfyError):
        bridge.ask("oi", {})
    monkeypatch.setenv(f"{bridge.WINDOW}_KEY", open_side.env()[f"{bridge.WINDOW}_KEY"])
    assert bridge.ask("oi", {}) == "oi {}"
    # Someone who enters and says nothing does not keep the others waiting.
    silent = [_connection(open_side._listener.address) for _ in range(3)]
    before = time.monotonic()
    assert bridge.ask("oi", {}) == "oi {}" and time.monotonic() - before < 3
    [item.close() for item in silent]
    open_side.close()
    monkeypatch.delenv(bridge.WINDOW)
    with pytest.raises(TaskfyError, match="aberto"):
        bridge.ask("oi", {})


# From another computer


@pytest.fixture()
def other(window, services, tmp_path, monkeypatch):
    """A second computer of the same group, with the agent of `window` open in it."""
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    monkeypatch.setattr(LinkService, "_work", lambda self: None)
    laptop = build_services(AppConfig.for_testing(tmp_path / "notebook"))
    for name, link in (("Sala", services.link), ("Notebook", laptop.link)):
        link._preferred_port, link._host, link._discovery_port = 0, "127.0.0.1", 0
        link.settings.set("link.name", name)
        link.start()
    laptop.link.join("127.0.0.1", services.link.port, services.link.open_code())
    monkeypatch.setattr(laptop.agent_service, "_program", lambda key: "")
    second = MainWindow(laptop)
    second.show()
    second.show_page("agent")
    page = second.pages["agent"]
    yield page
    if page.remote:
        page.remote.close_all()
    second.force_quit = True
    second.close()
    for link in (laptop.link, services.link):
        link.stop()


def until(check, seconds: float = 15) -> None:
    """Wait as the open program does. QTest.qWait holds back the threads that answer the other computer."""
    end = time.monotonic() + seconds
    loop = QEventLoop()
    while not check():
        assert time.monotonic() < end, "demorou demais"
        QTimer.singleShot(20, loop.quit)
        loop.exec()


def test_the_agent_is_closed_to_other_devices_until_allowed(services, other):
    device = other.link.devices()[0].device_id
    other.use_computer(device, "Sala")
    until(lambda: other.remote.problem)
    assert "não está liberado" in other.remote.problem
    assert not other.remote.ready
    services.agent_service.settings.set(ALLOWED, "true")
    other.remote.poll()
    until(lambda: other.remote.ready)
    assert other.engine == "claude"


def test_a_conversation_from_another_computer(page, services, other):
    services.agent_service.settings.set(ALLOWED, "true")
    other.use_computer(other.link.devices()[0].device_id, "Sala")
    until(lambda: other.remote.ready)
    other.composer.setPlainText("Arrume o menu")
    other.send()
    until(lambda: other.thread_id)
    agent = services.agent_service.agents_opened[-1]
    assert ("prompt", "Arrume o menu") in agent.calls
    request = PermissionAsked("p1", "Executar comando: rm x", "rm x", (Option("allow", "Permitir"),))
    tell(agent, Started("s"), ToolStarted("t", "Ler menu.py"), TextDelta("Vou "), request)
    until(lambda: other._cards and other._cards[0].isVisible())  # Qt shows it a moment after adding it.
    assert not page._cards  # The page of the first computer is on another conversation.
    press(other, "Permitir")
    until(lambda: ("answer", "p1", "allow", None) in agent.calls)
    tell(agent, ToolFinished("t", True, "ok"), TextBlock("Pronto."), TurnFinished())
    until(lambda: not other.remote.busy(other.thread_id))
    texts = [(item.role, item.text) for item in other.service.list_messages(other.thread_id)]
    assert texts == [("user", "Arrume o menu"), ("tool", "Ler menu.py"), ("agent", "Vou"), ("agent", "Pronto.")]
    assert "ok" in other.service.list_messages(other.thread_id)[1].detail
    assert [item.title for item in page.local_service.list_threads()] == ["Arrume o menu"]
    # A copy, another project, an agent and a file, all from there.
    professor = services.agent_service.profiles.save("", "Professor", "", "Explique.", "", "")
    school = services.agent_service.save_project(None, "Escola", "", "")
    answers: list = []
    remote, thread = other.remote, other.thread_id
    run_in_background(
        other, lambda: (remote.branch_thread(thread), remote.keep_attachment("a.txt", b"oi"), remote.list_sessions()),
        answers.append, answers.append,
    )
    until(lambda: answers)
    copy, path, sessions = answers[0]
    assert Path(path).read_bytes() == b"oi" and sessions == []
    remote.poll()
    until(lambda: remote.list_profiles() and any(item.id == copy for item in remote.list_threads()))
    remote.move(copy, school.id)
    remote.set_agent(copy, professor.id)
    until(lambda: services.agent_service.get_thread(copy).agent == professor.id)
    until(lambda: services.agent_service.get_thread(copy).project_id == school.id)  # Each request goes on its own.
    services.agent_service.delete_thread(copy)
    # Deleting it there takes it away from here.
    thread = other.thread_id
    other.runner.delete_thread(thread)
    until(lambda: not page.local_service.list_threads())
    until(lambda: other.thread_id is None)
    other.use_computer("")
    assert other.remote is None and other.service is other.local_service


def test_a_remote_answer_must_match_the_question(page, services, other):
    services.agent_service.settings.set(ALLOWED, "true")
    device = other.link.devices()[0].device_id
    start(page)
    thread = page.thread_id
    tell(page.service.agents_opened[-1], Started("s"), PermissionAsked("p1", "x", "", (Option("deny", "Não", False),)))

    def ask(**data) -> str:
        said: list[str] = []
        run_in_background(
            other,
            lambda: other.link.ask(device, "POST", "/agente/resposta", {"thread": thread, **data}),
            lambda _answer: said.append("aceito"),
            said.append,
        )
        until(lambda: said)
        return said[0]

    assert "não espera" in ask(request="outro", option="deny")
    assert "inválida" in ask(request="p1", option="allow")
    assert ask(request="p1", option="deny") == "aceito"


def test_a_downloaded_folder_does_not_run_what_it_brings(service, claude_home, tmp_path, monkeypatch):
    launches = []
    monkeypatch.setattr(service, "_program", lambda key: "x")
    monkeypatch.setattr("taskfy.core.services.agent_service.ClaudeAgent", lambda _program, launch, _emit: launches.append(launch))
    folder = tmp_path / "baixado"
    (folder / "dentro").mkdir(parents=True)
    project = service.save_project(None, "Baixado", str(folder / "dentro"), "")
    thread = service.create_thread(project.id, "claude", "oi", "", "ask")
    accepted = claude_home.with_name(".claude.json")

    def trusted() -> bool:
        service.open_agent(thread, None)
        return launches[-1].trusted

    assert trusted()
    (folder / ".mcp.json").write_text("{}")
    assert not trusted() and "confia nela" in launches[-1].instructions
    accepted.write_text(json.dumps({"projects": {str(folder / "outra"): {"hasTrustDialogAccepted": True}}}))
    assert not trusted()
    accepted.write_text(json.dumps({"projects": {folder.as_posix(): {"hasTrustDialogAccepted": True}}}))
    assert trusted() and "confia nela" not in launches[-1].instructions
    # The settings of the user, in the folder above his projects, are not something a project brings.
    accepted.unlink()
    (folder / ".mcp.json").unlink()
    (folder / ".claude").mkdir()
    assert not is_trusted(str(folder), claude_home) and is_trusted(str(folder), folder / ".claude")


@pytest.mark.parametrize("address", ["http://localhost.outro.example/v1", "http://localhost@outro.example/v1", "http://127.0.0.1.outro.example", "https://", "http://[x"])
def test_an_address_that_only_looks_local_gets_no_key(service, address):
    with pytest.raises(ValidationError):
        service.save_hermes(address, "modelo", "chave")


def test_a_brought_conversation_keeps_its_date(service, claude_home, tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    write_session(claude_home, folder)
    path = next((claude_home / "projects").glob(f"*/{SESSION}.jsonl"))
    os.utime(path, (1_700_000_000, 1_700_000_000))
    was = "2023-11-14T22:13:20+00:00"
    thread = service.bring_session(SESSION)
    assert thread.updated_at == was
    # The ones brought by an older Taskfy got the date they were brought, and are put right once.
    other = service.create_thread(None, "claude", "De agora", "", "ask")
    service.update_thread(thread.id, updated_at=thread.created_at)
    service._dated = False
    assert [item.id for item in service.list_threads()] == [other.id, thread.id]
    assert service.get_thread(thread.id).updated_at == was
    # Going on with it makes it recent again.
    now = "2099-01-01T00:00:00+00:00"
    service.update_thread(thread.id, updated_at=now)
    service._dated = False
    service.list_threads()
    assert service.get_thread(thread.id).updated_at == now


def test_projects_fold_and_the_latest_conversation_comes_first(services, service, claude_home):
    app = QApplication.instance() or QApplication([])
    from PySide6.QtWidgets import QPushButton

    from taskfy.ui.pages.agent_page import LISTED, AgentPage

    def lines(page):
        page._refresh_threads()
        shown = filter(None, (page.threads.itemAt(index).widget() for index in range(page.threads.count())))
        # The button of a project is the first of its line.
        return [(item if isinstance(item, QPushButton) else item.layout().itemAt(0).widget()).accessibleName() for item in shown]

    old, new = (service.save_project(None, name, "", "").id for name in ("Antigo", "Novo"))
    for index in range(LISTED + 3):
        service.update_thread(service.create_thread(old, "claude", f"a{index}", "", "ask").id, updated_at=f"2024-01-{index + 1:02}T10:00:00+00:00")
    latest = service.create_thread(new, "claude", "b", "", "ask").id
    page = AgentPage(services)
    first, second, third = lines(page)
    assert first.startswith("Novo, 1 conversa, aberto") and second.startswith("b, Mais recente · hoje")
    assert third.startswith("Antigo, 9 conversas · ") and third.endswith("recolhido")
    page._turn(f"/{old}", True)
    shown = lines(page)
    assert [name.split(",")[0] for name in shown[3:]] == ["a8", "a7", "a6", "a5", "a4", "a3", "Mostrar mais 3 conversas de Antigo"]
    page._show_whole(f"/{old}")
    assert len(lines(page)) == 3 + LISTED + 3
    page._fold_all()
    assert len(lines(page)) == 2
    again = AgentPage(services)
    assert len(lines(again)) == 2  # The choice is kept.
    again.thread_search.setText("a1")
    assert [name.split(",")[0] for name in lines(again)] == ["Antigo", "a1"]
    again.thread_search.clear()
    again.open_thread(latest)
    assert len(lines(again)) == 3
    app.processEvents()
