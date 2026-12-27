from __future__ import annotations

import os
import sqlite3
import time
import zipfile
from threading import Event

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit, QListWidget, QPushButton

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.notebook_text import (
    PASSAGE,
    cited,
    read_generated_cards,
    read_plain,
    search_terms,
    split,
)
from taskfy.core.services import notebook_service
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.ui.pages.notebooks_page import ListDialog
from taskfy.ui.windows.main_window import MainWindow

FIREWALL = "O firewall filtra o tráfego da rede e bloqueia conexões que as regras não permitem."
CRYPTO = "A criptografia assimétrica usa uma chave pública e uma chave privada."


class FakeAssistant:
    def __init__(self, answer: str = "", available: bool = True):
        self.answer, self.available = answer, available
        self.prompts: list[str] = []

    def can_ask(self) -> bool:
        return self.available

    def ask(self, system: str, prompt: str, stop: Event) -> str:
        self.prompts.append(prompt)
        return self.answer


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path / "dados"))


@pytest.fixture()
def service(services):
    return services.notebook_service


def filled(service, name: str = "Segurança"):
    notebook = service.create(name)
    service.add_text(notebook.id, "Redes", FIREWALL)
    service.add_text(notebook.id, "Cifras", CRYPTO)
    return notebook


def make_pdf(path, pages: list[str]) -> None:
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for number, text in enumerate(pages):
        content = f"BT /F1 9 Tf 20 700 Td ({text}) Tj ET"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {5 + 2 * number} 0 R"
            " /Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    data, offsets = b"%PDF-1.4\n", []
    for number, item in enumerate(objects, start=1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{item}\nendobj\n".encode("cp1252")
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    end = f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    path.write_bytes(data + f"{end}startxref\n{len(data)}\n%%EOF".encode())


# Text


def test_passages_end_with_a_sentence_and_lose_nothing():
    text = " ".join(f"Esta é a frase número {n} do texto." for n in range(200))
    passages = split(text, "p. 1")
    assert " ".join(item.text for item in passages) == text
    assert all(len(item.text) <= PASSAGE and item.text.endswith(".") for item in passages)
    assert {item.place for item in passages} == {"p. 1"}


def test_very_long_words_and_broken_lines():
    assert "".join(item.text for item in split("x" * 2500)) == "x" * 2500
    assert split("A segu-\nrança da\nrede.")[0].text == "A segurança da rede."
    assert split(" \n\n ") == []


def test_search_terms_leave_common_words_out():
    assert search_terms("O que é um firewall?") == '"firewa"*'
    assert search_terms('" OR * NEAR(') .count('"') % 2 == 0
    assert search_terms("o que é isso?") == ""


def test_only_real_citations_count():
    assert cited("Sim [2], e também [1, 3] e [9]. [0]", 3) == [2, 1, 3]


def test_cards_written_by_the_ai():
    text = "Aqui estão:\n**P:** O que é firewall? [1]\n**R:** Um filtro de rede [1, 2]\n\n2. Pergunta: Dois?\nResposta: Sim"
    assert read_generated_cards(text) == [("O que é firewall?", "Um filtro de rede"), ("Dois?", "Sim")]
    assert read_generated_cards("Não consigo.") == []


def test_plain_files_in_any_encoding(tmp_path):
    path = tmp_path / "nota.txt"
    for encoding in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
        path.write_text("Ação", encoding=encoding)
        assert read_plain(path) == "Ação"
    path = tmp_path / "quebrado.docx"
    path.write_bytes(b"nada")
    with pytest.raises(ValidationError):
        read_plain(path)


# Sources


def test_a_pdf_remembers_the_page(service, tmp_path):
    path = tmp_path / "Apostila.pdf"
    make_pdf(path, [FIREWALL, CRYPTO])
    notebook = service.create("PDF")
    service.add_file(notebook.id, path)
    citation = service.ask(notebook.id, "criptografia", Event()).citations[0]
    assert (citation.title, citation.place) == ("Apostila", "p. 2")


def test_word_and_epub(service, tmp_path):
    word = tmp_path / "Aula.docx"
    space = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(word, "w") as archive:
        body = f"<w:p><w:r><w:t>{FIREWALL}</w:t></w:r></w:p>"
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{space}">{body}</w:document>')
    book = tmp_path / "Livro.epub"
    with zipfile.ZipFile(book, "w") as archive:
        archive.writestr("a.xhtml", f"<html><body><p>{CRYPTO}</p></body></html>")
    notebook = service.create("Arquivos")
    service.add_file(notebook.id, word)
    service.add_file(notebook.id, book)
    assert service.ask(notebook.id, "firewall", Event()).citations[0].title == "Aula"
    assert service.ask(notebook.id, "assimétrica", Event()).citations[0].place == "parte 1"


def test_a_source_without_text_is_refused(service, tmp_path):
    path = tmp_path / "Escaneado.pdf"
    make_pdf(path, [""])
    notebook = service.create("Vazio")
    with pytest.raises(ValidationError, match="não tem texto"):
        service.add_file(notebook.id, path)
    with pytest.raises(ValidationError, match="não foi encontrado"):
        service.add_file(notebook.id, tmp_path / "sumiu.pdf")
    assert service.sources(notebook.id) == []


def test_deleting_removes_the_text_too(service, services):
    notebook, other = filled(service), filled(service, "Outro")
    service.remove_source(service.sources(notebook.id)[0].id)
    assert service.ask(notebook.id, "firewall", Event()).citations == []
    service.delete(notebook.id)
    with sqlite3.connect(services.config.db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM notebook_passages").fetchone()[0] == 2
    assert len(service.ask(other.id, "firewall", Event()).citations) == 1


# Questions


def test_without_ai_the_passages_answer(service):
    notebook = filled(service)
    entry = service.ask(notebook.id, "como funcionam os FIREWALLS", Event())
    assert (entry.kind, [item.text for item in entry.citations]) == ("search", [FIREWALL])
    assert "Nenhum trecho" in service.ask(notebook.id, "culinária", Event()).body
    service.assistant = FakeAssistant(available=False)
    assert not service.has_ai
    with pytest.raises(TaskfyError):
        service.summarize(notebook.id, Event())


def test_an_answer_points_to_its_passages(service):
    notebook = filled(service)
    service.assistant = assistant = FakeAssistant("Usa duas chaves [2]. Filtra a rede [1][7].")
    entry = service.ask(notebook.id, "firewall e criptografia", Event())
    sent = assistant.prompts[0]
    second = CRYPTO if sent.index(CRYPTO) > sent.index(FIREWALL) else FIREWALL
    assert entry.body == "Usa duas chaves [1]. Filtra a rede [2]."
    assert entry.citations[0].text == second
    assert service.entries(notebook.id)[0].citations == entry.citations


def test_a_question_without_keywords_still_gets_material(service):
    notebook = filled(service)
    service.assistant = assistant = FakeAssistant("Segurança [1].")
    service.ask(notebook.id, "sobre o que é isso?", Event())
    assert FIREWALL in assistant.prompts[0]


def test_long_material_is_sampled_along_the_source(service, monkeypatch):
    monkeypatch.setattr(notebook_service, "MAX_PROMPT", 5000)
    notebook = service.create("Longo")
    service.add_text(notebook.id, "Livro", " ".join(f"Frase {n} com algum conteúdo." for n in range(2000)))
    service.assistant = assistant = FakeAssistant("Resumo [1].")
    assert not service.covers_everything(notebook.id)
    service.summarize(notebook.id, Event())
    assert len(assistant.prompts[0]) < 6500
    assert "Frase 0 " in assistant.prompts[0]
    assert any(f"Frase {n} " in assistant.prompts[0] for n in range(1500, 2000))


def test_a_cancelled_answer_is_not_saved(service):
    notebook = filled(service)
    service.assistant = FakeAssistant("Tarde demais")
    stop = Event()
    stop.set()
    with pytest.raises(ValidationError, match="cancelado"):
        service.ask(notebook.id, "firewall", stop)
    assert service.entries(notebook.id) == []


def test_a_citation_survives_its_source(service):
    notebook = filled(service)
    citation = service.ask(notebook.id, "firewall", Event()).citations[0]
    service.remove_source(citation.source_id)
    assert service.context(citation) == FIREWALL


# Page


@pytest.fixture()
def window(services):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.show()
    window.show_page("notebooks")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    app.processEvents()


def wait(condition, seconds: float = 8) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "a tela não chegou ao estado esperado"
        QApplication.processEvents()
        time.sleep(0.005)


def test_page_adds_files_and_reports_the_bad_one(window, service, tmp_path):
    page = window.pages["notebooks"]
    page.open(service.create("Tela"))
    assert not page.ask_button.isEnabled()
    good, bad = tmp_path / "boa.txt", tmp_path / "ruim.txt"
    good.write_text(FIREWALL, encoding="utf-8")
    bad.write_text("", encoding="utf-8")
    page.add_files([good, bad])
    wait(lambda: page.ask_button.isEnabled())
    assert [source.title for source in service.sources(page.notebook.id)] == ["boa"]
    assert page.ask_button.text() == "Buscar"
    assert page.summary_button.isHidden()


def test_page_shows_the_answer_and_opens_the_passage(window, service):
    service.assistant = FakeAssistant("Filtra <b>a</b> rede [1].")
    page = window.pages["notebooks"]
    page.open(filled(service))
    page.question.setText("firewall")
    page.ask()
    wait(lambda: service.entries(page.notebook.id) and not page.stop)
    body = next(item for item in page.detail.findChildren(QLabel) if 'href="1"' in item.text())
    assert "&lt;b&gt;" in body.text()
    body.linkActivated.emit("1")
    QApplication.processEvents()
    dialog = window.findChild(ListDialog)
    assert any(FIREWALL in item.text() for item in dialog.findChildren(QLabel))
    dialog.closed.emit()
    QTest.qWait(20)
    assert window.findChild(ListDialog) is None


def test_page_saves_only_the_chosen_cards(window, service, services):
    service.assistant = FakeAssistant("P: Um?\nR: 1\n\nP: Dois?\nR: 2")
    page = window.pages["notebooks"]
    page.open(filled(service))
    page.suggest_cards()
    wait(lambda: window.findChild(ListDialog) is not None)
    dialog = window.findChild(ListDialog)
    dialog.findChildren(QCheckBox)[0].setChecked(False)
    next(item for item in dialog.findChildren(QPushButton) if item.text() == "Salvar cartões").click()
    assert [card.front for card in services.flashcard_service.list_cards()] == ["Dois?"]


def test_leaving_the_notebook_stops_the_answer(window, service):
    class Slow(FakeAssistant):
        def ask(self, system, prompt, stop):
            assert stop.wait(5)
            raise ValidationError("Pedido cancelado.")

    service.assistant = Slow()
    page = window.pages["notebooks"]
    notebook = filled(service)
    page.open(notebook)
    page.summarize()
    assert page.stop_button.isVisible()
    page.show_overview()
    page.open(notebook)
    assert page.stop is None
    assert page.ask_button.isEnabled()
    assert service.entries(notebook.id) == []


def test_guide_and_studying_with_the_agent(services, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    try:
        notebook = filled(services.notebook_service)
        window.show_page("notebooks")
        page = window.pages["notebooks"]
        page.show_guide()
        app.processEvents()
        dialog = window.findChildren(ListDialog)[-1]
        shown = " ".join(item.text() for item in dialog.findChildren(QLabel))
        assert "NotebookLM" in shown and "Falta conectar uma IA" in shown and services.agent_service.name() in shown
        assert "{name}" not in shown
        dialog.closed.emit()
        page.open(notebook)
        assert page.study_button.isHidden()
        page.service.assistant = FakeAssistant("x")
        page.refresh()
        assert not page.study_button.isHidden() and page.study_button.isEnabled()
        agent = window.pages["agent"]
        sent: list[str] = []
        monkeypatch.setattr(agent, "send", lambda: sent.append(agent.composer.toPlainText()))
        page.study_requested.emit("Me explique")
        assert sent == ["Me explique"] and window.stack.currentWidget() is agent
    finally:
        window.close()


def test_agent_studies_with_the_person(services, tmp_path):
    box = ToolBox(services)
    notebook = filled(services.notebook_service)
    found = box.call("buscar_no_caderno", {"id": notebook.id, "pergunta": "Quem bloqueia conexões?"})
    assert found.startswith("[Redes]") and "criptografia" not in found
    assert not services.notebook_service.entries(notebook.id)
    assert "Nenhum trecho" in box.call("buscar_no_caderno", {"id": notebook.id, "pergunta": "zebra"})
    said = box.call("adicionar_ao_caderno", {"caderno": " segurança ", "titulo": "Aula", "texto": "VPN é um túnel."})
    assert said == "“Aula” adicionado ao Caderno Segurança."
    before = len(services.notebook_service.list_notebooks())
    secret = tmp_path / "segredo.txt"
    secret.write_text("Texto que a pessoa não compartilhou com ninguém, nunca.", encoding="utf-8")
    for wrong in ({}, {"texto": "a", "livro": 1}, {"livro": 999}, {"arquivo": str(secret)}, {"arquivo": "segredo"}):
        with pytest.raises(TaskfyError):
            box.call("adicionar_ao_caderno", {"caderno": "Novo"} | wrong)
    assert len(services.notebook_service.list_notebooks()) == before
    deck, _added = services.flashcard_service.import_cards("Segurança", [("O que é VPN?", "Um túnel")])
    card = services.flashcard_service.list_cards(deck.id)[0]
    assert box.call("responder_cartao", {"id": card.id, "resultado": "errei"}).endswith("ainda hoje.")
    assert box.call("responder_cartao", {"id": card.id, "resultado": "bom"}).endswith("amanhã.")
    with pytest.raises(TaskfyError):
        box.call("responder_cartao", {"id": card.id, "resultado": "again"})
    assert services.flashcard_service.review_summary()["today"] == 2


# Materials and homework on the page


def test_materials_homework_and_the_lock(tmp_path):
    app = QApplication.instance() or QApplication([])
    root = tmp_path / "Aulas"
    (root / "Redes").mkdir(parents=True)
    (root / "Redes" / "Aula 1.mp4").write_bytes(b"video")
    (root / "Redes" / "Aula 1.srt").write_text("1\n00:01:05,000 --> 00:01:09,000\n" + FIREWALL, encoding="utf-8")
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path / "dados")))
    window.show()
    window.show_page("notebooks")
    page, services = window.pages["notebooks"], window.services
    notebook = services.notebook_service.create("Redes")
    page.show_tab("materials")
    services.material_service.choose(root)
    services.material_service.scan()
    page.materials_panel.refresh()
    app.processEvents()
    assert "Aula 1" in [item.toolTip() or item.text() for item in page.materials_panel.findChildren(QLabel)]
    lesson = services.material_service.courses()[0][1][0]
    services.material_service.use(lesson, notebook.id)
    end = time.monotonic() + 10
    while services.material_service._working and time.monotonic() < end:
        QTest.qWait(20)
    page.open(notebook)
    (source,) = services.notebook_service.sources(notebook.id)
    page._switch_ai(source)
    assert not services.notebook_service.sources(notebook.id)[0].for_ai
    assert not services.material_service.get(lesson.id).for_ai
    entry = services.notebook_service.ask(notebook.id, "firewall", Event(), only_search=True)
    page.show_citation(entry.citations[0])
    app.processEvents()
    assert any(item.text() == "Assistir neste ponto" for item in window.findChildren(QPushButton))
    window.services.material_service.close()
    page.show_tab("homework")
    page.show_tab("achievements")
    page.lesson = lesson
    page._keep_place(30_000, 100_000)
    assert services.material_service.get(lesson.id).stopped_at == 30
    page._keep_place(99_000, 100_000)
    assert services.material_service.get(lesson.id).seen_at
    window.force_quit = True
    window.close()
    app.processEvents()


