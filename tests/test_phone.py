from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QLineEdit

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.private_text import has_code, is_private
from taskfy.link import discovery
from taskfy.link.errors import LinkError
from taskfy.link.http import open_request
from taskfy.link.phones import Phones
from taskfy.link.service import LinkService
from taskfy.ui import phone_door
from taskfy.ui.phone_door import CLIP, NOTICES, OURS, POPUP, PhoneDoor, is_secret, pack
from taskfy.ui.windows.main_window import MainWindow

PHONE, TOKEN = "a" * 32, "t" * 43
SAMPLES = json.loads((Path(__file__).parents[1] / "celular/testes/segredos.json").read_text("utf-8"))
ALL = {"notices": True, "clip": True, "ring": True}


def notice(key="1", **values) -> dict:
    return {"key": key, "app": "com.zap", "name": "Zap", "title": "Ana", "text": "Oi!", "when": 1766000000000, "reply": True} | values


# What must not travel


def test_codes_and_passwords_are_noticed():
    for name, find, expected in (
        ("codigo", has_code, True), ("conversa", has_code, False), ("reservado", is_private, True), ("comum", is_private, False),
    ):  # fmt: skip
        assert [text for text in SAMPLES[name] if find(text) is not expected] == []


# The waiting question


@pytest.fixture()
def phones():
    told = []
    made = Phones(lambda: dict(made.on), lambda *news: told.append(news))
    made.on, made.told = {"notices": True, "clip": True}, told
    return made


def ask(phones, hold=0.0, **data):
    return phones.answer(PHONE, {"line": phones.id, "wants": dict(phones.on), "allows": ALL} | data, hold)


def test_a_new_phone_learns_the_line_at_once(phones):
    start = time.monotonic()
    answer = phones.answer(PHONE, {"allows": ALL, "notices": {"items": [notice()]}}, 30)
    assert answer == {"line": phones.id, "wants": phones.on, "events": []} and time.monotonic() - start < 1
    assert phones.notices() == []  # It sends everything again, now that it knows the line.


def test_the_question_waits_until_there_is_something(phones):
    with ThreadPoolExecutor() as pool:
        waiting = pool.submit(ask, phones, 10)
        time.sleep(0.1)
        phones.push(PHONE, "ring")
        assert [event["kind"] for event in waiting.result(3)["events"]] == ["ring"]
        # A lost answer comes again, until the phone says it was done.
        assert len(ask(phones)["events"]) == 1
        assert ask(phones, done=1)["events"] == []
        waiting = pool.submit(ask, phones, 10)
        time.sleep(0.1)
        assert ask(phones)["events"] == []
        assert waiting.result(3)["events"] == []  # The newer question let the older one go.
        waiting = pool.submit(ask, phones, 10)
        time.sleep(0.1)
        phones.on["notices"] = False
        phones.review()
        assert waiting.result(3)["wants"] == {"notices": False, "clip": True}


def test_an_old_ring_does_not_sound_later(phones, monkeypatch):
    phones.push(PHONE, "ring")
    phones.push(PHONE, "clip", text="a")
    phones.push(PHONE, "clip", text="b")
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 130)
    assert [event.get("text") for event in ask(phones)["events"]] == ["b"]


def test_notices_come_go_and_only_the_new_ones_are_told(phones):
    ask(phones, notices={"all": True, "items": [notice(), notice("2", title="Beto")]})
    assert not [value for subject, value in phones.told if subject == "new"]
    assert {item.title for item in phones.notices()} == {"Ana", "Beto"}
    ask(phones, notices={"items": [notice(text="Oi! Tudo bem?"), notice("2", title="Beto")], "gone": []})
    [new] = [value for subject, value in phones.told if subject == "new"]
    assert [item.text for item in new] == ["Oi! Tudo bem?"]
    ask(phones, notices={"gone": ["1"], "items": [notice("3", hidden=True, text="123456")]})
    assert {item.key: item.text for item in phones.notices()} == {"2": "Oi!", "3": ""}
    phones.on["notices"] = False
    phones.review()
    ask(phones, notices={"all": True, "items": [notice()]})
    assert phones.notices() == []


def test_strange_data_from_the_phone_breaks_nothing(phones):
    for bad in ("x", {"items": "x", "gone": 3}, {"items": [1, {}, {"key": ""}, {"key": "k", "when": "x"}]}):
        ask(phones, notices=bad, allows="x", results="x", done="x")
    assert [item.key for item in phones.notices()] == ["k"]
    ask(phones, notices={"items": [notice(str(n), text="x" * 9000) for n in range(300)]})
    assert len(phones.notices()) == 200 and len(phones.notices()[0].text) == 4000


# In the window


def wait(done, seconds=5):
    until = time.monotonic() + seconds
    while not (found := done()) and time.monotonic() < until:
        QApplication.processEvents()
        time.sleep(0.005)
    assert found
    return found


