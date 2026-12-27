"""Notes in the folders of Obsidian, and the memory of the AI. Every vault here is made for the test."""

from __future__ import annotations

import json
import os
from datetime import date

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core import memory
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.vault import Vault, clean_title
from taskfy.core.vault_text import parse, toggle_task
from taskfy.integrations.agents.tools_server import ToolBox


@pytest.fixture()
def vault(tmp_path):
    return Vault.create(tmp_path / "notas")


@pytest.fixture()
def services(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path / "dados"))
    services.agent_service.use_vault(tmp_path / "notas", create=True)
    return services


def test_reads_what_obsidian_writes():
    text = (
        "---\ntags: [estudo, redes/wifi]\naliases:\n  - Rede\nligada: \"[[Outra]]\"\n---\n# Título #\n"
        "Veja [[Redes#Rotas|as rotas]], ![[foto.png]] e [isto](Pasta/Minha%20nota.md#x) ou [site](https://a.b/c.md) #Casa.\n"
        "`[[não]] #nada` e #123\n```\n[[código]] # não é título\n```\n## Fim"
    )
    found = parse(text)
    assert found.links == ("Outra", "Redes", "foto.png", "Pasta/Minha nota.md")
    assert [(item.level, item.text, item.line) for item in found.headings] == [(1, "Título", 6), (2, "Fim", 12)]
    assert found.tags == ("Casa", "estudo", "redes/wifi")
    assert found.properties["aliases"] == ["Rede"]


def test_links_follow_a_renamed_note(vault):
    vault.write("Redes", "# Redes\nVolta a [[Índice]] e [Índice](Índice.md)")
    vault.write("Índice", "[[Redes]], [[redes#Rotas|rotas]], [md](Redes.md) e `[[Redes]]`\n```\n[[Redes]]\n```\n[[Outra]]")
    vault.write("Fundo/Sub", "[acima](../Redes.md) e ![[Redes]]")
    assert vault.rename("Redes", "Estudo/Redes de casa") == "Estudo/Redes de casa.md"
    assert vault.read("Índice") == (
        "[[Redes de casa]], [[Redes de casa#Rotas|rotas]], [md](Estudo/Redes%20de%20casa.md) e `[[Redes]]`\n"
        "```\n[[Redes]]\n```\n[[Outra]]"
    )
    assert vault.read("Fundo/Sub") == "[acima](../Estudo/Redes%20de%20casa.md) e ![[Redes de casa]]"
    assert vault.read("Estudo/Redes de casa").endswith("[[Índice]] e [Índice](../%C3%8Dndice.md)")
    assert {hit.path for hit in vault.backlinks("Estudo/Redes de casa.md")} == {"Índice.md", "Fundo/Sub.md"}
    with pytest.raises(ValidationError):
        vault.rename("Índice", "Fundo/Sub")
    assert vault.rename("Índice", "índice") == "índice.md"
    assert [path.name for path in vault.folder.glob("*.md")] == ["índice.md"]


def test_a_name_used_twice_goes_to_the_nearest_note(vault):
    for name in ("A/Plano", "B/Plano"):
        vault.write(name, "x")
    vault.write("B/Lista", "[[Plano]] [[A/Plano]]")
    assert vault.outgoing("B/Lista.md") == ["B/Plano.md", "A/Plano.md"]
    vault.rename("A/Plano", "A/Meta")
    assert vault.read("B/Lista") == "[[Plano]] [[Meta]]"


def test_search_shows_the_best_first_and_where(vault):
    vault.write("Receitas", "# Doces\nBolo\n## Rede\nA rede de descanso fica no quintal")
    vault.write("Rede", "O cabo da rede. #casa/sala")
    assert [hit.path for hit in vault.search("REDE")] == ["Rede.md", "Receitas.md"]
    assert vault.search("descanso")[0] == ("Receitas.md", "A rede de descanso fica no quintal", "Rede")
    assert [hit.path for hit in vault.search("#casa")] == ["Rede.md"]
    vault.write("Rede", "Outro texto, de outro tamanho", "substituir")
    assert not vault.search("cabo")
    assert vault.read("Receitas", "rede") == "## Rede\nA rede de descanso fica no quintal"
    with pytest.raises(NotFoundError):
        vault.read("Receitas", "Salgados")


def test_saving_keeps_line_ends_and_the_version_of_someone_else(vault):
    path = vault.folder / "Windows.md"
    path.write_bytes(b"um\r\ndois")
    text, seen = vault.open("Windows")
    assert text == "um\ndois"
    seen, clash = vault.save("Windows", "um\ntrês", seen)
    assert not clash and path.read_bytes() == "um\r\ntrês".encode()
    path.write_text("do Obsidian", encoding="utf-8")
    seen, clash = vault.save("Windows", "daqui", seen)
    assert clash and vault.read("Windows") == "daqui"
    kept = list((vault.folder / ".trash").iterdir())
    assert [item.read_text(encoding="utf-8") for item in kept] == ["do Obsidian"]
    assert not list(vault.folder.glob("*.taskfy"))


def test_a_note_in_another_encoding_is_not_spoiled(vault):
    path = vault.folder / "Velha.md"
    path.write_bytes("ação".encode("latin-1"))
    for change in (lambda: vault.open("Velha"), lambda: vault.write("Velha", "x", "acrescentar")):
        with pytest.raises(ValidationError):
            change()
    assert path.read_bytes() == "ação".encode("latin-1")


def test_trash_brings_a_note_back(vault):
    vault.write("Ideias/App", "texto")
    kept = vault.remove("Ideias/App")
    assert not vault.index()
    assert vault.restore(kept, "Ideias/App") == "Ideias/App.md"
    assert vault.read("Ideias/App") == "texto"


