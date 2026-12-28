from __future__ import annotations

import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.vault import Vault
from taskfy.ui.components import note_map
from taskfy.ui.components.note_reader import NO_MARKER
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def vault(tmp_path):
    vault = Vault.create(tmp_path / "notas")
    vault.write("Projetos/App", "# App\nVer [[Ideias]] e #trabalho\n- [ ] começar\n- [x] pensar\n\n## Fim\ntexto")
    vault.write("Ideias", "Do [[App]]")
    vault.write("Memória da IA/Gostos", '---\nresumo: "Prefere respostas curtas"\n---\nSempre.')
    return vault


@pytest.fixture()
def window(tmp_path, vault):
    app = QApplication.instance() or QApplication([])
    services = build_services(AppConfig.for_testing(tmp_path / "dados"))
    services.agent_service.use_vault(vault.folder)
    window = MainWindow(services)
    window.show()
    window.show_page("notes")
    wait(lambda: window.pages["notes"].notes)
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


def test_without_a_folder_the_page_offers_one(window):
    page = window.pages["notes"]
    page.use_folder(None)
    assert page.stack.currentWidget() is page.welcome and page.new_button.isHidden()


def test_opens_follows_links_and_marks_a_task(window, vault):
    page = window.pages["notes"]
    page.open_note("Projetos/App.md")
    assert "Ver Ideias e #trabalho" in page.reader.toPlainText()
    page.reader.task_toggled.emit(0)
    assert "- [x] começar" in vault.read("Projetos/App")
    page.follow("Ideias")
    assert page.path == "Ideias.md"
    page.follow("App#Fim")
    assert page.path == "Projetos/App.md"
    page.follow("Nova ideia")
    assert vault.read("Nova ideia") == "" and page.editing


def test_a_click_on_the_box_marks_the_right_task(window, vault):
    page = window.pages["notes"]
    page.open_note("Projetos/App.md")
    QApplication.processEvents()
    block = page.reader.document().begin()
    while block.blockFormat().marker() == NO_MARKER or block.text() != "pensar":
        block = block.next()
    place = page.reader.cursorRect(QTextCursor(block))
    QTest.mouseClick(page.reader.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(place.left() - 10, place.center().y()))
    assert "- [ ] começar\n- [ ] pensar" in vault.read("Projetos/App")


def test_what_is_typed_is_saved_and_survives_a_change_from_outside(window, vault):
    page = window.pages["notes"]
    page.open_note("Ideias.md", edit=True)
    page.editor.setPlainText("Daqui")
    (vault.folder / "Ideias.md").write_text("Do Obsidian, mais longo", encoding="utf-8")
    page._look()
    wait(lambda: not page._looking)
    assert page.editor.toPlainText() == "Daqui"
    window.show_page("tasks")
    assert vault.read("Ideias") == "Daqui"
    assert [item.read_text(encoding="utf-8") for item in (vault.folder / ".trash").iterdir()] == ["Do Obsidian, mais longo"]


def test_only_looking_at_a_note_does_not_write_it(window, vault):
    page = window.pages["notes"]
    before = (vault.folder / "Ideias.md").stat().st_mtime_ns
    page.open_note("Ideias.md")
    page._toggle_mode()
    page.refresh()
    QTest.qWait(50)
    window.show_page("tasks")
    assert not page._dirty and (vault.folder / "Ideias.md").stat().st_mtime_ns == before


def test_shows_what_the_ai_wrote_in_the_open_note(window, vault):
    page = window.pages["notes"]
    page.open_note("Ideias.md")
    vault.write("Ideias", "linha da IA", "acrescentar")
    page._look()
    wait(lambda: "linha da IA" in page.reader.toPlainText())


def test_text_that_could_not_be_saved_stays(window, vault, monkeypatch):
    page = window.pages["notes"]
    page.open_note("Ideias.md", edit=True)
    page.editor.setPlainText("precioso")

    def full(*_args):
        raise OSError("disco cheio")

    monkeypatch.setattr(Vault, "save", full)
    page.open_note("Projetos/App.md")
    assert page.path == "Ideias.md" and page.editor.toPlainText() == "precioso"
    monkeypatch.undo()
    page.flush()
    assert vault.read("Ideias") == "precioso"


