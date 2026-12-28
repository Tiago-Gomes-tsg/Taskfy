"""Which computer runs the free model. The computers talk through 127.0.0.1, and a small server speaks as llama.cpp does."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace

import pytest

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.services import model_places
from taskfy.core.services.agent_service import LOCAL_FOLDER
from taskfy.core.services.model_places import AUTO, HERE
from taskfy.integrations.agents.chat import ChatAgent, ChatServer
from taskfy.integrations.agents.events import Launch, TextBlock, TextDelta, TextDropped
from taskfy.integrations.agents.local_model import NOTE, PROGRAM, WEIGHTS
from taskfy.integrations.system.graphics import Card
from taskfy.link.errors import LinkError
from tests.test_agent import wait_for
from tests.test_agent_reserve import chat, ended, piece, tool_call  # noqa: F401
from tests.test_link import group, pair  # noqa: F401

CARD = Card("Placa Boa", 8)


def with_model(services, tmp_path, name: str, model: str = "leve", card: Card | None = None):
    folder = tmp_path / f"modelo-{name}"
    folder.mkdir()
    for item in (PROGRAM, WEIGHTS):
        (folder / item).write_text("x", encoding="utf-8")
    (folder / NOTE).write_text(json.dumps({"model": model, "card": bool(card)}), encoding="utf-8")
    services.settings_service.set(LOCAL_FOLDER, str(folder))
    services.agent_service.local._find_card = lambda: card
    services.agent_service.places.busy = lambda: False


@pytest.fixture()
def pcs(group, tmp_path, chat, monkeypatch):  # noqa: F811
    """A notebook, where the person talks, and a stronger computer. Each says who it is in the request to its model."""
    monkeypatch.setattr(model_places, "LOOK_SECONDS", 2)
    notebook, strong = group("Notebook"), group("Torre")
    pair(strong, notebook)
    with_model(notebook, tmp_path, "notebook")
    with_model(strong, tmp_path, "torre", "grande", CARD)
    for services, name in ((notebook, "fraco"), (strong, "forte")):
        server = ChatServer("Modelo do PC", chat.server.address, name, "chave", brief=True, extra={"temperature": 0.2})
        services.agent_service.local.server = lambda _folder, _guide, server=server: server
    notebook.agent_service.places.look(now=True)  # It already looked when they were paired, before the models.
    yield notebook, strong


def talk(services, tools=lambda *_: "Feito."):
    events = []
    agent = ChatAgent(services.agent_service.places.find, Launch(".", instructions="Guia", tools=tools, may=lambda *_: True), events.append, [])
    return agent, events


def said(events) -> list[tuple[str, str]]:
    return [(item.text, item.by) for item in events if isinstance(item, TextBlock)]


def look_again(places) -> None:
    places._looked = 0.0


def test_the_strongest_computer_answers_and_the_tools_stay_here(pcs, chat):  # noqa: F811
    notebook, _strong = pcs
    chat.answers.append([piece(tool_calls=[tool_call("ajustar_som", {"volume": 30})])])
    used = []
    agent, events = talk(notebook, lambda *call: used.append(call) or "Som em 30%.")
    agent.prompt("Abaixe o volume")
    assert not ended(events).error
    assert used == [("ajustar_som", {"volume": 30})]
    assert said(events) == [("Som em 30%.", "Torre · Qwen3.5 9B")]
    body, key = chat.asked[0]
    assert (body["model"], key, body["temperature"]) == ("forte", "Bearer chave", 0.2)


def test_the_person_chooses_a_computer(pcs, chat):  # noqa: F811
    notebook, strong = pcs
    places = notebook.agent_service.places
    places.look()
    assert [place.name for place in places.order()] == ["Torre", "Notebook"]
    places.choose(HERE)
    chat.answers.append([piece(content="Oi")])
    agent, events = talk(notebook)
    agent.prompt("Oi")
    ended(events)
    assert said(events) == [("Oi", "Notebook · Qwen3.5 2B")]
    with pytest.raises(ValidationError):
        places.choose("0" * 32)
    places.choose(strong.link.device_id)
    notebook.link.remove_device(strong.link.device_id)
    assert places.chosen() == AUTO and not places.others()


def test_another_answers_when_the_chosen_one_is_off(pcs, chat):  # noqa: F811
    notebook, strong = pcs
    places = notebook.agent_service.places
    places.look()
    places.choose(strong.link.device_id)
    strong.link.stop()
    look_again(places)
    chat.answers.append([piece(content="Oi")])
    agent, events = talk(notebook)
    began = time.monotonic()
    agent.prompt("Oi")
    assert not ended(events).error and time.monotonic() - began < 5
    assert said(events) == [("Oi", "Notebook · Qwen3.5 2B (Torre: desligado ou fora de alcance)")]


def test_a_computer_with_another_person_is_left_alone(pcs, chat):  # noqa: F811
    notebook, strong = pcs
    strong.agent_service.places.busy = lambda: True
    places = notebook.agent_service.places
    places.look(now=True)
    assert [place.name for place in places.order()] == ["Notebook"]
    assert places.places()[1].note == "em uso por outra pessoa"
    with pytest.raises(LinkError, match="outra pessoa"):
        notebook.link.ask(strong.link.device_id, "POST", "/modelo/conversa", {"messages": [{"role": "user", "content": "Oi"}]})
    strong.agent_service.places.busy = lambda: False
    strong.agent_service.places.set_lends(False)
    look_again(places)
    places.look()
    assert "desligado lá" in places.places()[1].note and not places.others()


def test_another_goes_on_when_the_answer_stops_in_the_middle(pcs, chat):  # noqa: F811
    notebook, strong = pcs
    local = strong.agent_service.local

    def fail(_folder, _guide):
        raise IntegrationUnavailableError("O modelo do PC não abriu.")

    local.server = fail
    chat.answers.append([piece(content="Oi")])
    agent, events = talk(notebook)
    agent.prompt("Oi")
    assert not ended(events).error
    assert any(isinstance(item, TextDropped) for item in events)
    assert said(events) == [("Oi", "Notebook · Qwen3.5 2B")]


def test_a_computer_without_the_model_uses_the_one_of_another(pcs, chat):  # noqa: F811
    notebook, strong = pcs
    service = notebook.agent_service
    service.settings.set(LOCAL_FOLDER, str(notebook.config.data_dir / "nada"))
    assert "local" in service.installed_engines() and service.reserve() == "local"
    state = service.engine_state("local")
    assert state.ready and not state.installed
    strong.link.stop()
    look_again(service.places)
    with pytest.raises(IntegrationUnavailableError, match="Nenhum computador"):
        service.places.find()
    assert service.reserve() == ""


def test_stopping_reaches_the_other_computer(pcs, chat):  # noqa: F811
    notebook, _strong = pcs
    hold = threading.Event()
    chat.answers.append([piece(content="Era uma vez"), hold])
    agent, events = talk(notebook)
    agent.prompt("Conte uma história")
    wait_for(lambda: any(isinstance(item, TextDelta) for item in events))
    began = time.monotonic()
    agent.stop()
    end = ended(events)
    hold.set()
    assert end.stopped and not end.error and time.monotonic() - began < 2
    assert not any(isinstance(item, TextDropped) for item in events)


def test_a_refusal_of_the_model_is_not_asked_again(pcs, chat):  # noqa: F811
    notebook, _strong = pcs
    chat.answers.append(400)
    agent, events = talk(notebook)
    agent.prompt("Oi")
    assert "recusou" in ended(events).error and len(chat.asked) == 1


def test_a_stranger_gets_nothing(pcs, group):  # noqa: F811
    _notebook, strong = pcs
    stranger = group("Outro")
    pair(strong, stranger)
    strong.link.remove_device(stranger.link.device_id)
    with pytest.raises(LinkError):
        stranger.link.ask(strong.link.device_id, "GET", "/modelo")


def test_the_speed_of_real_answers_is_kept(pcs):
    notebook, _strong = pcs
    places = notebook.agent_service.places
    places.heard({"predicted_per_second": 3.0, "predicted_n": 2})  # Too short to say anything.
    places.heard({"predicted_per_second": 44.4, "predicted_n": 60})
    places.heard({"predicted_per_second": 1.5, "predicted_n": 60})  # Busy with something else.
    assert places.places()[0].speed == 44.4
    for _again in range(5):
        places.heard({"predicted_per_second": 9, "predicted_n": 60})
    assert places.places()[0].speed == 9


def test_the_card_decides_which_models_are_offered(pcs):
    local = pcs[0].agent_service.local
    for memory, expected in ((0, ["leve"]), (2, ["leve"]), (4, ["leve"]), (5.99, ["leve", "medio"]), (7.99, ["leve", "medio", "grande"])):
        local._find_card = lambda memory=memory: Card("Placa", memory)
        assert [item.key for item in local.models()] == expected
        assert bool(local.card()) == (memory >= 4)
    local._find_card = lambda: None
    with pytest.raises(ValidationError, match="não cabe"):
        local.install(pcs[0].config.data_dir / "x", "grande")


def test_the_processor_takes_over_when_the_card_fails(pcs, monkeypatch, tmp_path):
    local = type(pcs[1].agent_service.local)(lambda: CARD)
    folder = tmp_path / "modelo-torre"
    tried = []
    done = ChatServer("Modelo do PC", "http://127.0.0.1:1", "x")
    monkeypatch.setattr(local, "_try", lambda _folder, _guide, more: tried.append(more) or (done if "none" in more else None))
    assert local.uses_card(folder) == "Placa Boa"
    assert replace(local._open(folder, "Guia")) == done
    assert local.uses_card(folder) == "" and len(tried) == 2
    local._open(folder, "Guia")
    assert len(tried) == 3


def test_a_backup_does_not_change_who_may_use_the_model(pcs):
    _notebook, strong = pcs
    places = strong.agent_service.places
    made = strong.backup_service.create_local_backup()
    places.set_lends(False)
    places.choose(HERE)
    strong.backup_service.restore_backup(made)
    assert not places.lends()
    assert places.chosen() == HERE