def test_pictures_stay_inside_the_vault(vault, tmp_path):
    (tmp_path / "fora.png").write_bytes(b"x")
    (vault.folder / "anexos").mkdir()
    (vault.folder / "anexos" / "foto.png").write_bytes(b"x")
    assert vault.image("foto.png") == vault.folder / "anexos" / "foto.png"
    for bad in ("../fora.png", "//servidor/a.png", str(tmp_path / "fora.png"), "http://a/b.png", "foto.svg"):
        assert vault.image(bad) is None


def test_note_of_the_day_follows_the_settings_of_obsidian(vault):
    assert vault.daily(date(2026, 1, 5)) == "2026-01-05.md"
    vault.write("Modelos/Dia", "# {{title}}\n")
    settings = {"folder": "Diário", "format": "YYYY/MM-DD", "template": "Modelos/Dia"}
    (vault.folder / ".obsidian" / "daily-notes.json").write_text(json.dumps(settings), encoding="utf-8")
    assert vault.daily(date(2026, 1, 5)) == "Diário/2026/01-05.md"
    assert vault.read("Diário/2026/01-05") == "# 01-05\n"


def test_tasks_and_titles():
    text = "- [ ] um\n```\n- [ ] código\n```\n  1. [x] dois"
    assert toggle_task(toggle_task(text, 0), 1) == "- [x] um\n```\n- [ ] código\n```\n  1. [ ] dois"
    assert clean_title(' a/b: "c"? ') == "a b c"
    for bad in ("...", "CON", ""):
        with pytest.raises(ValidationError):
            clean_title(bad)


# Memory


def test_memory_gives_each_conversation_only_the_subjects(services):
    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    mind = services.agent_service.memory
    assert "(ainda vazia)" in mind.brief()
    use("lembrar", assunto="Projeto: Taskfy", resumo='Feito em "Python"', texto="Segredo do conteúdo")
    assert '- Projeto Taskfy: Feito em "Python"' in mind.brief() and "Segredo do conteúdo" not in mind.brief()
    use("lembrar", assunto="Projeto Taskfy", resumo="Python e Qt", texto="Mais", completar=True)
    read = use("ler_nota", nota="Memória da IA/Projeto Taskfy")
    assert "Segredo do conteúdo\n\nMais" in read and read.count("resumo:") == 1
    assert len(mind.items()) == 1 and mind.items()[0].summary == "Python e Qt"
    use("esquecer", assunto="Projeto Taskfy")
    assert not mind.items()


def test_memory_has_a_limit_in_every_conversation(services):
    mind = services.agent_service.memory
    for number in range(80):
        mind.remember(f"Assunto {number}", "r" * 150, "x")
    brief = mind.brief()
    assert len(brief) <= memory.BRIEF_LIMIT and "(e mais " in brief
    with pytest.raises(ValidationError):
        mind.remember("Longo", "r" * 161, "x")


def test_memory_turned_off_or_without_notes(services):
    mind = services.agent_service.memory
    services.settings_service.set_bool(memory.SETTING, False)
    assert mind.brief() == ""
    with pytest.raises(ValidationError):
        mind.remember("a", "b", "c")
    services.settings_service.set_bool(memory.SETTING, True)
    services.agent_service.use_vault(None)
    assert mind.brief() == ""
    with pytest.raises(ValidationError):
        ToolBox(services).call("buscar_notas", {})


def test_memory_stays_in_its_folder(services):
    services.agent_service.vault().write("Pessoal", "x")
    for subject in ("../Pessoal", "Memória da IA/../Pessoal"):
        with pytest.raises((ValidationError, NotFoundError)):
            services.agent_service.memory.forget(subject)
    assert services.agent_service.vault().read("Pessoal") == "x"


def test_a_long_note_is_given_in_parts(services):
    vault = services.agent_service.vault()
    vault.write("Longa", "# Um\n" + "a" * 13_000 + "\n# Dois\nfim")
    box = ToolBox(services)
    first = box.call("ler_nota", {"nota": "Longa"})
    assert first.startswith("[Nota longa. Seções:\n- Um\n- Dois]") and "inicio=12000" in first
    assert box.call("ler_nota", {"nota": "Longa", "secao": "Dois"}) == "# Dois\nfim"


@pytest.mark.skipif(os.name != "nt", reason="Junctions only exist on Windows.")
def test_a_junction_to_another_folder_is_not_followed(vault, tmp_path):
    import _winapi

    outside = tmp_path / "fora"
    outside.mkdir()
    (outside / "segredo.md").write_text("x", encoding="utf-8")
    _winapi.CreateJunction(str(outside), str(vault.folder / "atalho"))
    assert not vault.index()
    with pytest.raises(ValidationError):
        vault.read("atalho/segredo")


def test_the_note_becomes_common_markdown():
    from taskfy.core.vault_text import to_markdown

    asked = []
    text = (
        "---\ntags: x\n---\n> [!tip] Leia\n[[A b#C|ver]] #casa ![[f.png|90]] ![](http://fora/x.png) ==forte== %%oculto%%\n"
        "`[[código]]` https://a.b/#c [site](https://a.b) ^bloco\n```\n#não\n```"
    )
    found = to_markdown(text, lambda target, width: asked.append((target, width)) or (0 if target == "f.png" else None))
    assert asked == [("f.png", 90), ("http://fora/x.png", 0)]
    assert found == (
        "> **Leia**  \n[ver](nota:A%20b%23C) [#casa](etiqueta:casa) ![imagem](imagem:0) \\[imagem: x.png\\] **forte**  \n"
        "`[[código]]` https://a.b/#c [site](https://a.b)  \n```\n#não\n```"
    )
