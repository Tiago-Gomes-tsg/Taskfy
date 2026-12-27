"""The tools that change what exists, bring things in, and reach the house, Discord, OBS, the routines and the games."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.cyber import lessons
from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.integrations.agents.tools_server import ToolBox, needs_yes
from taskfy.integrations.catalogs.model import Download, Entry, Feed
from taskfy.link.library import Copy, LibraryItem
from tests.fake_programs import CLIENT_ID, PASSWORD, TOKEN
from tests.test_live import fake_discord, fake_obs, house, needs_windows, window  # noqa: F401
from tests.test_live import services as services  # noqa: PLC0414


@pytest.fixture()
def use(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    box = ToolBox(services)

    def call(name: str, **fields) -> str:
        return box.call(name, fields)

    call.services = services
    return call


def share(services, monkeypatch, *paths: Path, kept: bool = False) -> None:
    items = [LibraryItem(path.name, path.name, path.stem, "other", 1, (Copy(services.link.device_id, "0", "Pasta", str(path)),)) for path in paths]
    monkeypatch.setattr(services.link.library, "items", lambda search="", kind="": items)
    if kept:
        monkeypatch.setattr(services.material_service, "open_to_ai", lambda items: [])


def test_every_field_of_a_task(use, tmp_path, monkeypatch):
    tasks = use.services.task_service
    photo = tmp_path / "capa.png"
    photo.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 40)
    share(use.services, monkeypatch, photo)
    task = tasks.create_task({"title": "Prova"})
    with pytest.raises(TaskfyError, match="prazo"):
        use("editar_tarefa", id=task.id, repete="semanal")
    use("editar_tarefa", id=task.id, prazo="2030-12-30T14:30", repete="semanal", imagem="capa.png")
    now = tasks.get(task.id)
    assert "2030-12-30T14:30" in now.due_datetime and now.recurrence_rule == "semanal" and now.image_path
    use("editar_tarefa", id=task.id, notas="Levar caneta")
    assert "T14:30" in tasks.get(task.id).due_datetime  # What was not said stays.
    use("editar_tarefa", id=task.id, prazo="", repete="nunca", imagem="")
    now = tasks.get(task.id)
    assert (now.due_datetime, now.recurrence_rule, now.image_path) == (None, None, None)
    for wrong in ({"prazo": "amanhã"}, {"prazo": "2030-01-01", "repete": "sempre"}, {"livro": 99}):
        with pytest.raises(TaskfyError):
            use("editar_tarefa", id=task.id, **wrong)
    use("duplicar_tarefa", id=task.id)
    assert len(tasks.list_tasks(search="Prova")) == 2


def test_items_are_edited_in_place(use):
    services = use.services
    use("criar_categoria", nome="Faculdade")
    use("criar_categoria", nome="Agora", prioridade=True, importancia=9, descricao="Hoje mesmo")
    use("editar_item", tipo="categoria", nome="faculdade", novo_nome="Curso", cor="#112233", posicao=1)
    first = services.category_service.list_categories()[0]
    assert (first.name, first.color) == ("Curso", "#112233")
    use("editar_item", tipo="prioridade", nome="agora", importancia=7)
    found = next(item for item in services.priority_service.list_priorities() if item.name == "Agora")
    assert (found.weight, found.description) == (7, "Hoje mesmo")
    assert use("apagar", tipo="prioridade", nome="Agora") == "Apagado: Agora"
    notebook = services.notebook_service.create("Biologia")
    use("editar_item", tipo="caderno", nome="biologia", novo_nome="Botânica")
    assert services.notebook_service.list_notebooks()[0].name == "Botânica"
    for wrong in ({"tipo": "caderno", "nome": "botânica", "cor": "#000000"}, {"tipo": "caderno", "nome": "botânica"}, {"tipo": "treino", "nome": "x", "novo_nome": "y"}):
        with pytest.raises(ValidationError):
            use("editar_item", **wrong)
    # Cards and what is in a notebook.
    use("criar_cartoes", baralho="Bio", cartoes=[{"frente": "DNA?", "verso": "x"}])
    use("criar_cartoes", baralho="Outro", cartoes=[{"frente": "RNA?", "verso": "y"}])
    card = next(item for item in services.flashcard_service.list_cards() if item.front == "DNA?")
    use("editar_cartao", id=card.id, baralho="outro", arquivado=True)
    assert "DNA?" not in use("listar_cartoes", baralho="outro") and "DNA?" in use("listar_cartoes", baralho="outro", arquivados=True)
    assert use("apagar", tipo="cartao", nome="DNA?", dentro_de="Outro") == "Apagado: DNA?"
    use("editar_item", tipo="baralho", nome="Outro", novo_nome="Genética")
    use("anotar_no_caderno", caderno="Botânica", titulo="Folha", texto="Verde")
    services.notebook_service.add_text(notebook.id if hasattr(notebook, "id") else notebook, "Aula", "Fotossíntese")
    assert use("apagar", tipo="nota_do_caderno", nome="Folha", dentro_de="Botânica") == "Apagado: Folha"
    assert use("apagar", tipo="fonte", nome="Aula", dentro_de="Botânica") == "Apagado: Aula"


def test_money_is_corrected(use, tmp_path, monkeypatch):
    money, worth = use.services.money_service, use.services.worth_service
    entry = money.save_entry("Mercado", -5000, "2026-01-10")
    seen = use("ver_financas", mes="2026-01")
    assert "Mercado" in seen
    entry_id = next(item.id for item in money.money.every_entry())
    assert f"[{entry_id}]" in seen, entry
    with pytest.raises(ValidationError):  # Who approves reads the name.
        use("editar_financas", tipo="lancamento", nome="Aluguel", id=entry_id, valor="-10")
    assert "R$ 62,50" in use("editar_financas", tipo="lancamento", nome="mercado", id=entry_id, valor="-62,50")
    assert (money.entry(entry_id).cents, money.entry(entry_id).day) == (-6250, "2026-01-10")
    use("criar_conta_a_pagar", titulo="Luz", valor="100", vence="2026-02-01")
    use("editar_financas", tipo="conta", nome="luz", dia="2026-02-05", repete="mes")
    assert (money.bills()[0].due, money.bills()[0].cents) == ("2026-02-05", 10000)
    use("criar_meta", tipo="juntar", nome="Viagem", valor="1000")
    use("guardar_na_meta", meta="Viagem", valor="50")
    goal = next(item.goal for item in money.goals() if item.goal.name == "Viagem")
    saved = money.savings(goal.id)[0]
    use("editar_financas", tipo="guardado", nome="viagem", id=saved.id, valor="70")
    assert money.savings(goal.id)[0].cents == 7000
    use("editar_financas", tipo="meta", nome="viagem", novo_nome="Férias")
    assert "70,00" in use("apagar", tipo="guardado", nome="Férias", id=saved.id) and not money.savings(goal.id)
    worth.add("Poupança", "savings", put=10000, day="2026-01-01")
    use("editar_financas", tipo="lugar", nome="poupança", novo_nome="Caixinha", banco="Banco X")
    place = worth.held()[0]
    assert (place.place.name, place.place.bank) == ("Caixinha", "Banco X")
    move = next(step.move_id for step in place.steps if step.move_id)
    assert f"[{move}]" in use("ver_patrimonio", lugar="Caixinha")
    use("editar_financas", tipo="movimento", nome="Caixinha", id=move, valor="150")
    assert worth.held()[0].cents == 15000
    use("apagar", tipo="movimento", nome="Caixinha", id=move)
    assert not worth.held()[0].steps
    for wrong in ({"tipo": "lugar", "nome": "Caixinha", "valor": "5"}, {"tipo": "movimento", "nome": "Caixinha", "id": 999, "valor": "5"}):
        with pytest.raises(TaskfyError):
            use("editar_financas", **wrong)
    # A statement of the shared folders, once.
    statement = tmp_path / "extrato.csv"
    statement.write_text("Data,Valor,Descrição\n03/01/2026,-12.50,Padaria\n04/01/2026,900.00,Salário\n", encoding="utf-8")
    share(use.services, monkeypatch, statement)
    assert use("importar_extrato", arquivo="extrato.csv").startswith("2 lançamentos novos de 2")
    assert use("importar_extrato", arquivo="extrato.csv").startswith("0 lançamentos novos")
    share(use.services, monkeypatch, statement, kept=True)
    with pytest.raises(NotFoundError):  # "Só para mim" holds here too.
        use("importar_extrato", arquivo="extrato.csv")


def test_shelf_catalogs_and_anime(use, tmp_path, monkeypatch):
    reading, books, anime = use.services.reading_service, use.services.book_service, use.services.anime_service
    reading.add_ready_catalogs()
    catalog = reading.list_repositories()[0]
    assert catalog.name in use("buscar_no_catalogo")
    link = Download("epub", "https://livros.example/a.epub")
    entries = [Entry("1", "Dom Casmurro", "Machado de Assis", downloads=(link,)), Entry("2", "Pasta", feed_url="https://livros.example/p")]
    monkeypatch.setattr(reading, "open_feed", lambda *_args: Feed("Início", entries, None, None))
    taken = []

    def download(_id, entry, item):
        taken.append(item.kind)
        path = tmp_path / "dom.epub"
        path.write_bytes(b"x")
        return books.books.create({"title": entry.title, "kind": "epub", "file_path": str(path), "internal_copy": False})

    monkeypatch.setattr(reading, "download", download)
    assert use("buscar_no_catalogo", catalogo=catalog.name, busca="casmurro") == "Dom Casmurro, de Machado de Assis"
    assert "Na Estante: Dom Casmurro" in use("adicionar_a_estante", catalogo=catalog.name, titulo="Dom Casmurro") and taken == ["epub"]
    use("editar_item", tipo="livro", nome="Dom Casmurro", autor="Machado", favorito=True)
    book = books.list_books()[0]
    assert book.author == "Machado" and book.favorite
    use("editar_item", tipo="livro", nome="Dom Casmurro", favorito=True)
    assert books.list_books()[0].favorite  # Asked twice, it does not turn off.
    use("editar_item", tipo="livro", nome="Dom Casmurro", arquivado=True)
    assert not books.list_books()
    assert use("apagar", tipo="catalogo", nome=catalog.name) == f"Apagado: {catalog.name}"
    assert "https://" in use("adicionar_anime")
    (tmp_path / "Serie").mkdir()
    (tmp_path / "Serie" / "Episodio 01.mp4").write_bytes(b"x")
    assert "Adicionado" in use("adicionar_anime", endereco=str(tmp_path / "Serie"))
    series = anime.list_series()[0]
    (tmp_path / "Serie" / "Episodio 02.mp4").write_bytes(b"x")
    assert "2 episódios, 1 novos" in use("atualizar_anime", id=series.id)
    use("editar_item", tipo="anime", nome=series.title, novo_nome="Outra")
    assert anime.list_series()[0].title == "Outra"


def test_materials_profile_conversations_and_lessons(use, tmp_path, monkeypatch):
    services = use.services
    materials = services.material_service
    folder = tmp_path / "materiais"
    folder.mkdir()
    materials.choose(folder)
    lesson = tmp_path / "Aula 1.pdf"
    lesson.write_bytes(b"%PDF-1.4")
    share(services, monkeypatch, lesson)
    assert use("guardar_material", curso="Redes", arquivos=["Aula 1.pdf"]) == "Curso Redes: 1 arquivo copiado."
    assert lesson.is_file() and (folder / "Redes" / "Aula 1.pdf").is_file()
    services.notebook_service.create("Redes de computadores")
    item = materials.courses()[0][1][0]
    use("marcar_aula", id=item.id, vista=True, caderno="redes")
    assert materials.get(item.id).notebook_id and materials.get(item.id).seen_at
    use("marcar_aula", id=item.id, caderno="nenhum")
    assert not materials.get(item.id).notebook_id and materials.get(item.id).seen_at
    use("guardar_material", curso="../fora", arquivos=["Aula 1.pdf"])
    assert not (tmp_path / "fora").exists() and len(list(folder.rglob("*.pdf"))) == 2  # It never leaves the folder.
    use("mudar_perfil", nome="Ana")
    assert services.profile_service.get_profile().name == "Ana"
    agent = services.agent_service
    thread = agent.create_thread(None, "claude", "Olá", "", "ask")
    use("organizar_conversa", id=thread.id, nome="Estudos", projeto="Faculdade")
    project = agent.list_projects()[0]
    assert (project.name, project.folder) == ("Faculdade", "") and agent.get_thread(thread.id).project_id == project.id
    assert "Estudos (Faculdade)" in use("ver_conversas")
    use("organizar_conversa", id=thread.id, projeto="nenhum")
    assert agent.get_thread(thread.id).project_id is None
    first = lessons.LESSONS[0]
    use("estudo_de_ciberseguranca", licao=first.title)
    assert f"[x] {first.title}" in use("estudo_de_ciberseguranca")
    assert "cartões novos" in use("estudo_de_ciberseguranca", criar_cartoes=True)


def test_schedule_pause_is_undone(use):
    use("pausar_cronograma", de="2030-01-01", ate="2030-01-05", motivo="Férias")
    assert "desfeitas: 1" in use("pausar_cronograma", de="2030-01-03", ate="2030-01-03", cancelar=True)
    assert use.services.schedule_service.pauses() == []


def test_what_changes_still_asks():
    for name in ("editar_item", "editar_financas", "importar_extrato", "adicionar_a_estante", "ligar_na_casa", "controlar_discord_e_obs",
                 "montar_rotina", "mudar_jogo", "mudar_fila", "enviar_arquivo", "mudar_perfil", "mudar_ajuste"):  # fmt: skip
        assert needs_yes(name), name


# Done by the open window


def test_values_of_the_settings(window):  # noqa: F811
    hands, settings = window.agent_hands, window.services.settings_service
    hands.mudar_ajuste("antecedencia_dos_avisos", valor="30")
    hands.mudar_ajuste("frequencia_do_modo_ameaca", valor="Toda hora")
    hands.mudar_ajuste("jogo_do_modo_ameaca", valor="música")
    hands.mudar_ajuste("aviso_de_disco_cheio", valor="0")
    hands.mudar_ajuste("globo_starlink", ligado=True)
    assert [settings.get(key) for key in ("notifications.lead_minutes", "threat.pace", "threat.game")] == ["30", "often", "music"]
    assert window.services.care_service.warn_limit() == 0 and settings.get_bool("world.layer.starlink")
    settings.set_bool("privacy.offline_mode", True)
    window.show_page("world")
    page = window.pages["world"]
    assert page.checks["starlink"].isChecked()
    hands.mudar_ajuste("globo_starlink", ligado=False)
    hands.mudar_ajuste("vento_no_globo", ligado=False)
    hands.mudar_ajuste("pintura_do_globo", valor="chuva")
    assert not page.checks["starlink"].isChecked() and not page.wind.isChecked() and page.paint.currentData() == "rain"
    assert settings.get("world.paint") == "rain" and not settings.get_bool("world.wind", True)
    for wrong in (("antecedencia_dos_avisos", "1"), ("volume_do_modo_ameaca", "200"), ("nome_da_ia", ""), ("jogo_do_modo_ameaca", "xadrez")):
        with pytest.raises(ValidationError):
            hands.mudar_ajuste(wrong[0], valor=wrong[1])
    hands.controlar_musica("aleatorio", ligado=True)
    assert settings.get_bool("audio.shuffle")


@needs_windows
def test_house_discord_obs_and_a_routine(window, fake_obs, fake_discord, house, monkeypatch):  # noqa: F811
    hands, services = window.agent_hands, window.services
    with pytest.raises(ValidationError):
        hands.ver_casa()
    assert "não está conectado" in hands.ver_discord_e_obs()
    services.obs_service.connect(fake_obs.port, PASSWORD)
    services.discord_service.connect(CLIENT_ID)
    services.home_service.connect(house.address, TOKEN)
    assert "Luz da sala: " in hands.ver_casa()
    assert hands.ligar_na_casa("luz da sala", True) == "Luz da sala: ligado."
    with pytest.raises(NotFoundError):
        hands.ligar_na_casa("Fechadura", False)
    assert "Cenas: " in hands.ver_discord_e_obs()
    hands.controlar_discord_e_obs("trocar_cena", "conversa")
    hands.controlar_discord_e_obs("gravar")
    hands.controlar_discord_e_obs("desligar_microfone")
    assert fake_obs.scene == "Conversa" and fake_obs.recording and fake_discord.muted
    monkeypatch.setattr("taskfy.ui.agent_house.control.programs", lambda: [{"id": "app!Steam", "name": "Steam"}])
    monkeypatch.setattr("taskfy.core.services.routine_service.control.programs", lambda: [{"id": "app!Steam", "name": "Steam"}])
    hands.montar_rotina("Live", programas=["steam"], volume=30, cena="Conversa", microfone="desligar", casa=[{"nome": "cafeteira", "ligado": True}])
    made = services.routine_service.routines()[0]
    assert "volume em 30%" in made.summary() and "Cafeteira" in made.summary() and "cena Conversa" in made.summary()
    hands.montar_rotina("live", novo_nome="Transmissão", volume=-1)
    now = services.routine_service.routines()[0]
    assert (now.id, now.name, now.volume, now.home, now.programs) == (made.id, "Transmissão", None, made.home, made.programs)
    with pytest.raises(TaskfyError):
        hands.montar_rotina("Outra", programas=["cmd.exe"])


def test_games_queue_and_sending(window, tmp_path, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    hands, services = window.agent_hands, window.services
    steam, done = services.steam_service, []
    monkeypatch.setattr(steam, "games", lambda: [SimpleNamespace(id=10, name="Portal"), SimpleNamespace(id=20, name="Celeste")])
    monkeypatch.setattr(steam, "install", done.append)
    assert "confirmação" in hands.mudar_jogo("instalar", "portal") and done == [10]
    hands.mudar_jogo("esconder", "celeste")
    assert steam.hidden() == {20}
    hands.mudar_jogo("mostrar", "celeste")
    assert not steam.hidden()
    song = tmp_path / "Canção.mp3"
    song.write_bytes(b"ID3" + b"0" * 64)
    share(services, monkeypatch, song)
    hands.mudar_fila("adicionar", "Canção.mp3")
    assert "Canção" in hands.listar_musicas()
    monkeypatch.setattr(hands.audio, "_discard_copy", done.append)
    hands.mudar_fila("tirar", "canção")
    assert not hands.audio.playlist and song.is_file()
    peer, sent = SimpleNamespace(name="Notebook", device_id="n1"), []
    monkeypatch.setattr(services.link, "devices", lambda: [peer])
    monkeypatch.setattr(services.link, "online", lambda _id: True)
    monkeypatch.setattr(services.link, "send_file", lambda device, path: sent.append((device, path)))
    hands.enviar_arquivo("Canção.mp3", "notebook")
    assert sent == [("n1", song)]


def test_the_weight_of_the_tools():
    """Every open conversation pays for the names, and for the whole text of the few that are always at hand."""
    from taskfy.integrations.agents.tools_server import AT_HAND, TOOLS

    size = sum(len(json.dumps(item, ensure_ascii=False)) for item in TOOLS if item["name"] in AT_HAND)
    assert len(TOOLS) <= 160 and size < 7000


def test_no_part_hides_another():
    """The tools come from several classes, and an equal name in two of them would lose one without a warning."""
    from taskfy.ui.agent_hands import AgentHands

    for whole in (ToolBox, AgentHands):
        seen: dict[str, str] = {}
        for part in whole.__mro__:
            for name in vars(part) if part.__module__.startswith("taskfy") else ():
                if name.startswith("__") or name == "staticMetaObject":
                    continue
                assert name not in seen, f"{name} is in {seen[name]} and in {part.__name__}"
                seen[name] = part.__name__
