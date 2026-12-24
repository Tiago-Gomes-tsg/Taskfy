from __future__ import annotations

import sys
import time

import pytest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import (
    IntegrationUnavailableError,
    NotFoundError,
    TaskfyError,
    ValidationError,
)
from taskfy.core.services import routine_service
from taskfy.integrations import discord, home_assistant, obs
from taskfy.integrations.system import control
from taskfy.link.errors import LinkError
from taskfy.ui.control_remote import ALLOWED
from taskfy.ui.dialogs.routine_dialog import RoutineDialog
from taskfy.ui.recording_sign import clock
from taskfy.ui.windows.main_window import MainWindow
from tests.fake_programs import CLIENT_ID, PASSWORD, TOKEN, FakeDiscord, FakeHome, FakeObs
from tests.test_control import remote  # noqa: F401
from tests.test_link_ui import pair_of, wait  # noqa: F401

needs_windows = pytest.mark.skipif(sys.platform != "win32", reason="O Discord usa um canal do Windows.")


@pytest.fixture()
def fake_obs():
    fake = FakeObs()
    yield fake
    fake.close()


@pytest.fixture()
def house():
    fake = FakeHome()
    yield fake
    fake.close()


@pytest.fixture()
def fake_discord(far_from_discord, monkeypatch):
    fake = FakeDiscord(far_from_discord)
    tokens = {"access": "acesso-1", "refresh": "renova-1", "expires": time.time() + 1000}
    monkeypatch.setattr(discord, "_ask_token", lambda fields: fields and dict(tokens))
    yield fake
    fake.close()