@pytest.fixture()
def window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    assert app.platformName() != "windows"  # Otherwise this would use the real clipboard.
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    monkeypatch.setattr(LinkService, "_work", lambda self: None)
    monkeypatch.setattr(phone_door.session, "is_locked", lambda: False)
    services = build_services(AppConfig.for_testing(tmp_path))
    link = services.link
    link._preferred_port, link._host, link._discovery_port = 0, "127.0.0.1", 0
    link.start()
    window = MainWindow(services)
    window.said = []
    monkeypatch.setattr(window, "notify", lambda *values: window.said.append(values))
    monkeypatch.setattr(window, "toast", lambda *values: window.said.append(values))
    window.show()
    yield window
    QGuiApplication.clipboard().clear()
    window.force_quit = True
    window.close()
    window.deleteLater()


def pair(window) -> None:
    window.services.link._admit(PHONE, "b" * 64, {"name": "Moto", "kind": "phone"}, TOKEN, "127.0.0.1")
    QApplication.processEvents()


def call(window, method, path, data=None, *, raw=None) -> bytes:
    """What the phone does, while the window keeps working."""
    link = window.services.link
    body = raw if raw is not None else json.dumps(data).encode() if data is not None else None
    headers = {"X-Taskfy-Device": PHONE, "Authorization": f"Bearer {TOKEN}"}
    done = []

    def run():
        try:
            with open_request("127.0.0.1", link.port, link.identity.fingerprint, method, path, body=body, headers=headers) as reply:
                done.append(reply.read())
        except LinkError as error:
            done.append(error)

    threading.Thread(target=run, daemon=True).start()
    [answer] = wait(lambda: done)
    if isinstance(answer, Exception):
        raise answer
    return answer


def poll(window, **data) -> dict:
    phones = window.phone_door.phones
    known = {"line": phones.id, "wants": {}, "allows": ALL}  # Other switches than the real ones: it answers at once.
    answer = json.loads(call(window, "POST", "/celular/ligacao", known | data))
    QApplication.processEvents()
    return answer


def copy(text=None, *, image=None, **formats) -> None:
    mime = QMimeData()
    if text is not None:
        mime.setText(text)
    if image is not None:
        mime.setImageData(image)
    for name, value in formats.items():
        mime.setData(f'application/x-qt-windows-mime;value="{name}"', value)
    QGuiApplication.clipboard().setMimeData(mime)


def clips(window) -> list:
    return [event.get("text") or event.get("type") for event in poll(window)["events"] if event["kind"] == "clip"]


def settle(seconds=0.4):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        QApplication.processEvents()
        time.sleep(0.01)


def test_nothing_is_on_before_the_person_allows(window):
    pair(window)
    copy("segredo do trabalho")
    assert poll(window, notices={"all": True, "items": [notice()]})["wants"] == {"notices": False, "clip": False}
    settle()
    assert window.phone_door.phones.notices() == [] and clips(window) == []
    with pytest.raises(LinkError, match="Ligue Copiar e colar"):
        call(window, "POST", "/celular/copiar", {"text": "oi"})
    assert QGuiApplication.clipboard().text() == "segredo do trabalho"


def test_only_phones_of_the_group_get_in(window):
    with pytest.raises(LinkError) as error:
        call(window, "POST", "/celular/ligacao", {})
    assert error.value.status == 401


def test_what_is_copied_here_goes_to_the_phone(window):
    pair(window)
    window.phone_door.turn(CLIP, True)
    poll(window)
    copy("https://exemplo.com")
    settle()
    assert clips(window) == ["https://exemplo.com"]
    for value in ("Tr0ub4dor&3", "482913"):
        copy(value)
        settle()
    copy("nota comum", ExcludeClipboardContentFromMonitorProcessing=b"\1")
    settle()
    copy("outra nota", CanIncludeInClipboardHistory=b"\0\0\0\0")
    settle()
    assert clips(window) == ["https://exemplo.com"]
    assert window.phone_door.copied_is_private()
    window.phone_door.send_copied()  # Asked in so many words.
    assert clips(window) == ["outra nota"]
    copy("permitido", CanIncludeInClipboardHistory=b"\1\0\0\0")
    settle()
    assert clips(window) == ["permitido"]


