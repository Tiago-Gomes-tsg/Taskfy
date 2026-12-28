"""The tables of the notes. celular/testes/bases.test.js compares the same rules with the phone."""

import time
from datetime import datetime

import pytest

from taskfy.core.base_language import Problem
from taskfy.core.bases import Base, Shelf, as_text, properties_of, set_property
from taskfy.core.errors import ValidationError
from taskfy.core.vault import Vault

NOW = datetime(2026, 12, 28, 10, 30)
BOOKS = """filters: 'file.hasTag("livro")'
views:
  - type: table
    name: Livros
    order: [file.name, nota]
    sort: [{property: nota, direction: DESC}]
"""


@pytest.fixture
def vault(tmp_path):
    vault = Vault.create(tmp_path / "notas")
    vault.write("Livros/Um", "---\nnota: 7\ntags: livro\n---\n")
    vault.write("Livros/Dois", "---\nnota: 10\ntags: livro\n---\n")
    vault.write("Solta", "nada")
    vault.write("Livros.base", BOOKS)
    return vault


def test_a_base_is_a_table_of_the_notes(vault):
    table = Base(vault.exact("Livros.base")).table(0, Shelf(vault.index().values()), NOW)
    assert as_text(table, 20) == "Nome | nota\nDois | 10\nUm | 7\n(2 notas)"
    assert as_text(table, 1).endswith("(1 de 2 notas)")


def test_a_base_is_not_a_note(vault):
    assert set(vault.index()) == {"Livros/Um.md", "Livros/Dois.md", "Solta.md"}
    kept = vault.remove("Livros.base")
    assert kept.endswith(".base")
    assert vault.restore(kept, "Livros.base") == "Livros.base"
    assert vault.rename("Livros.base", "Outra.base") == "Outra.base"
    with pytest.raises(ValidationError):
        vault.rename("Outra.base", "Nota")


def test_a_wrong_filter_is_told_and_not_ignored(vault):
    base = Base(BOOKS.replace("hasTag", "temEtiqueta"))
    with pytest.raises(Problem, match="temEtiqueta"):
        base.table(0, Shelf(vault.index().values()), NOW)


def test_a_property_changes_alone(vault):
    text = "---\n# meu comentário\nnota: 7 # sete\nautores:\n- A\n- B\ntags: livro\n---\ncorpo\n"
    assert set_property(text, "Autores", "C") == "---\n# meu comentário\nnota: 7 # sete\nautores:\n  - C\ntags: livro\n---\ncorpo\n"
    assert properties_of(set_property("corpo", "nota", "3")) == {"nota": 3}
    with pytest.raises(Problem):
        set_property("---\na:\n  b: 1\n---\n", "a", "2")


def test_expressions_that_never_end_are_stopped(vault):
    shelf = Shelf(vault.index().values())
    many = "[" + ",".join(["1"] * 100) + "]"
    base = Base("")
    base.data["formulas"] = {"x": f"{many}.map({many}.map({many}.map(value)))"}
    base.show(0, ["formula.x"])
    assert "longa demais" in base.table(0, shelf, NOW).problem


def test_the_page_shows_changes_and_saves_a_base(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from taskfy.app.bootstrap import build_services
    from taskfy.app.config import AppConfig
    from taskfy.ui.pages.notes_page import NotesPage

    _app = QApplication.instance() or QApplication([])
    services = build_services(AppConfig.for_testing(tmp_path / "pc"))
    services.agent_service.use_vault(tmp_path / "notas", create=True)
    vault = services.agent_service.vault()
    for name, text in (("Livros/Um", "nota: 7\ntags: livro\nlido: true"), ("Livros/Dois", "nota: 10\ntags: livro\nlido: false"), ("Solta", "nota: 1")):
        vault.write(name, f"---\n{text}\n---\n")
    page = NotesPage(services)
    page.resize(1100, 700)
    page.show()
    page.refresh()
    page.show_tab("bases")
    panel = page.bases

    def wait(check) -> None:
        for _ in range(250):
            if check():
                return
            QApplication.processEvents()
            time.sleep(0.02)
        raise AssertionError("demorou demais")

    def cells() -> list[list[str]]:
        return [[item.text() if (item := panel.table.item(line, column)) else "" for column in range(panel.table.columnCount())] for line in range(panel.table.rowCount())]

    def fill(dialog, **values) -> None:
        for key, value in values.items():
            widget = dialog.inputs[key]
            if hasattr(widget, "findData"):
                widget.setCurrentIndex(widget.findData(value))
            else:
                widget.setText(value)
        dialog.submitted.emit()

    import taskfy.ui.pages.bases_panel as module

    forms = []
    real = module.open_form
    monkeypatch.setattr(module, "open_form", lambda *args: forms.append(real(*args)) or forms[-1])
    panel.create()
    fill(forms[-1], name="Leituras", kind="tag", value="#livro")
    wait(lambda: panel.table_data is not None and panel.path == "Leituras.base")
    assert cells() == [["Dois", "não", "10"], ["Um", "sim", "7"]]
    panel.sort_by(2)
    wait(lambda: cells()[0][0] == "Um")
    assert "direction: ASC" in vault.exact("Leituras.base")
    panel._cell_chosen(panel.table.item(0, 2))
    fill(forms[-1], value="12")
    wait(lambda: cells()[0][0] == "Dois")
    assert "nota: 12" in vault.exact("Livros/Um")

    panel.edit_filters()
    panel.dialog.add("nota", ">", "11")
    panel.dialog.accepted.emit()
    wait(lambda: [line[0] for line in cells()] == ["Um"])
    panel.edit_columns()
    items = panel.dialog.content.itemAt(0).widget()
    items.item(1).setCheckState(Qt.CheckState.Unchecked)
    panel.dialog.accepted.emit()
    wait(lambda: cells() == [["Um", "12"]])
    for kind in ("cards", "list"):
        panel.add_view()
        fill(forms[-1], name=kind, kind=kind, group="lido")
        wait(lambda kind=kind: panel.table_data.kind == kind)
        assert panel.cards.item(0).text() == "sim  (1)"
        assert panel.cards.item(1).data(Qt.ItemDataRole.UserRole) == "Livros/Um.md"
    panel.edit_text()
    fill(forms[-1], text="views: 3")
    assert panel.base
    vault.write("Leituras.base", "filters: 'foo(1)'", "substituir")
    page._look()
    wait(lambda: panel.body.currentWidget() is panel.wrong)
    assert "foo" in panel.wrong_text.text()
    page.close()


def test_the_ai_reads_a_base_and_writes_one(tmp_path):
    from taskfy.app.bootstrap import build_services
    from taskfy.app.config import AppConfig
    from taskfy.integrations.agents.tools_server import ToolBox

    services = build_services(AppConfig.for_testing(tmp_path / "pc"))
    services.agent_service.use_vault(tmp_path / "notas", create=True)
    services.agent_service.vault().write("Livros/Um", "---\nnota: 7\ntags: livro\n---\n")
    box = ToolBox(services)
    assert box.call("consultar_base", {}) == "Nenhuma base ainda."
    box.call("escrever_nota", {"nota": "Listas/Livros.base", "texto": BOOKS})
    assert box.call("consultar_base", {}) == "Listas/Livros"
    assert box.call("consultar_base", {"base": "livros"}) == "Nome | nota\nUm | 7\n(1 nota)"
    for wrong in ({"base": "x"}, {"base": "Livros", "visao": "x"}):
        with pytest.raises(ValidationError):
            box.call("consultar_base", wrong)
    with pytest.raises(ValidationError):
        box.call("escrever_nota", {"nota": "Torta.base", "texto": "views: 3"})
