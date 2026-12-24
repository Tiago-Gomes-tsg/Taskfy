"""The voice made in Taskfy: how Portuguese is read, the sound of it, the controls, and the same thing on the phone."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.integrations.speech import robot
from taskfy.integrations.speech.letters import DATA, in_words, sounds
from taskfy.integrations.speech.tone import Tone
from taskfy.ui.voice import Speaker
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, services):
    window = MainWindow(services)
    window.resize(1280, 760)
    window.show()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def until(check, seconds: float = 15) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        QApplication.processEvents()
        time.sleep(0.005)


ROOT = Path(__file__).parents[1]
PHONE = ROOT / "celular" / "src" / "voz"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Bom dia", "b 'o~ | dZ 'i A"),
        ("coração", "k o r a s 'a~ w~"),
        ("trabalho amanhã", "t r a b 'a L u | a m a J 'a~"),
        ("você, avó", "v o s 'e , a v 'O"),
        ("quente água guerra", "k 'e~ n tS i | 'a g w A | g 'E R A"),
        ("exemplo táxi lixo", "e z 'e~ m p l u | t 'a k I s i | l 'i S u"),
        ("rainha saiu ruim", "R a 'i J A | s a 'i w | R u 'i~"),
        ("opção ritmo", "o p I s 'a~ w~ | R 'i tS I m u"),
        ("homem falam", "'o m e~ j~ | f 'a l a~ w~"),
        ("escola mesmo", "i s k 'O l A | m 'e z m u"),
        ("Taskfy", "t 'E s k i f a j"),
    ],
)
def test_portuguese(text, expected):
    assert " ".join(sounds(text)).replace("   ", " | ") == f"{expected} ."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2 tarefas e 2 dias", "duas tarefas e dois dias"),
        ("às 23:00 ou 18h30", "às vinte e três horas ou dezoito horas e trinta"),
        ("R$ 1.250,50", "mil duzentos e cinquenta reais e cinquenta centavos"),
        ("24/12/2026", "vinte e quatro de dezembro de dois mil e vinte e seis"),
        ("3,5 km e 60%", "três vírgula cinco quilômetros e sessenta por cento"),
        ("1 hora, 1 min, 1º e 2ª", "uma hora, um minuto , primeiro e segunda"),
        ("-4°C no PC", "menos quatro graus no pê cê"),
        ("100 e 101 e 2000 e 1100", "cem e cento e um e dois mil e mil e cem"),
        ("007", "zero zero sete"),
    ],
)
def test_numbers(text, expected):
    assert " ".join(in_words(text).split()).replace(" ,", ",") == expected.replace(" ,", ",")


def test_every_sound_can_be_made():
    known = {*DATA["vowels"], *DATA["consonants"], *DATA["pauses"], " "}
    texts = [*DATA["said_as"], "abcdefghijklmnopqrstuvwxyz", "ß 漢字 ☃ €", "", "...", "psst hmm brr", *"áéíóúâêôãõàç"]
    for text in [*texts, (ROOT / "README.md").read_text(encoding="utf-8")]:
        assert {mark.lstrip("'") for mark in sounds(text)} <= known


def pitch_of(tone: Tone) -> float:
    """The lowest line in the spectrum of a long `a`."""
    sound = robot.speak(["'a"] * 5, tone)[3000:11192]
    lines = np.abs(np.fft.rfft(sound * np.hanning(len(sound))))
    peaks = [at for at in range(20, 400) if lines[at] == lines[at - 5 : at + 6].max() and lines[at] > lines.max() * 0.03]
    return peaks[0] * robot.RATE / len(sound)


def test_the_controls_change_the_sound():
    marks = robot.pieces("a a a a a a")[0]
    usual = robot.speak(marks, Tone())
    assert 0.8 < np.abs(usual).max() < 0.9 and np.isfinite(usual).all()
    for pitch in (0, 50, 100):
        # The sentence starts up to three notes above its tone.
        assert 1 < pitch_of(Tone(pitch=pitch, robot=0)) / Tone(pitch=pitch).hertz < 1.25
    assert Tone(pitch=0).hertz < 145 and Tone(pitch=100).hertz > 290 and Tone(threat=True).hertz < 110
    assert len(robot.speak(marks, Tone(speed=200))) < len(usual) * 0.62 < len(robot.speak(marks, Tone(speed=50))) * 0.35
    assert len(robot.speak(marks, Tone(threat=True))) > len(usual) * 1.2
    # He chose how the threat sounds, and the level of robot does not change it.
    assert (robot.speak(marks, Tone(threat=True)) == robot.speak(marks, Tone(robot=0, threat=True))).all()


def test_a_long_answer_comes_in_pieces_and_quickly():
    text = "Você tem duas tarefas para hoje. " * 6
    started = time.perf_counter()
    made = robot.say(text)
    first = next(made)
    assert time.perf_counter() - started < 1.5
    assert len(first) > robot.RATE and len(list(made)) == 5
    assert list(robot.say("")) == [] == list(robot.say("☃"))


def test_the_phone_has_the_same_voice(tmp_path):
    assert json.loads((PHONE / "robo.json").read_text(encoding="utf-8")) == DATA
    if not (node := shutil.which("node")):
        pytest.skip("Sem o Node.js.")
    texts = [line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if line.strip()]
    texts += ["R$ 1.250,50 em 24/12/2026, 1º lugar, -4°C, o PC e a IA, 18h30, 1h, 21 vezes", *DATA["said_as"], *DATA["quality"]]
    said = "Bom dia, Ana. Você não vai escapar?"
    tones = [{}, {"threat": True}, {"speed": 170, "pitch": 90, "robot": 100}, {"speed": 60, "pitch": 0, "robot": 0}]
    asked = tmp_path / "pedido.json"
    asked.write_text(json.dumps({"texts": texts, "said": said, "tones": tones}), encoding="utf-8")
    script = tmp_path / "voz.mjs"
    script.write_text(
        f"""import fs from 'node:fs'
