from __future__ import annotations

import json
import os
from datetime import timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.time_utils import utc_now
from taskfy.ui import motion
from taskfy.ui.components.side_blocks import BLOCKS
from taskfy.ui.components.sidebar import (
    GROUP_ICONS,
    NARROW,
    NAVIGATION,
    SETTING,
    STANDARD,
    read_choice,
)
from taskfy.ui.dialogs.sidebar_dialog import SidebarDialog
from taskfy.ui.motion import Button
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.resize(window.minimumSize())
    window.show()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def shown(window) -> list[str]:
    return [key for key in BLOCKS if key in window.sidebar.blocks and not window.sidebar.blocks[key].isHidden()]


def lines(window, key: str) -> list[str]:
    return [item.accessibleName() for item in window.sidebar.blocks[key].findChildren(Button)]


def choose(window, **changes) -> None:
    window.sidebar.choose(window.sidebar.choice | changes)
    QApplication.processEvents()


def test_every_group_has_an_icon():
    assert {title for title, _entries in NAVIGATION} == set(GROUP_ICONS)


def test_a_group_opens_with_a_click_and_closes_the_others(window, monkeypatch):
    monkeypatch.setattr(motion, "on", lambda: False)
    groups = window.sidebar.groups
    assert not any(head.open for head, _holder in groups.values())
    groups["Estudo"][0].click()
    groups["Lazer"][0].click()
    assert [title for title, (head, holder) in groups.items() if head.open and not holder.isHidden()] == ["Lazer"]
    groups["Lazer"][0].click()
    assert groups["Lazer"][1].isHidden()


def test_the_group_of_the_open_page_opens_by_itself(window):
    window.show_page("settings")
    assert [title for title, (head, _holder) in window.sidebar.groups.items() if head.open] == ["Sistema"]
    window.show_page("tasks")
    assert not any(head.open for head, _holder in window.sidebar.groups.values())


def test_a_pinned_page_leaves_its_group_and_is_remembered(window):
    window.sidebar.pin("games", True)
    QApplication.processEvents()
    assert not window.sidebar.groups["Lazer"][1].isAncestorOf(window.sidebar.buttons["games"])
    assert "games" in json.loads(window.services.settings_service.get(SETTING))["pinned"]
    window.sidebar.pin("games", False)
    QApplication.processEvents()
    assert window.sidebar.groups["Lazer"][1].isAncestorOf(window.sidebar.buttons["games"])


def test_the_blocks_follow_the_page(window):
    assert shown(window) == ["focus"]
    window.show_page("notebooks")
    assert shown(window) == ["cards"]
    window.show_page("calendar")
    assert shown(window) == ["tasks"]
    choose(window, follow=False, blocks=["level"])
    assert shown(window) == ["level"]


def test_the_running_focus_follows_to_every_page(window):
    window.show_page("calendar")
    window.services.focus_service.start(None, 25)
    window.sidebar.refresh_profile()
    block = window.sidebar.blocks["focus"]
    assert shown(window) == ["tasks", "focus"] and block.time.text() == "25:00"
    block.pause_button.click()
    assert window.services.focus_service.active_session().state == "paused"
    assert not block._clock.isActive() and not block.resume_button.isHidden()
    block.stop_button.click()
    QApplication.processEvents()
    assert window.services.focus_service.active_session() is None
    assert shown(window) == ["tasks"]


def test_the_next_tasks_are_those_that_end_first(window):
    service = window.services.task_service
    for title, days in (("Depois", 3), ("Antes", 1), ("Sem data", None), ("Longe", 9)):
        due = {"due_type": "datetime", "due_datetime": (utc_now() + timedelta(days=days)).isoformat()} if days else {}
        service.create_task({"title": title, **due})
    window.show_page("calendar")
    window.sidebar.refresh_profile()
    assert [name.split(".")[0] for name in lines(window, "tasks")] == ["Antes", "Depois", "Longe"]


def test_the_dialog_gives_back_what_was_chosen(window):
    dialog = SidebarDialog(NAVIGATION, window.sidebar.choice, STANDARD)
    assert dialog.choice() == window.sidebar.choice
    dialog.pages["anime"].setChecked(True)
    dialog.compact.setChecked(True)
    assert "anime" in dialog.choice()["pinned"] and dialog.choice()["compact"]
    dialog.show_choice(STANDARD)
    assert dialog.choice() == STANDARD


def test_the_narrow_bar_has_only_icons_that_say_their_name(window):
    choose(window, compact=True)
    assert window.sidebar.width() == NARROW and shown(window) == []
    for item in window.sidebar.buttons.values():
        assert not item.text() and item.toolTip() and item.accessibleName()


def test_the_pages_stay_in_sight_with_every_block(window):
    choose(window, blocks=list(BLOCKS), follow=True)
    window.show_page("wallpapers")
    for _turn in range(3):
        QApplication.processEvents()
    item, view = window.sidebar.buttons["wallpapers"], window.sidebar.navigation.viewport()
    top = item.mapTo(view, QPoint(0, 0)).y()
    assert view.height() >= 3 * item.height()
    assert top >= 0 and top + item.height() <= view.height()


def test_the_cards_of_the_first_page_are_not_cut_in_a_low_window(window):
    window.services.flashcard_service.create_card(window.services.flashcard_service.create_deck("Redes").id, "a", "b")
    window.refresh_all()
    for _turn in range(3):
        QApplication.processEvents()
    page = window.pages["dashboard"]
    assert not page.review_button.isHidden()
    for card in page.cards.values():
        assert card.isHidden() or card.value_label.height() >= card.value_label.sizeHint().height()


@pytest.mark.parametrize("saved", [None, "", "{", "[]", '{"pinned": 3}', '{"pinned": ["gone"], "blocks": ["gone"]}'])
def test_a_strange_choice_does_not_break_the_bar(saved):
    choice = read_choice(saved)
    assert set(choice) == set(STANDARD) and "gone" not in choice["pinned"] + choice["blocks"]
