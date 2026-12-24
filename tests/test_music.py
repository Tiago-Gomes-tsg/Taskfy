from __future__ import annotations

import math
import os
import struct
import time
import wave

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtMultimedia")

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.ui.audio_controller import AudioController, track_title
from taskfy.ui.components.seek_slider import SeekSlider
from taskfy.ui.windows.main_window import MainWindow


def wait(condition, seconds: float = 8) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "o player não chegou ao estado esperado"
        QApplication.processEvents()
        time.sleep(0.005)


def make_wav(path, seconds: float = 3.0, pitch: int = 330):
    rate = 8000
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        samples = (int(3000 * math.sin(2 * math.pi * pitch * i / rate)) for i in range(int(rate * seconds)))
        file.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))
    return path


@pytest.fixture(autouse=True)
def trash(monkeypatch):
    """Collect what would go to the system trash instead of sending it there."""
    sent = []

    def fake(_controller, track):
        track.unlink()
        sent.append(track_title(track))
        return True

    monkeypatch.setattr(AudioController, "_to_trash", fake)
    return sent


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def player(app, tmp_path):
    controller = AudioController(build_services(AppConfig.for_testing(tmp_path)))
    controller.set_volume(0)
    yield controller
    controller.release()


def fill(player, tmp_path, *names: str, seconds: float = 3.0) -> None:
    files = [make_wav(tmp_path / f"{name}.wav", seconds, 300 + 10 * i) for i, name in enumerate(names)]
    copies, _repeated, refused = player.import_files(files)
    assert refused == 0
    player.enqueue(copies)


def titles(player) -> list[str]:
    return [track_title(path) for path in player.playlist]


def playing(player, title: str) -> bool:
    return player.is_playing() and player.current_label() == title and player.player.position() > 0


def test_adding_and_reordering_do_not_stop_the_music(player, tmp_path):
    fill(player, tmp_path, "um", "dois")
    player.play_index(0)
    wait(lambda: playing(player, "um"))
    fill(player, tmp_path, "tres")
    assert player.is_playing()
    player.reorder_playlist(list(reversed(player.playlist)))
    assert titles(player) == ["tres", "dois", "um"]
    assert playing(player, "um")
    assert player.index == 2


def test_next_track_starts_when_one_ends(player, tmp_path):
    fill(player, tmp_path, "curta", "longa", seconds=0.6)
    player.play_index(0)
    wait(lambda: playing(player, "longa"))


def test_queue_stops_at_the_end_without_repeat(player, tmp_path):
    player.settings.set_bool("audio.loop_playlist", False)
    fill(player, tmp_path, "unica", seconds=0.5)
    player.play_index(0)
    wait(lambda: playing(player, "unica"))
    wait(lambda: not player.is_playing())
    assert player.toggle_playback()
    wait(lambda: playing(player, "unica"))


def test_a_broken_file_is_reported_and_skipped(player, tmp_path):
    messages = []
    player.failed.connect(messages.append)
    bad = tmp_path / "ruim.mp3"
    bad.write_bytes(b"isto nao e musica")
    copies, _repeated, _refused = player.import_files([bad, make_wav(tmp_path / "boa.wav")])
    player.enqueue(copies)
    player.toggle_playback()
    wait(lambda: playing(player, "boa"))
    assert messages == ["Não foi possível tocar: ruim"]


def test_only_broken_files_do_not_loop_forever(player, tmp_path):
    messages = []
    player.failed.connect(messages.append)
    for name in ("a", "b"):
        (tmp_path / f"{name}.mp3").write_bytes(b"nada " + name.encode())
    copies, *_ = player.import_files([tmp_path / "a.mp3", tmp_path / "b.mp3"])
    player.enqueue(copies)
    player.toggle_playback()
    wait(lambda: len(messages) == 2)
    QTest.qWait(300)
    assert len(messages) == 2
    assert not player.is_playing()


def test_removing_the_only_track_silences_it(player, tmp_path, trash):
    fill(player, tmp_path, "um")
    player.play_index(0)
    wait(lambda: playing(player, "um"))
    player.remove_track(0)
    assert not player.is_playing()
    assert player.current_label() == "Sem música na fila"
    wait(lambda: trash == ["um"])
    assert list(player.services.config.music_dir.iterdir()) == []
    assert (tmp_path / "um.wav").exists()


def test_removing_the_current_track_plays_the_next(player, tmp_path):
    fill(player, tmp_path, "um", "dois")
    player.play_index(0)
    wait(lambda: playing(player, "um"))
    player.remove_track(0)
    wait(lambda: playing(player, "dois"))


def test_the_same_song_is_not_copied_twice(player, tmp_path):
    song = make_wav(tmp_path / "um.wav")
    copies, *_ = player.import_files([song])
    player.enqueue(copies)
    assert player.import_files([song, tmp_path / "sumiu.mp3"]) == ([], 1, 1)
    assert titles(player) == ["um"]


def test_shuffle_plays_everything_before_repeating(player, tmp_path):
    names = [f"m{i}" for i in range(6)]
    fill(player, tmp_path, *names, seconds=0.2)
    player.settings.set_bool("audio.shuffle", True)
    heard = [player.current_label()]
    for _ in range(5):
        player.index = player._next_index()
        heard.append(player.current_label())
    assert sorted(heard) == names


def test_queue_survives_a_restart(player, tmp_path):
    fill(player, tmp_path, "um", "dois")
    player.play_index(1)
    again = AudioController(player.services)
    assert titles(again) == ["um", "dois"]
    assert again.current_label() == "dois"
    again.release()


def test_click_on_the_position_bar_goes_there(app):
    bar = SeekSlider()
    bar.resize(400, 24)
    bar.setRange(0, 100_000)
    bar.show()
    asked = []
    bar.seek_requested.connect(asked.append)
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(300, 12))
    assert 70_000 < asked[-1] < 80_000


def test_music_page_accepts_dropped_folders(app, tmp_path):
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.show()
    window.show_page("music")
    try:
        page = window.pages["music"]
        assert page.empty.isVisible()
        folder = tmp_path / "disco"
        (folder / "lado b").mkdir(parents=True)
        make_wav(folder / "um.wav")
        make_wav(folder / "lado b" / "dois.wav", 2)
        (folder / "capa.txt").write_text("x")
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(folder))])
        event = QDropEvent(
            QPointF(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        )
        page.dropEvent(event)
        wait(lambda: page.playlist.count() == 2)
        assert {page.playlist.item(i).text() for i in range(2)} == {"um", "dois"}
        assert not page.empty.isVisible()
    finally:
        window.force_quit = True
        window.close()
