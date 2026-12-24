from __future__ import annotations

import hashlib
import io
import os
import wave
import zipfile
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.core.speakable import speakable
from taskfy.integrations.agents.events import Option, PermissionAsked, TextBlock, TurnFinished
from taskfy.integrations.speech import whisper
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from tests.test_agent import page, tell, until, window  # noqa: F401

VOICE = array("h", [0, 9000, -9000, 4000] * 4000).tobytes()


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path / "dados"))


@pytest.fixture()
def packages(monkeypatch):
    """The two files of the internet, small and invented."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name in ("Release/whisper-cli.exe", "Release/whisper.dll", "Release/outro.exe", "../fora.dll"):
            archive.writestr(name, name)
    files = {"https://a/programa": packed.getvalue(), "https://a/modelo": b"pesos"}

    def package(url: str) -> whisper.Package:
        return whisper.Package(url, len(files[url]), hashlib.sha256(files[url]).hexdigest())

    monkeypatch.setattr(whisper, "RUNNER", package("https://a/programa"))
    monkeypatch.setattr(whisper, "WEIGHTS", package("https://a/modelo"))

    def download(url: str, target: Path, login=None, progress=None) -> None:
        target.write_bytes(files[url])
        progress(100)

    monkeypatch.setattr(whisper.client, "download", download)
    return files


def test_answers_are_read_without_the_marks():
    text = "## Pronto\n\nCriei a **tarefa** `Prova` em [Hoje](https://x.y).\n\n- uma\n- duas\n\n```py\nx = 1\n```\n"
    assert speakable(text) == "Pronto. Criei a tarefa Prova em Hoje. uma. duas. O código está na tela."
    assert speakable("| a | b |\n|---|---|\n| 1 | 2 |") == "A tabela está na tela."
    assert speakable("Veja https://exemplo.com/a?b=c agora") == "Veja o link na tela agora."
    assert speakable("arquivo nome_do_arquivo.txt") == "arquivo nome_do_arquivo.txt."
    long = speakable("Uma frase curta. " * 200)
    assert len(long) < 1300 and long.endswith("curta. O resto está na tela.")
    assert speakable("---\n") == ""


def test_the_recognition_is_checked_before_it_is_used(services, packages):
    voice = services.voice_service
    assert not voice.ready()
    assert voice.install() and voice.ready()
    assert sorted(item.name for item in voice.folder.iterdir()) == ["fora.dll", "modelo.bin", "whisper-cli.exe", "whisper.dll"]
    packages["https://a/modelo"] = b"outro"
    with pytest.raises(ValidationError, match="não confere"):
        voice.install()
    assert voice.ready() and voice.progress is None  # The one that worked stays.
    voice.remove()
    assert not voice.ready() and [item.name for item in voice.folder.parent.glob(".baixando*")] == []


def test_the_download_can_be_cancelled_and_respects_the_offline_mode(services, packages, monkeypatch):
    voice = services.voice_service
    download = whisper.client.download

    def give_up(*args, **kwargs) -> None:
        voice.cancel_install()
        download(*args, **kwargs)

    monkeypatch.setattr(whisper.client, "download", give_up)
    assert voice.install() is False and not voice.ready()
    services.settings_service.set("privacy.offline_mode", "true")
    with pytest.raises(IntegrationUnavailableError):
        voice.install()


def test_speech_becomes_text_and_the_recording_is_erased(services, packages, monkeypatch):
    voice, seen = services.voice_service, {}
    with pytest.raises(TaskfyError, match="não está instalado"):
        voice.understand(VOICE)
    voice.install()

    def run(command, cwd, **_options):
        seen.update(command=command, folder=Path(cwd))
        with wave.open(str(Path(cwd) / "fala.wav")) as file:
            seen["sound"] = (file.getframerate(), file.getnchannels(), file.readframes(file.getnframes()))
        return SimpleNamespace(returncode=0, stdout=" [Música] Abra o Caderno de história.\n (risos)".encode())

    monkeypatch.setattr(whisper.subprocess, "run", run)
    assert voice.understand(VOICE) == "Abra o Caderno de história."
    assert seen["sound"] == (16_000, 1, VOICE) and not seen["folder"].exists()
    assert seen["command"][seen["command"].index("-l") + 1] == "pt"
    contexts = [whisper._context(seconds) for seconds in (1, 9, 20, 26, 60)]
    assert contexts == [512, 640, 1152, 1500, 1500]
    seen.clear()
    with pytest.raises(ValidationError, match="Não ouvi nada"):
        voice.understand(bytes(32_000))
    assert not seen
    monkeypatch.setattr(whisper.subprocess, "run", lambda *_a, **_k: SimpleNamespace(returncode=0, stdout=b" [BLANK_AUDIO]"))
    with pytest.raises(ValidationError, match="Não entendi"):
        voice.understand(VOICE)


@pytest.fixture()
def talking(page, monkeypatch):  # noqa: F811
    """A microphone and a voice that make no sound."""
    voice, said = page.voice, []
    on = {"now": False}
    monkeypatch.setattr(voice.microphone, "start", lambda: on.update(now=True) or "")
    monkeypatch.setattr(voice.microphone, "stop", lambda: on.update(now=False) or VOICE)
    monkeypatch.setattr(voice.speaker, "say", said.append)
    monkeypatch.setattr(voice.service, "ready", lambda: True)
    monkeypatch.setattr(voice.service, "understand", lambda sound: "Que tarefas eu tenho hoje?")
    page.window().show()
    page.window().show_page("agent")
    return SimpleNamespace(voice=voice, said=said, on=on)


def test_a_question_by_voice_has_a_spoken_answer(page, talking):  # noqa: F811
    voice = talking.voice
    voice.click()
    assert talking.on["now"] and voice.text() == "Enviar fala" and "Ouvindo" in page.status.text()
    voice.click()
    assert not talking.on["now"]
    until(lambda: page.service.agents_opened)
    agent = page.service.agents_opened[-1]
    assert ("prompt", "Que tarefas eu tenho hoje?") in agent.calls and page.composer.toPlainText() == ""
    options = (Option("allow", "Permitir"), Option("deny", "Recusar", False))
    tell(agent, PermissionAsked("1", "Fechar janela: chrome", "", options))
    assert talking.said == ["Preciso da sua confirmação na tela: Fechar janela: chrome"]
    tell(agent, TextBlock("Você tem **duas** tarefas."), TurnFinished())
    assert talking.said[1:] == ["Você tem **duas** tarefas."]
    # What is typed is answered in silence.
    page.composer.setPlainText("E amanhã?")
    page.send()
    tell(agent, TextBlock("Nenhuma."), TurnFinished())
    assert len(talking.said) == 2


def test_voice_never_sends_what_is_half_written_and_can_be_cancelled(page, talking):  # noqa: F811
    voice = talking.voice
    page.composer.setPlainText("Resuma:")
    voice.click()
    voice.click()
    until(lambda: "hoje" in page.composer.toPlainText())
    assert page.composer.toPlainText() == "Resuma: Que tarefas eu tenho hoje?" and not page.service.agents_opened
    voice.click()
    voice.cancel()
    assert not talking.on["now"] and voice.state == ""
    voice.click()
    page.window().show_page("tasks")
    assert not talking.on["now"] and voice.state == ""


def test_the_eye_follows_the_voice(page, talking, monkeypatch):  # noqa: F811
    voice, eye, levels = talking.voice, page.window().agent_state, []
    eye.level_changed.connect(levels.append)
    voice.click()
    assert (eye.state, eye.agent, eye.source) == ("listening", page.engine, "voice")
    voice._set_level(60)
    assert levels[-1] == 0.6
    voice.cancel()
    assert eye.state == "idle"
    voice.speaker.changed.emit(True)
    assert eye.state == "speaking"
    voice.speaker.changed.emit(False)
    assert eye.state == "idle"

    def unclear(_sound):
        raise ValidationError("Não entendi.")

    monkeypatch.setattr(voice.service, "understand", unclear)
    voice.click()
    voice.click()
    assert eye.state == "thinking"
    until(lambda: eye.state == "error")


def test_the_size_is_said_before_the_download(page, talking, monkeypatch):  # noqa: F811
    voice, installed = talking.voice, []
    monkeypatch.setattr(voice.service, "ready", lambda: bool(installed))
    monkeypatch.setattr(voice.service, "install", lambda: installed.append(1) or True)
    voice.click()
    dialog = page.window().findChildren(ConfirmDialog)[-1]
    assert not installed and "199 MB" in " ".join(item.text() for item in dialog.findChildren(type(page.status)))
    dialog.confirmed.emit()
    until(lambda: voice.state == "" and installed)
    QApplication.processEvents()
    voice.click()
    assert talking.on["now"]
