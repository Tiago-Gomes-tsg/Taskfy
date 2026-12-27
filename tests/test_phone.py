from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.private_text import has_code, is_private
from taskfy.link import discovery
from taskfy.link.errors import LinkError
from taskfy.link.http import open_request
from taskfy.link.phones import Phones
from taskfy.link.service import LinkService
from taskfy.ui.phone_door import CLIP, OURS, PhoneDoor, is_secret, pack
from taskfy.ui.windows.main_window import MainWindow

PHONE, TOKEN = "a" * 32, "t" * 43
SAMPLES = json.loads((Path(__file__).parents[1] / "celular/testes/segredos.json").read_text("utf-8"))
ALL = {"clip": True, "ring": True}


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
    made.on, made.told = {"clip": True}, told
    return made


def ask(phones, hold=0.0, **data):
    return phones.answer(PHONE, {"line": phones.id, "wants": dict(phones.on), "allows": ALL} | data, hold)


def test_a_new_phone_learns_the_line_at_once(phones):
    start = time.monotonic()
    answer = phones.answer(PHONE, {"allows": ALL}, 30)
    assert answer == {"line": phones.id, "wants": phones.on, "events": []} and time.monotonic() - start < 1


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
        phones.on["clip"] = False
        phones.review()
        assert waiting.result(3)["wants"] == {"clip": False}


def test_an_old_ring_does_not_sound_later(phones, monkeypatch):
    phones.push(PHONE, "ring")
    phones.push(PHONE, "clip", text="a")
    phones.push(PHONE, "clip", text="b")
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 130)
    assert [event.get("text") for event in ask(phones)["events"]] == ["b"]


def test_strange_data_from_the_phone_breaks_nothing(phones):
    ask(phones, allows="x", results="x", done="x")
    assert not phones.allows(PHONE, "clip")


def test_an_older_phone_app_that_sends_notifications_is_ignored(phones):
    """They stay on the phone by choice, and nothing of them is kept here."""
    answer = ask(phones, allows={"notices": True, "ring": True}, notices={"all": True, "items": [{"key": "1", "text": "segredo"}]})
    assert answer["wants"] == {"clip": True} and phones.allows(PHONE, "ring")
    assert "segredo" not in repr(vars(phones)) and "segredo" not in repr(phones.told)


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
    assert poll(window)["wants"] == {"clip": False}
    settle()
    assert clips(window) == []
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


def test_a_removed_phone_leaves_the_page(window):
    pair(window)
    poll(window)
    window.show_page("phone")
    window.services.link.remove_device(PHONE)
    wait(lambda: window.pages["phone"].none.isVisible())
    assert not window.phone_door.phones.met(PHONE)


def test_the_door_answers_a_phone_even_with_everything_off(window):
    assert isinstance(window.phone_door, PhoneDoor)
    pair(window)
    assert poll(window, line="outra")["line"] == window.phone_door.phones.id


def test_a_phone_speaks_only_of_what_was_asked(phones):
    spoken = [{"ok": True, "text": f"aviso {number}"} for number in range(50)]
    ask(phones, results=spoken)
    assert not [news for news in phones.told if news[0] == "result"]
    phones.push(PHONE, "ring")
    ask(phones, results=spoken)
    assert [value["text"] for subject, value in phones.told if subject == "result"] == ["aviso 0"]


def test_what_waited_does_not_go_after_the_switch_is_off(window):
    pair(window)
    window.phone_door.turn(CLIP, True)
    poll(window)
    copy("mudei de ideia")
    settle()
    window.phone_door.turn(CLIP, False)
    assert clips(window) == []


def test_only_photos_of_the_phone_reach_the_clipboard(window):
    pair(window)
    window.phone_door.turn(CLIP, True)
    request = type("Request", (), {"device_id": PHONE})()
    request.body = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>'
    with pytest.raises(ValidationError, match="não reconheceu"):
        window.phone_door._take_image(request)
    window.services.link.store.save_peer(PHONE, kind="computer")
    with pytest.raises(LinkError, match="celulares"):
        window.phone_door._take_image(request)
