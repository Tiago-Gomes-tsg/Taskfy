from __future__ import annotations

import hashlib
import io
import json
import os
import re
import time
import zipfile
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from taskfy.core.errors import ValidationError
from taskfy.core.one_thread import NAME, one_thread
from taskfy.integrations.agents.events import TextBlock, TurnFinished
from taskfy.integrations.speech import ear, whisper
from taskfy.integrations.speech.pause import Pause, without_call
from tests.test_agent import page, tell, until, window  # noqa: F401
from tests.test_voice import VOICE, services  # noqa: F401


def level_of(parts):
    """Levels every 50 ms: (seconds, level) one after the other."""
    now = 0.0
    for seconds, level in parts:
        for _ in range(int(seconds * 20)):
            yield level, now
            now += 0.05


def ended(*parts) -> tuple[str, float]:
    pause = Pause()
    for level, now in level_of(parts):
        if answer := pause.feed(level, now):
            return answer, round(now, 1)
    return "", now


def test_the_question_ends_with_a_pause():
    assert ended((0.5, 1), (2, 40), (3, 1))[0] == "end"
    assert ended((0.5, 1), (2, 40), (0.8, 1), (2, 30), (3, 1))[1] > 6  # A short pause is not the end.
    assert ended((20, 1)) == ("nothing", 7.0)
    assert ended((2, 1), (0.1, 90), (20, 1))[0] == "nothing"  # A click.
    assert ended((1, 8), (2, 60), (3, 8))[0] == "end"  # A fan.
    assert ended((2, 40), (3, 1))[0] == "end"  # Already talking when it began.


@pytest.mark.parametrize(
    ("said", "asked"),
    [
        ("Irmã Olho, que horas são?", "que horas são?"),
        ("Hey, irmã olho! Abra a Estante.", "Abra a Estante."),
        ("Ei irmão olho cria uma tarefa", "cria uma tarefa"),
        ("Irmã Olho.", ""),
        ("Que horas são?", "Que horas são?"),
        ("Minha irmã olhou a prova", "Minha irmã olhou a prova"),
        ("irmã olhou para mim", "irmã olhou para mim"),
    ],
)
def test_the_call_is_not_part_of_the_question(said, asked):
    assert without_call(said) == asked


@pytest.fixture()
def call(window, page, monkeypatch):  # noqa: F811
    """A microphone without sound, and a detector that hears the word `irma`."""
    wake, voice = window.wake_call, page.voice
    seen = SimpleNamespace(wake=wake, voice=voice, said=[], open=False, before=b"", text="Irmã Olho, que tarefas eu tenho?")

    class Ear:
        def feed(self, data: bytes) -> bool:
            return data == b"irma"

        def close(self) -> None:
            pass

    def start(before: bytes = b"") -> str:
        assert not wake.listening()  # One microphone at a time.
        seen.before = before
        return ""

    monkeypatch.setattr(wake.microphone, "start", lambda: setattr(seen, "open", True) or "")
    monkeypatch.setattr(wake.microphone, "stop", lambda: setattr(seen, "open", False))
    monkeypatch.setattr(voice.microphone, "start", start)
    monkeypatch.setattr(voice.microphone, "stop", lambda: VOICE)
    monkeypatch.setattr(voice.speaker, "say", seen.said.append)
    monkeypatch.setattr(voice.service, "ready", lambda: True)
    monkeypatch.setattr(voice.service, "ear", Ear)
    monkeypatch.setattr(voice.service, "understand", lambda sound: seen.text)
    return seen


def talk(call) -> None:
    call.wake.microphone.sound.emit(b"antes")
    call.wake.microphone.sound.emit(b"irma")
    until(lambda: call.voice.state == "listening")


def finish(call) -> None:
    for level, now in level_of([(0.3, 1), (1, 50), (2, 1)]):
        if call.wake._pause and (answer := call.wake._pause.feed(level, now)):
            assert answer == "end"
            break
    call.wake._pause = None
    call.voice.finish()


def test_nothing_listens_before_it_is_turned_on(call):
    assert not call.wake.on() and not call.wake.listening() and not call.open
    call.wake.choose(True)
    assert call.open and call.wake.listening()
    call.wake.choose(False)
    assert not call.open and not call.wake.listening()


def test_she_answers_with_the_window_closed(window, page, call):  # noqa: F811
    call.wake.choose(True)
    window.show_page("tasks")
    window.hide()
    page.composer.setPlainText("rascunho")
    talk(call)
    assert call.before == b"antesirma" and call.wake.sign.isVisible() and call.wake.sign.text.text() == "Pode falar."
    finish(call)
    until(lambda: page.service.agents_opened)
    agent = page.service.agents_opened[-1]
    assert ("prompt", "que tarefas eu tenho?") in agent.calls
    assert page.composer.toPlainText() == "rascunho"
    assert not window.isVisible() and window.stack.currentWidget() is window.pages["tasks"]
    tell(agent, TextBlock("Você tem **duas**."), TurnFinished())
    assert call.said == ["Você tem **duas**."]
    QApplication.processEvents()
    assert call.wake.sign.text.text() == "Você tem duas."
    until(call.wake.listening)  # And she waits for the next call.


def test_only_the_name_or_silence_sends_nothing(window, page, call):  # noqa: F811
    call.text = "Irmã Olho."
    call.wake.choose(True)
    talk(call)
    finish(call)
    until(lambda: call.voice.state == "" and not call.wake.sign.isVisible())
    assert not page.service.agents_opened
    until(call.wake.listening)