def test_a_picture_goes_and_comes(window):
    pair(window)
    window.phone_door.turn(CLIP, True)
    poll(window)
    image = QImage(30, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    copy(image=image)
    event = wait(lambda: [item for item in poll(window)["events"] if item["kind"] == "clip"])[0]
    data = call(window, "GET", f"/celular/imagem/{event['image']}")
    assert QImage.fromData(data).size() == image.size() and event["type"] == "image/png"
    with pytest.raises(LinkError, match="não está mais"):
        call(window, "GET", "/celular/imagem/" + "0" * 32)
    call(window, "POST", "/celular/copiar/imagem", raw=data)
    assert QGuiApplication.clipboard().image().size() == image.size()
    settle()
    assert [item["n"] for item in poll(window)["events"]] == [event["n"]]  # It did not come back.
    with pytest.raises(LinkError, match="não reconheceu"):
        call(window, "POST", "/celular/copiar/imagem", raw=b"x")


def test_text_from_the_phone_is_ready_to_paste(window):
    pair(window)
    window.phone_door.turn(CLIP, True)
    poll(window)
    call(window, "POST", "/celular/copiar", {"text": "https://exemplo.com/a"})
    assert QGuiApplication.clipboard().text() == "https://exemplo.com/a"
    assert any("Link de Moto" in str(item) for item in window.said)
    settle()
    assert clips(window) == []
    with pytest.raises(LinkError):
        call(window, "POST", "/celular/copiar", {"text": " "})


def test_secret_marks_and_heavy_pictures():
    mime = QMimeData()
    mime.setText("a")
    assert not is_secret(mime)
    assert OURS not in mime.formats()
    image = QImage(4, 4, QImage.Format.Format_ARGB32)
    image.fill(QColor(1, 2, 3, 40))
    assert pack(image)[1] == "image/png"


def test_notices_appear_are_answered_and_dismissed(window):
    pair(window)
    window.show_page("phone")
    page, door = window.pages["phone"], window.phone_door
    page.show_notices.click()
    poll(window, notices={"all": True, "items": []})
    poll(window, notices={"items": [notice()]})
    wait(lambda: ("Zap: Ana", "Oi!", "phone") in window.said, 3)
    [field] = page.list.parentWidget().findChildren(QLineEdit)
    field.setText("Já vou")
    field.setFocus()
    [shown] = door.phones.notices()
    page.reply(shown, field)
    events = poll(window)["events"]
    assert [(item["kind"], item["key"], item["text"]) for item in events] == [("reply", "1", "Já vou")]
    assert not page._drafts  # The field itself may be gone: the list is drawn again.
    poll(window, done=events[0]["n"], results=[{"ok": False, "text": "O Zap não aceitou a resposta."}])
    assert any("não aceitou" in str(item) for item in window.said)
    door.dismiss(shown)
    assert [item["kind"] for item in poll(window, done=events[0]["n"])["events"]] == ["dismiss"]
    assert door.phones.notices() == []


def test_a_locked_screen_and_the_switch_keep_popups_away(window, monkeypatch):
    pair(window)
    door = window.phone_door
    door.turn(NOTICES, True)
    poll(window)
    monkeypatch.setattr(phone_door.session, "is_locked", lambda: True)
    poll(window, notices={"items": [notice()]})
    settle(1.4)
    monkeypatch.setattr(phone_door.session, "is_locked", lambda: False)
    door.turn(POPUP, False)
    poll(window, notices={"items": [notice("2")]})
    settle(1.4)
    assert window.said == [] and len(door.phones.notices()) == 2
    door.turn(POPUP, True)
    poll(window, notices={"items": [notice("3"), notice("4", hidden=True)]})
    wait(lambda: window.said, 3)
    assert window.said == [("2 avisos do celular", "Zap", "phone")]


def test_ringing_needs_the_phone_near_and_allowing(window):
    pair(window)
    door = window.phone_door
    with pytest.raises(ValidationError, match="não está ligado"):
        door.ring(PHONE)
    poll(window, allows={"ring": False})
    with pytest.raises(ValidationError, match="Ligue Achar"):
        door.ring(PHONE)
    poll(window)
    assert window.agent_hands.tocar_celular() == "O celular vai tocar por até 1 minuto."
    assert [item["kind"] for item in poll(window)["events"]] == ["ring"]
    door.ring(PHONE, False)
    assert [item["kind"] for item in poll(window)["events"]] == ["quiet"]


def test_the_agent_copies_to_the_phone_only_when_allowed(window):
    pair(window)
    poll(window)
    with pytest.raises(TaskfyError):
        window.agent_hands.copiar_para_o_celular("oi")
    window.phone_door.turn(CLIP, True)
    window.agent_hands.copiar_para_o_celular("lista de compras")
    assert clips(window) == ["lista de compras"]


def test_a_removed_phone_takes_its_notices_away(window):
    pair(window)
    window.phone_door.turn(NOTICES, True)
    poll(window, notices={"all": True, "items": [notice()]})
    assert window.phone_door.phones.notices()
    window.show_page("phone")
    window.services.link.remove_device(PHONE)
    wait(lambda: not window.phone_door.phones.notices())
    assert window.pages["phone"].none.isVisible()


def test_the_door_answers_a_phone_even_with_everything_off(window):
    assert isinstance(window.phone_door, PhoneDoor)
    pair(window)
    assert poll(window, line="outra")["line"] == window.phone_door.phones.id