@pytest.fixture()
def services(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    yield services
    services.obs_service.close()
    services.discord_service.close()


# OBS


def test_the_proof_follows_the_protocol():
    # The example of the documentation of obs-websocket.
    proof = obs.answer_to("supersecretpassword", "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI=", "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY=")
    assert proof == "1Ct943GAT+6YQUUX47Ia/ncufilbe6+oD6lY+5kaCu4="


def test_obs_scenes_mic_and_recording(services, fake_obs):
    service = services.obs_service
    assert not service.state()["configured"]
    with pytest.raises(IntegrationUnavailableError, match="Conecte"):
        service.record(True)
    for port, password, text in ((fake_obs.port, "errada", "senha"), ("abc", "", "porta"), (1, "", "fechado")):
        with pytest.raises(TaskfyError, match=text):
            service.connect(port, password)
    assert not service.configured()
    service.connect(fake_obs.port, PASSWORD)
    state = service.state()
    assert state["open"] and state["scenes"] == ["Jogo", "Conversa", "Volto já"] and state["scene"] == "Jogo"
    assert state["mics"] == [{"name": "Mic/Aux", "muted": False}] and not state["recording"]
    service.use_scene("Conversa")
    service.mute("Mic/Aux", True)
    service.record(True)
    service.record(True)
    assert fake_obs.scene == "Conversa" and fake_obs.mics["Mic/Aux"] and service.state()["recording"]
    assert [kind for kind, _data in fake_obs.asked].count("StartRecord") == 1
    with pytest.raises(ValidationError, match="não existe"):
        service.use_scene("Outra")
    with pytest.raises(ValidationError):
        service.mute("Som", True)
    service.record(False)
    assert not fake_obs.recording and fake_obs.pongs[-1] == b"oi"


def test_obs_that_does_not_start_is_told(services, fake_obs, monkeypatch):
    from taskfy.core.services import obs_service

    monkeypatch.setattr(obs_service, "START_WAIT", 0.2)
    services.obs_service.connect(fake_obs.port, PASSWORD)
    fake_obs.refuses_to_record = True
    with pytest.raises(TaskfyError, match="não começou a gravar"):
        services.obs_service.record(True)


def test_obs_closed_and_opened_again(services, fake_obs):
    service = services.obs_service
    service.connect(fake_obs.port, PASSWORD)
    service.state()
    fake_obs.close()
    state = service.state()
    assert not state["open"] and "fechado" in state["problem"] and service.scenes() == ["Jogo", "Conversa", "Volto já"]
    again = FakeObs(fake_obs.port)
    try:
        service.state()
        again.close()
        again = FakeObs(fake_obs.port)
        service.use_scene("Conversa")  # The old connection died, and the first question opens another.
        assert again.scene == "Conversa"
    finally:
        again.close()
    service.disconnect()
    assert not service.configured() and not services.settings_service.get_secret("obs.password")


# Discord


@needs_windows
def test_discord_mic(services, fake_discord):
    service = services.discord_service
    for wrong, text in (("abc", "Application ID"), ("1" * 18, "não conhece")):
        with pytest.raises(ValidationError, match=text):
            service.connect(wrong)
    service.connect(CLIENT_ID)
    asked = next(args for command, args in fake_discord.asked if command == "AUTHORIZE")
    assert asked["scopes"] == ["rpc", "rpc.voice.read", "rpc.voice.write"] and asked["code_challenge_method"] == "S256"
    assert service.state() == {"configured": True, "open": True, "problem": "", "muted": False, "deaf": False}
    service.mute(True)
    assert fake_discord.muted and service.state()["muted"]
    # The connection stays, because leaving undoes the change.
    assert [command for command, _args in fake_discord.asked].count("AUTHENTICATE") == 1
    service.close()
    wait(lambda: not fake_discord.muted)


@needs_windows
def test_discord_refused_expired_and_closed(services, fake_discord, monkeypatch):
    service = services.discord_service
    fake_discord.accepts = False
    with pytest.raises(TaskfyError, match="recusou"):
        service.connect(CLIENT_ID)
    assert not service.configured()
    fake_discord.accepts = True
    service.connect(CLIENT_ID)
    service.close()
    old = {"access": "velho", "refresh": "renova-1", "expires": 0}
    services.settings_service.set_secret("discord.tokens", __import__("json").dumps(old))
    assert service.state()["open"]  # Renewed by itself.
    service.close()
    fake_discord.token = "outro"
    state = service.state()
    assert not state["configured"] and "Conecte de novo" in state["problem"]
    fake_discord.token = "acesso-1"
    service.connect(CLIENT_ID)
    fake_discord.close()
    state = service.state()
    assert state["configured"] and not state["open"] and "fechado" in state["problem"]


def test_offline_mode_does_not_go_to_discord(services):
    services.settings_service.set_bool("privacy.offline_mode", True)
    with pytest.raises(IntegrationUnavailableError, match="offline"):
        services.discord_service.connect(CLIENT_ID)


# House


@pytest.mark.parametrize(
    ("typed", "address"),
    [
        ("homeassistant.local:8123/", "http://homeassistant.local:8123"),
        (" http://192.168.0.10:8123 ", "http://192.168.0.10:8123"),
        ("https://casa.exemplo.com", "https://casa.exemplo.com"),
        ("http://casa.exemplo.com", ""),
        ("http://8.8.8.8:8123", ""),
        ("ftp://homeassistant", ""),
        ("http://eu:senha@homeassistant", ""),
        ("http://casa:porta", ""),
        ("", ""),
    ],
)
def test_the_token_only_goes_to_a_safe_address(typed, address):
    if address:
        assert home_assistant.clean_address(typed) == address
    else:
        with pytest.raises(ValidationError):
            home_assistant.clean_address(typed)


def test_house(services, house):
    service = services.home_service
    assert service.state()["devices"] == [] and not service.configured()
    with pytest.raises(ValidationError, match="não aceitou o token"):
        service.connect(house.address, "errado")
    service.connect(house.address, TOKEN)
    names = [item["name"] for item in service.devices()]
    # The lock and the sensor stay out.
    assert names == ["Luz da sala", "Luz do quarto", "Cafeteira", "Tomada do quintal", "TV da sala", "Cinema"]
    service.turn_one("light.sala", True)
    service.turn_one("scene.cinema", True)
    assert house.called == [("light.turn_on", ["light.sala"]), ("scene.turn_on", ["scene.cinema"])]
    for wrong in ("lock.porta", "light.nada"):
        with pytest.raises(NotFoundError):
            service.turn_one(wrong, False)
    with pytest.raises(TaskfyError, match="não está respondendo"):
        service.turn_one("switch.quintal", True)
    house.close()
    assert "não respondeu" in service.state()["problem"]


def test_the_token_does_not_follow_a_redirect(services, house):
    services.home_service.connect(house.address, TOKEN)
    other = FakeHome()
    try:
        house.redirects = other.address
        assert "302" in services.home_service.state()["problem"]
    finally:
        other.close()


# Routines


@needs_windows
def test_a_routine_does_everything(services, fake_obs, fake_discord, house, controlled):
    services.obs_service.connect(fake_obs.port, PASSWORD)
    services.discord_service.connect(CLIENT_ID)
    services.home_service.connect(house.address, TOKEN)
    service = services.routine_service
    extras = service.extras()
    assert extras["obs"] and extras["discord"] and extras["scenes"][1] == "Conversa" and len(extras["home"]) == 6
    house_steps = [{"id": "light.sala", "on": True}, {"id": "light.quarto", "on": False}, {"id": "scene.cinema", "on": False}]
    made = service.save(name="Live", volume=30, scene="Conversa", record="start", mic="mute", home=house_steps)
    assert made.summary() == (
        "Volume em 30%, liga Luz da sala, Cinema, desliga Luz do quarto, microfone do Discord desligado, "
        "cena Conversa, começa a gravar no OBS"
    )
    assert service.routines() == [made] and service.run(made.id) == []
    assert fake_obs.scene == "Conversa" and fake_obs.recording and fake_discord.muted
    assert house.states["light.sala"][1] == "on" and house.states["light.quarto"][1] == "off"
    # An older phone does not send the new steps, and they stay.
    assert service.save(name="Live 2", volume=10, routine_id=made.id).home == made.home
    cleared = service.save(name="Live 2", volume=10, scene="", record="", mic="", home=[], routine_id=made.id)
    assert cleared.summary() == "Volume em 10%"


def test_only_steps_that_exist(services, house):
    services.home_service.connect(house.address, TOKEN)
    for values, error in (
        ({"record": "forever"}, ValidationError),
        ({"mic": "x"}, ValidationError),
        ({"scene": "Outra"}, NotFoundError),
        ({"home": [{"id": "lock.porta", "on": False}]}, NotFoundError),
    ):
        with pytest.raises(error):
            services.routine_service.save(name="Rotina", **values)


def test_no_recording_of_the_wrong_scene(services, fake_obs):
    services.obs_service.connect(fake_obs.port, PASSWORD)
    services.obs_service.state()
    made = services.routine_service.save(name="Live", scene="Conversa", record="start")
    fake_obs.scenes.remove("Conversa")
    problems = services.routine_service.run(made.id)
    assert len(problems) == 2 and "não começou" in problems[1] and not fake_obs.recording


def test_waits_for_the_obs_that_it_opened(services, fake_obs, monkeypatch):
    services.obs_service.connect(fake_obs.port, PASSWORD)
    fake_obs.close()
    monkeypatch.setattr(control, "programs", lambda: [{"id": "app!obs", "name": "OBS Studio (64bit)"}])
    monkeypatch.setattr(routine_service, "PROGRAM_PAUSE", 0.05)
    opened: list[FakeObs] = []
    monkeypatch.setattr(control, "open_program", lambda _id: opened.append(FakeObs(fake_obs.port)))
    service = services.routine_service
    made = service.save(name="Gravar", programs=["app!obs"], record="start")
    alone = service.save(name="Só gravar", record="start")
    assert "fechado" in service.run(alone.id)[0]
    assert service.run(made.id) == [] and opened[0].recording
    opened[0].close()


# Window


@pytest.fixture()
def window(services):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.show()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def test_recording_is_always_shown(window, services, fake_obs):
    sign = window.recording_watch.sign
    services.obs_service.connect(fake_obs.port, PASSWORD)
    window.recording_watch.look()
    wait(lambda: not window.recording_watch._asking)
    assert not sign.isVisible()
    fake_obs.recording, fake_obs.started = True, time.monotonic() - 65  # Started in the window of OBS.
    window.hide()
    window.recording_watch.look()
    wait(sign.isVisible)
    assert "gravando" in sign.text.text() and "01:0" in sign.text.text()
    window.recording_watch._answered(None)
    assert sign.isVisible()  # One question without an answer does not mean that it stopped.
    sign.stop.click()
    wait(lambda: not sign.isVisible())
    assert not fake_obs.recording
    assert (clock(5), clock(3725)) == ("00:05", "1:02:05")


def test_live_page(window, services, fake_obs):
    window.show_page("live")
    page = window.pages["live"]
    wait(lambda: "obs_connect" in page.controls and "discord_connect" in page.controls)
    services.obs_service.connect(fake_obs.port, PASSWORD)
    page.read()
    wait(lambda: "record" in page.controls)
    page.controls["scene:Conversa"].click()
    wait(lambda: page.state["obs"]["scene"] == "Conversa")
    page.controls["obs_mic:Mic/Aux"].click()
    wait(lambda: page.state["obs"]["mics"][0]["muted"])
    page.controls["record"].click()
    wait(lambda: page.state["obs"]["recording"] and window.recording_watch.sign.isVisible())
    assert page.controls["record"].text() == "Parar gravação"


def test_home_page(window, services, house):
    window.show_page("home")
    page = window.pages["home"]
    wait(lambda: "connect" in page.controls)
    services.home_service.connect(house.address, TOKEN)
    page.read()
    wait(lambda: "light.sala" in page.controls)
    page.controls["light.sala"].click()
    wait(lambda: page.controls["light.sala"].text() == "Desligar")
    assert not page.controls["switch.quintal"].isEnabled()
    page.search.setText("tv")
    assert list(page.controls) == ["media_player.tv"]


def test_the_editor_has_the_new_steps(window, services, fake_obs, house):
    services.obs_service.connect(fake_obs.port, PASSWORD)
    services.home_service.connect(house.address, TOKEN)
    window.show_page("routines")
    window.pages["routines"].create()
    wait(lambda: window.findChild(RoutineDialog))
    dialog = window.findChild(RoutineDialog)
    assert not dialog.mic.isEnabled() and dialog.scene.isEnabled()
    dialog.name.setText("Cinema")
    dialog.scene.setCurrentIndex(2)
    dialog.home["light.quarto"][2].setCurrentIndex(2)
    dialog.submitted.emit()
    [made] = services.routine_service.routines()
    assert (made.scene, made.record, made.mic) == ("Conversa", "", "")
    assert made.home == ({"id": "light.quarto", "name": "Luz do quarto", "on": False},)


# Other devices


def test_from_another_device(remote, fake_obs, house):  # noqa: F811
    window, pc, _notebook, ask = remote
    pc.settings_service.set_bool(ALLOWED, False)
    for path in ("transmissao", "casa"):
        with pytest.raises(LinkError, match="não está liberado"):
            ask("GET", f"/controle/{path}")
    pc.settings_service.set_bool(ALLOWED, True)
    pc.obs_service.connect(fake_obs.port, PASSWORD)
    pc.home_service.connect(house.address, TOKEN)
    state = ask("GET", "/controle/transmissao")
    assert state["obs"]["open"] and not state["discord"]["configured"]
    assert PASSWORD not in str(state) and TOKEN not in str(ask("GET", "/controle/casa"))
    assert ask("POST", "/controle/transmissao", {"action": "scene", "value": "Conversa"})["obs"]["scene"] == "Conversa"
    assert ask("POST", "/controle/transmissao", {"action": "record", "value": True})["obs"]["recording"]
    wait(window.recording_watch.sign.isVisible)
    assert not ask("POST", "/controle/transmissao", {"action": "record", "value": False})["obs"]["recording"]
    with pytest.raises(LinkError, match="não conhece"):
        ask("POST", "/controle/transmissao", {"action": "stream", "value": True})
    devices = ask("POST", "/controle/casa", {"id": "light.sala", "on": True})["devices"]
    assert devices[0]["on"]
    with pytest.raises(LinkError):
        ask("POST", "/controle/casa", {"id": "lock.porta", "on": False})
    save = {"action": "save", "name": "Sala", "home": [{"id": "light.sala", "on": False}], "mic": "", "record": "stop"}
    [made] = ask("POST", "/controle/rotinas", save)["routines"]
    assert made["summary"] == "Desliga Luz da sala, para a gravação do OBS"