def test_search_delete_and_undo(window, vault):
    page = window.pages["notes"]
    page.search.setText("#trabalho")
    wait(lambda: page.lists.currentWidget() is page.results)
    assert page.results.count() == 1
    page._result_chosen(page.results.item(0))
    page.delete_note()
    assert not (vault.folder / "Projetos" / "App.md").exists()
    window._toast.action.click()
    assert vault.read("Projetos/App").startswith("# App")


def test_names_are_offered_after_the_brackets(window):
    page = window.pages["notes"]
    page.open_note("Ideias.md", edit=True)
    editor = page.editor
    editor.clear()
    window.activateWindow()
    editor.setFocus()
    QTest.keyClicks(editor, "[[ap")
    assert editor.completer.currentCompletion() == "App"
    editor._complete("App")
    assert editor.toPlainText() == "[[App]]"
    editor.setPlainText("1. um")
    editor.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert editor.toPlainText() == "1. um\n2. "
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert editor.toPlainText() == "1. um\n"


def test_only_pictures_of_the_folder_are_loaded(window, vault, tmp_path):
    for place in (vault.folder / "dentro.png", tmp_path / "fora.png"):
        image = QImage(900, 300, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        assert image.save(str(place))
    outside = (tmp_path / "fora.png").as_posix()
    vault.write("Fotos", f"![[dentro.png]]\n\n![x][ref]\n\n![y](file:///{outside}) ![z](../fora.png)\n\n[ref]: file:///{outside}")
    page = window.pages["notes"]
    page.open_note("Fotos.md")
    assert [path.name for path, _width in page.reader._pictures] == ["dentro.png"]
    names = []
    block = page.reader.document().begin()
    while block.isValid():
        pieces = block.begin()
        while not pieces.atEnd():
            form = pieces.fragment().charFormat()
            if form.isImageFormat():
                names.append(form.toImageFormat().name())
            pieces += 1
        block = block.next()
    assert names == ["imagem:0"]


def test_map_memory_and_talking_about_a_note(window, vault):
    page = window.pages["notes"]
    page.show_tab("map")
    wait(lambda: len(page.map.notes) == 3)
    assert len(page.map.pairs) == 1
    page.show_tab("memory")
    page.memory_on.setChecked(False)
    assert page.service.memory.brief() == ""
    page.memory_on.setChecked(True)
    assert "Prefere respostas curtas" in page.service.memory.brief()
    page.open_note("Ideias.md")
    page.talk()
    assert "“Ideias”" in window.pages["agent"].composer.toPlainText()


def open_map(page):
    page.show_tab("map")
    wait(lambda: len(page.map.notes) == 3)
    QTest.qWait(50)  # The text above it takes its final height.
    return page.map


def seen(chart, index: int) -> QPoint:
    return QPointF(*chart._screen()[index, :2]).toPoint()


def drag(chart, start: QPoint, end: QPoint) -> None:
    QTest.mousePress(chart, Qt.MouseButton.LeftButton, pos=start)
    for part in (0.3, 0.6, 1.0):
        QTest.mouseMove(chart, start + (end - start) * part)
        QApplication.processEvents()
    QTest.mouseRelease(chart, Qt.MouseButton.LeftButton, pos=end)


@pytest.mark.parametrize("deep", [False, True])
def test_points_are_dragged_kept_and_organized_again(window, vault, deep):
    page = window.pages["notes"]
    chart = open_map(page)
    page.show_map_as("globe" if deep else "flat")
    kind = "globe" if deep else "flat"
    index = int(chart._screen()[:, 2].argmax())
    tidy, start = chart._places[kind].copy(), seen(chart, index)
    end = start + QPoint(-60 if start.x() > chart.width() / 2 else 60, 40 if start.y() < chart.height() / 2 else -40)
    drag(chart, start, end)
    assert (seen(chart, index) - end).manhattanLength() < 8 and page.path == ""  # It went with the mouse, and no note was opened.
    assert list(chart.moved[kind]) == [chart.notes[index].path]
    page._draw_map()  # As when a note changes.
    wait(lambda: page._maps and not page._pool.activeThreadCount())
    QApplication.processEvents()
    other = note_map.NoteMap()
    other.restore(page.settings.get("notes.map"))
    assert other.deep is deep and other.moved == chart.moved
    chart.organize()
    wait(lambda: not chart._animation)
    assert abs(chart._places[kind] - tidy).max() < 1e-9 and not chart.moved[kind]
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=seen(chart, index))
    assert page.path == chart.notes[index].path