# Notes of the vault as sources


@pytest.fixture()
def vault(services, tmp_path):
    folder = tmp_path / "cofre"
    services.settings_service.set("agent.vault", str(folder))
    folder.mkdir()
    return services.agent_service.vault()


def test_split_note_keeps_the_heading_and_skips_the_properties():
    text = "---\ntags: [rede]\n---\nComeço.\n\n# Firewall\nFiltra pacotes.\n\n## Vazio\n\n## Portas\n```\n# não é título\n```"
    assert [(item.text, item.place) for item in notebook_service.split_note(text)] == [
        ("Começo.", ""), ("Firewall Filtra pacotes.", "Firewall"), ("Portas ``` # não é título ```", "Portas"),
    ]  # fmt: skip
    assert notebook_service.split_note("---\na: 1\n---\n# Só o título") == []


def test_a_note_is_a_source_that_follows_its_file(services, service, vault):
    vault.write("Aulas/Redes.md", f"# Firewall\n{FIREWALL}")
    notebook = service.create("Redes")
    source = service.add_note(notebook.id, "Aulas/Redes.md")
    assert (source.title, source.kind) == ("Aulas/Redes", "note")
    assert service.find(notebook.id, "quem bloqueia conexões", 5)[0].place == "Firewall"
    with pytest.raises(ValidationError, match="já é uma fonte"):
        service.add_note(notebook.id, "aulas/redes")
    service.notebooks.add_entry(notebook.id, "summary", "Resumo", "Antes")
    assert service.summary(notebook.id)

    vault.write("Aulas/Redes.md", f"# Cifras\n{CRYPTO}", "substituir")
    later = time.time() + 60
    os.utime(vault.folder / "Aulas/Redes.md", (later, later))
    assert not service.find(notebook.id, "firewall", 5)
    assert service.find(notebook.id, "chave pública", 5)[0].place == "Cifras"
    assert service.summary(notebook.id) is None  # It tells about the old text.
    ids = [item.id for item in service.passages(notebook.id)]
    assert ids == [item.id for item in service.passages(notebook.id)]  # Nothing is written while the note is the same.

    vault.remove("Aulas/Redes.md")
    assert service.note_stamp(source) is None
    assert service.find(notebook.id, "chave pública", 5)  # The last text stays.
    services.settings_service.set("agent.vault", "")
    assert service.passages(notebook.id)
    with pytest.raises(ValidationError, match="pasta de notas"):
        service.add_note(notebook.id, "Aulas/Redes.md")


