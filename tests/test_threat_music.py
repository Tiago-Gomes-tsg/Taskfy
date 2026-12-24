"""The music game of the threat mode: the songs, the rules, the sound and the screen."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from taskfy.ui import motion
from taskfy.ui.threat import band, mode, music, sounds
from tests.test_threat import start, until, window  # noqa: F401

SONGS = pytest.mark.parametrize("song", music.SONGS, ids=lambda song: song["name"])


def perform(game, error: float = 0.0, skip=lambda number: False) -> None:
    """Plays the song, a little late, letting some notes pass."""
    waiting = [note for number, note in enumerate(game.notes) if not skip(number)]
    release: list[tuple[float, int]] = []
    now = -1.0
    while not game.over:
        now += 1 / 120
        game.advance(now)
        for moment, lane in [one for one in release if one[0] <= now]:
            game.release(lane, now)
            release.remove((moment, lane))
        while waiting and waiting[0].time + error <= now:
            note = waiting.pop(0)
            game.press(note.lane, now)
            release.append((note.time + note.long + 0.05, note.lane))


@SONGS
def test_the_songs_can_be_written_and_played(song):
    length = music.length_of(song)
    assert 50 < length < 80
    assert set(song["order"]) <= set(song["parts"])
    for part in song["parts"].values():
        assert len(part.get("lead", part["chords"])) == len(part["chords"])
        assert all(len(line) == 16 for line in part.get("lead", ()))
        assert all(len(line) == 16 for line in music.BEATS[part["beat"]].values() if isinstance(line, str))
    notes = music.chart(song)
    assert {note.lane for note in notes} == set(range(music.LANES))
    for before, after in zip(notes, notes[1:], strict=False):
        assert after.time - before.time > 0.2  # Two hands can follow it.
        assert after.time > before.time + before.long
    assert notes[0].time > 1 and notes[-1].time + notes[-1].long < length


@SONGS
def test_whoever_reaches_the_end_of_the_song_defeats_her(song):
    game = music.MusicGame(song)
    perform(game, error=0.03)
    assert game.over == "won" and game.energy == music.ENERGY
    assert game.right == game.longest == len(game.notes) and game.times() == 4
    good = music.MusicGame(song)
    perform(good, error=0.1, skip=lambda number: number % 5 == 4)  # A beginner wins too.
    assert good.over == "won" and good.score < game.score


def test_who_does_nothing_or_presses_everything_loses():
    game = music.MusicGame(music.SONGS[0])
    perform(game, skip=lambda number: True)
    assert game.over == "lost" and game.said[-1] == "lost" and game.now < 15
    game = music.MusicGame(music.SONGS[0])
    now = 0.0
    while not game.over:
        now += 0.05
        game.advance(now)
        game.press(round(now / 0.05) % 4, now)
    assert game.over == "lost"


def test_a_long_note_is_held_and_may_be_let_go():
    game = music.MusicGame(music.SONGS[0])
    note = next(note for note in game.notes if note.long)
    for other in game.notes:
        if other is not note:
            other.state = "hit"
    game.advance(note.time)
    assert game.press(note.lane, note.time) is note and note.state == "held"
    game.release(note.lane, note.time + 0.1)
    assert note.state == "let go" and game.said[-1] == "let go" and not game.held
    note.state = ""
    game.press(note.lane, note.time)
    before = game.score
    game.advance(note.time + note.long)
    assert note.state == "hit" and game.score > before


def test_before_the_song_nothing_is_an_error():
    game = music.MusicGame(music.SONGS[0])
    game.press(0, -1.0)
    assert game.energy == 70 and not game.said


@SONGS
def test_the_sound_of_the_songs(song):
    both, lead = band.compose(song)
    assert len(both) == len(lead) == round((music.length_of(song) + 1.5) * sounds.RATE)
    assert np.isfinite(both).all() and 0.5 < np.abs(both + lead).max() <= 1
    # The melody starts exactly with each note.
    for note in music.chart(song)[:20]:
        at = round(note.time * sounds.RATE)
        after = np.abs(lead[at : at + 400]).max()
        assert after > 0.05


class Sink:
    """An output that plays as much as the test wants."""

    def __init__(self):
        self.room, self.heard, self.volume = 4000, b"", 1.0

    def bufferSize(self):  # noqa: N802
        return 4000

    def bytesFree(self):  # noqa: N802
        return self.room

    def write(self, data):
        self.heard += data
        self.room = 0
        return len(data)

    def setVolume(self, volume):  # noqa: N802
        self.volume = volume

    def stop(self):
        pass

    deleteLater = stop  # noqa: N815


def test_the_band_knows_the_moment_that_is_heard(window, monkeypatch):  # noqa: F811
    sink = Sink()
    monkeypatch.setattr(band, "open_output", lambda *_args: (sink, sink, sounds.RATE, 1))
    player, song = band.Band(window), music.SONGS[0]
    ones = np.ones(sounds.RATE * 3, np.float32)
    player._known = {song["name"]: (ones * 0.25, ones * 0.5)}
    player.start(song, -0.05, 0.5)
    player._timer.stop()
    assert player.heard() == pytest.approx(-0.05)
    sink.room = 4000
    assert player.heard() == pytest.approx(-0.05 + 2000 / sounds.RATE)
    player.melody(False)
    player._feed()
    sink.room = 4000
    player._feed()
    heard = np.frombuffer(sink.heard, "<i2") / 32767
    assert abs(heard[:1000]).max() == 0  # Silence before the song.
    assert heard[1500] == pytest.approx(0.75, abs=0.01)
    assert heard[-1] == pytest.approx(0.25, abs=0.01)  # Only the band, after an error.
    sink.room = 4000
    for _ in range(60):
        player._feed()
        sink.room = 4000
    assert not np.frombuffer(sink.heard[-2000:], "<i2").any()  # After the end.
    player.stop()
    assert player.heard() is None


@pytest.fixture
def show(window):  # noqa: F811
    window.services.settings_service.set("threat.game", "music")
    return start(window)


def test_the_screen(show, window, monkeypatch):  # noqa: F811
    assert "música" in show.accessibleName() and show.phase == "omen"
    QTest.keyClick(show, Qt.Key.Key_Space)
    assert show.phase == "play" and show.game.now < 0
    moment = [show.game.notes[0].time]
    monkeypatch.setattr(type(show), "_now", lambda self: moment[0])
    note = show.game.notes[0]
    QTest.keyPress(show, Qt.Key(ord("DFJK"[note.lane])))
    assert note.state and show.game.right == 1
    show.grab()
    QTest.keyRelease(show, Qt.Key(ord("DFJK"[note.lane])))
    # And with the mouse, in the column of the next one.
    note = show.game.notes[1]
    moment[0] = note.time
    place = show._spot(note.lane + 0.5, 0.0)[0]
    QTest.mouseClick(show, Qt.MouseButton.LeftButton, pos=QPointF(place.x(), place.y()).toPoint())
    assert show.game.right == 2 and show._mouse_lane is None
    show.pause("Pausado")
    show.grab()
    QTest.keyClick(show, Qt.Key.Key_Space)
    assert not show.paused and show._moment == pytest.approx(moment[0] - 1.5)
    # The song ends: she is defeated, and the record is of this game only.
    for one in show.game.notes:
        one.state = "hit"
    moment[0] = show.game.length
    until(lambda: show.phase == "won")
    show.grab()
    assert show.again.isVisible()
    first = show.game.song["name"]
    show.again.click()
    assert show.phase == "play" and show.game.song["name"] != first
    show.finish()
    assert window.threat.best("music") >= 1000 and window.threat.best("ship") == 0


def test_without_animations_it_goes_straight_to_the_song(window):  # noqa: F811
    motion._state.update(on=False)
    window.services.settings_service.set("threat.game", "music")
    show = start(window)
    assert show.phase == "play"
    show.grab()


def test_the_game_is_drawn_or_chosen(window):  # noqa: F811
    window.show_page("settings")
    page = window.pages["settings"]
    assert page.threat_game.currentData() == "ship"
    page.threat_game.setCurrentIndex(page.threat_game.findData(""))
    assert mode.game_of(window.services.settings_service) == ""
    names = set()
    for number in range(12):
        window.threat.chance.seed(number)
        names.add(type(start(window)).__name__)
        window.threat.stop()
    assert names == {"ThreatShow", "MusicShow"}


def test_the_phone_has_the_same_songs():
    root = Path(__file__).parents[1]
    assert json.loads((root / "celular/src/ameaca/musicas.json").read_text(encoding="utf-8")) == music.BOOK