def test_her_own_voice_does_not_call_her(window, call):  # noqa: F811
    call.wake.choose(True)
    window.agent_state.show("speaking", source="briefing")
    until(lambda: not call.wake.listening())
    window.agent_state.show("idle", source="briefing")
    until(call.wake.listening)


def test_a_detector_that_fails_turns_the_microphone_off(call, monkeypatch):
    def broken():
        raise RuntimeError("Faltou uma parte.")

    monkeypatch.setattr(call.voice.service, "ear", broken)
    call.wake.choose(True)
    until(lambda: call.wake.problem)
    assert call.wake.problem == "Faltou uma parte." and not call.open
    time.sleep(0.05)
    QApplication.processEvents()
    assert not call.wake.listening()


def heard(*words) -> list[dict]:
    return [{"word": word, "start": start, "end": end, "conf": conf} for word, start, end, conf in words]


# The phone has the same rules, and `celular/testes/nativo.test.js` runs these same cases against them.
CASES = json.loads((Path(__file__).parent / "chamada.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["calls"], ids=lambda case: case["name"])
def test_what_is_a_call(case):
    assert ear.is_call(heard(*case["words"])) is case["call"]


@pytest.mark.parametrize("case", CASES["gates"], ids=lambda case: case["name"])
def test_only_the_beginning_of_a_sound_reaches_the_detector(case):
    gate = ear.Gate()
    answers = []
    for level, times in case["steps"]:
        for _ in range(times):
            given = gate.feed(array("h", [level, -level] * (ear.STEP // 2)).tobytes(), case["near"])
            answers.append(-1 if given is None else len(given))
    assert answers == case["heard"]


def test_the_detector_only_stays_in_memory_while_there_is_sound(tmp_path, monkeypatch):
    (tmp_path / ear.MODEL).mkdir()
    for name in (ear.LIBRARY, f"{ear.MODEL}/final.mdl"):
        (tmp_path / name).write_bytes(b"x")
    calls = []

    class Library:
        def __getattr__(self, name):
            def answer(*_given):
                calls.append(name)
                return b'{"partial": ""}' if "result" in name else 0 if "accept" in name else 1

            return answer

    monkeypatch.setattr(ear, "_library", lambda folder: Library())
    monkeypatch.setattr(ear, "QUIET", 30)
    quiet, loud = (array("h", [level, -level] * (ear.STEP // 2)).tobytes() for level in (10, 2000))
    listener = ear.Ear(tmp_path)
    listener.feed(quiet * 5)
    assert not calls
    listener.feed(loud * 2)
    assert calls.count("vosk_model_new") == 1
    listener.feed(quiet * 60)
    assert calls.count("vosk_model_free") == 1
    listener.feed(loud)
    assert calls.count("vosk_model_new") == 2


def test_the_math_library_opens_with_one_thread_and_leaves_nothing_behind(monkeypatch):
    monkeypatch.delenv(NAME, raising=False)
    with one_thread():
        assert os.environ[NAME] == "1"
    assert NAME not in os.environ
    monkeypatch.setenv(NAME, "3")
    with one_thread():
        assert os.environ[NAME] == "3"
    assert os.environ[NAME] == "3"


def test_the_words_are_the_same_on_the_phone():
    source = Path("celular/android/app/src/main/java/app/taskfy/celular/Chamado.java").read_text(encoding="utf-8")
    assert re.findall(r'"([^"]+)"', source.split("PALAVRAS = {")[1].split("};")[0]) == list(ear.WORDS)


def test_the_detector_is_checked_before_it_is_used(services, monkeypatch):  # noqa: F811
    voice, files = services.voice_service, {}

    def pack(name: str, *names: str) -> whisper.Package:
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            for item in names:
                archive.writestr(item, item)
        files[name] = packed.getvalue()
        return whisper.Package(name, len(files[name]), hashlib.sha256(files[name]).hexdigest())

    monkeypatch.setattr(ear, "RUNNER", pack("https://a/programa", "vosk/libvosk.dll", "vosk/outra.dll", "vosk/x.py"))
    monkeypatch.setattr(ear, "WEIGHTS", pack("https://a/modelo", "m/final.mdl", "m/ivector/final.ie"))
    monkeypatch.setattr(whisper.client, "download", lambda url, target, progress: target.write_bytes(files[url]))
    monkeypatch.setattr(whisper, "ready", lambda folder: True)
    assert voice.missing() and voice.install_call() and not voice.missing()
    folder = voice.ear_folder
    found = sorted(item.relative_to(folder).as_posix() for item in folder.rglob("*") if item.is_file())
    assert found == ["libvosk.dll", "modelo/final.mdl", "modelo/ivector/final.ie", "outra.dll"]
    monkeypatch.setattr(ear, "WEIGHTS", pack("https://a/modelo", "m/../../../fora.txt", "m/final.mdl"))
    with pytest.raises(ValidationError):
        voice._install([(ear, folder)])
    assert ear.ready(folder) and not list(folder.parent.rglob("fora.txt"))
    files["https://a/modelo"] = b"outro"
    with pytest.raises(ValidationError, match="não confere"):
        voice._install([(ear, folder)])
    voice.remove()
    assert not folder.exists()