def test_a_source_with_a_bad_name_from_another_device_reads_nothing_outside(service, vault, tmp_path):
    (tmp_path / "fora.md").write_text(FIREWALL, encoding="utf-8")
    notebook = service.create("Redes")
    source = service.notebooks.add_source(notebook.id, "../fora", "note", [notebook_service.Passage("texto guardado")])
    assert service.note_stamp(source) is None
    assert [item.text for item in service.passages(notebook.id)] == ["texto guardado"]


def test_agent_adds_a_note_to_a_notebook(services, vault):
    vault.write("Redes.md", FIREWALL)
    box = ToolBox(services)
    assert box.call("adicionar_ao_caderno", {"caderno": "Prova", "nota": "Redes"}) == "“Redes” adicionado ao Caderno Prova, que foi criado agora."
    for wrong in ({"nota": "Outra"}, {"nota": "Redes", "texto": "a"}):
        with pytest.raises(TaskfyError):
            box.call("adicionar_ao_caderno", {"caderno": "Novo"} | wrong)
    assert [item.name for item in services.notebook_service.list_notebooks()] == ["Prova"]


def test_page_adds_the_chosen_notes(window, service, vault):
    vault.write("Aulas/Redes.md", FIREWALL)
    vault.write("Cifras.md", CRYPTO)
    vault.write("Memória da IA/Gostos.md", "Prefere respostas curtas.")
    page = window.pages["notebooks"]
    notebook = service.create("Prova")
    page.open(notebook)
    page.pick_notes()
    dialog = window.findChild(ListDialog)
    notes = dialog.findChild(QListWidget)
    items = [notes.item(index) for index in range(notes.count())]
    assert [item.text() for item in items] == ["Aulas/Redes", "Cifras"]  # The memory of the AI stays out.
    dialog.findChild(QLineEdit).setText("REDES")
    assert [item.isHidden() for item in items] == [False, True]
    items[0].setCheckState(Qt.CheckState.Checked)
    next(item for item in dialog.findChildren(QPushButton) if item.text() == "Adicionar").click()
    wait(lambda: service.sources(notebook.id) and not page._loading_sources)
    assert [(item.title, item.kind) for item in service.sources(notebook.id)] == [("Aulas/Redes", "note")]
    vault.remove("Aulas/Redes.md")
    page.refresh()
    assert any("vale o último texto" in item.text() for item in page.findChildren(QLabel))