def test_the_plane_never_gets_lost_and_comes_back_to_the_middle(window):
    page = window.pages["notes"]
    chart = open_map(page)
    first = chart._screen().copy()
    for _ in range(30):
        chart._push(500, -300)
    places = chart._screen()
    assert ((places[:, 0] > 0) & (places[:, 0] < chart.width()) & (places[:, 1] > 0) & (places[:, 1] < chart.height())).any()
    chart.center()
    wait(lambda: not chart._animation)
    assert abs(chart._screen() - first).max() < 1


def test_the_globe_turns_alone_rests_when_touched_and_stops_when_hidden(window, monkeypatch):
    monkeypatch.setattr(note_map, "REST_S", 0.3)
    page = window.pages["notes"]
    chart = open_map(page)
    assert not chart._timer.isActive()  # The plane does not move alone.
    page.show_map_as("globe")
    before = chart._yaw
    wait(lambda: chart._yaw > before)
    corner = QPoint(5, 5)
    QTest.mousePress(chart, Qt.MouseButton.LeftButton, pos=corner)
    held = chart._yaw
    QTest.qWait(150)
    assert chart._yaw == held
    QTest.mouseRelease(chart, Qt.MouseButton.LeftButton, pos=corner)
    QTest.qWait(100)
    assert chart._yaw == held
    wait(lambda: chart._yaw > held)
    page.show_tab("notes")
    assert not chart._timer.isActive()


def test_names_never_cover_one_another():
    wanted = [(index, 100 + index * 7, 100 + index % 5 * 9, 6, 90) for index in range(25)]
    points = np.array([[x, y, size] for _index, x, y, size, _width in wanted])
    places = note_map.place_names(wanted, points, {}, 18, (400, 300))
    boxes = [(left, top, left + 90, top + 18) for left, top in places.values()]
    assert 3 < len(boxes) < 25
    for one, first in enumerate(boxes):
        assert first[0] >= 0 and first[2] <= 400
        for second in boxes[one + 1 :]:
            assert first[2] <= second[0] or second[2] <= first[0] or first[3] <= second[1] or second[3] <= first[1]


@pytest.mark.parametrize("text", ["", "x", "[]", "{}", '{"deep": true, "moved": {"flat": {"a.md": ["x", 1]}, "globe": {}}}', '{"moved": null}'])
def test_strange_settings_of_the_map_are_ignored(window, text):
    chart = note_map.NoteMap()
    chart.restore(text)
    assert chart.moved == {"flat": {}, "globe": {}}


def test_notes_that_disappeared_come_back_only_when_asked(window, vault):
    page, shared = window.pages["notes"], window.services.shared_notes
    for number in range(8):
        vault.write(f"Nota {number}", str(number))
    shared.join()
    shared.collect()
    for number in range(8):
        (vault.folder / f"Nota {number}.md").unlink()
    shared.collect()
    page._look()
    wait(page.notice.isVisible)
    assert page.join_button.text() == "Trazer de volta" and page.delete_button.isVisible()
    if folder := os.environ.get("TASKFY_FOTOS"):
        window.resize(1280, 800)
        QApplication.processEvents()
        window.grab().save(f"{folder}/aviso.png")
    page.later_button.click()
    page._look()
    wait(lambda: not page.notice.isVisible())
    page.join_button.click()
    wait(lambda: len(vault.files()) == 11)
    wait(lambda: not page.notice.isVisible() and not shared.state())