import {{ sounds }} from {json.dumps((PHONE / "letras.js").as_uri())}
import * as robo from {json.dumps((PHONE / "robo.js").as_uri())}
const {{ texts, said, tones }} = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
const waves = tones.map((tone) => robo.pieces(said).map((piece) => [...robo.speak(piece, robo.tone(tone))]))
console.log(JSON.stringify({{ sounds: texts.map((text) => sounds(text)), waves }}))
""",
        encoding="utf-8",
    )
    done = subprocess.run([node, str(script), str(asked)], capture_output=True, check=True, env=os.environ, timeout=60)
    phone = json.loads(done.stdout)
    assert phone["sounds"] == [sounds(text) for text in texts]
    for tone, waves in zip(tones, phone["waves"], strict=True):
        for piece, wave in zip(robot.pieces(said), waves, strict=True):
            np.testing.assert_allclose(robot.speak(piece, Tone(**tone)), wave, atol=1e-4)


# In the app


def test_the_tone_is_kept_and_stays_within_what_the_voice_can_do(services):
    voice = services.voice_service
    assert voice.tone() == Tone()
    voice.set_tone(Tone(900, -5, 70))
    assert voice.tone() == Tone(200, 0, 70)
    box = ToolBox(services)
    assert box.call("mudar_voz", {}) == "Velocidade 200%, tom 0, robô 70."
    assert box.call("mudar_voz", {"tom": 55, "velocidade": 90}) == "Velocidade 90%, tom 55, robô 70."


def test_the_first_usual_level_becomes_the_one_of_today(services):
    voice = services.voice_service
    voice.voices.save(120, 50, 60)  # As 2.26.0 saved it when only the speed was changed.
    assert voice.tone() == Tone(120, 50, 100)
    voice.set_tone(Tone(robot=60))
    assert voice.tone().robot == 61
    voice.set_tone(Tone(robot=30))
    assert voice.tone().robot == 30


class Sink:
    """A sound output that plays at once."""

    def __init__(self):
        self.heard, self.stopped = bytearray(), False

    def bytesFree(self):  # noqa: N802
        return 13_230

    bufferSize = bytesFree  # noqa: N815

    def write(self, data):
        self.heard += data
        return len(data)

    def stop(self):
        self.stopped = True

    deleteLater = stop  # noqa: N815


@pytest.fixture
def sink(monkeypatch):
    found = []

    def open_(self, volume):
        found.append(Sink())
        found[-1].volume = volume
        self._sink = self._stream = found[-1]
        self._rate, self._channels = robot.RATE, 1
        return True

    monkeypatch.setattr(Speaker, "_open", open_)
    return found


def test_the_speaker(app, services, sink):
    speaker, states, levels = Speaker(services.voice_service), [], []
    speaker.changed.connect(states.append)
    speaker.level.connect(levels.append)
    assert speaker.start("Bom dia. Boa noite.", Tone(speed=200), 0.3)
    until(lambda: not speaker.speaking)
    assert states == [True, False] and max(levels) > 0.3
    assert sink[0].volume == 0.3 and sink[0].stopped
    assert bytes(sink[0].heard) == b"".join(robot.say("Bom dia. Boa noite.", Tone(speed=200)))
    # A new speech replaces the one before it, and silence is immediate.
    speaker.start("Uma frase que não chega ao fim.", Tone())
    speaker.start("Outra.", Tone())
    speaker.hush()
    assert states[2:] == [True, False, True, False] and not speaker.speaking
    assert not speaker.start("", Tone())


def test_an_output_with_its_own_rate(app, services):
    speaker = Speaker(services.voice_service)
    speaker._rate, speaker._channels = 48_000, 2
    sound = next(robot.say("a"))
    assert len(speaker._fit(sound, robot.RATE)) == pytest.approx(len(sound) * 2 * 48_000 / robot.RATE, abs=8)


def test_the_settings(window, said):
    page = window.show_page("settings") or window.pages["settings"]
    voice = window.services.voice_service
    assert {key: slider.value() for key, slider in page.tone_sliders.items()} == {"speed": 100, "pitch": 50, "robot": 100}
    page.tone_sliders["pitch"].setValue(20)
    until(lambda: voice.tone() == Tone(pitch=20))
    page.hear_button.click()
    page.hear_threat_button.click()
    assert "Irmã Olho" in said[0] and "escapar" in said[1]
    voice.set_tone(Tone(150, 80, 10))  # It came from the phone.
    page.refresh()
    assert page._tone() == Tone(150, 80, 10)
