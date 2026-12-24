from __future__ import annotations

import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QLabel

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.backup.backup_service import FOLDERS
from taskfy.ui.camera import drawings, scenes, studio
from taskfy.ui.camera.effects import FILTERS
from taskfy.ui.camera.session import CameraSession, new_file
from taskfy.ui.camera.studio import Look, Studio, to_array, to_image
from taskfy.ui.camera.vision import FaceTracker, Pose, pose_from
from taskfy.ui.pages import camera_page
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def window(app, tmp_path, monkeypatch):
    # No test may turn a real camera on.
    monkeypatch.setattr(CameraSession, "devices", staticmethod(list))
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.show()
    window.show_page("camera")
    yield window
    page = window.pages["camera"]
    if hasattr(page, "feeder"):
        page.feeder.stop()  # Left running, it draws through the next tests and can hold them.
    page.shut_down()
    window.force_quit = True
    window.close()


def pause(milliseconds: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


def wait(condition, seconds: float = 15) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "a câmera não chegou ao estado esperado"
        pause(10)


def portrait(width: int = 640, height: int = 360) -> QImage:
    """A drawn person, which the models take for a real one."""
    image = scenes.scene("forest", width, height)
    painter = QPainter(image)
    drawings.plain_face(painter, Pose(x=width * 0.4, y=height * 0.42, size=height * 0.36))
    painter.end()
    return image


def turn_on(page) -> None:
    """Send drawn pictures as if they came from a camera."""
    page.session._open()
    page.feeder = QTimer(page)
    page.feeder.timeout.connect(lambda: page.session.feed(portrait()))
    page.feeder.start(15)
    wait(lambda: page.latest is not None)


@pytest.mark.parametrize("name", FILTERS)
def test_filters_keep_the_size(name):
    change = FILTERS[name][1]
    for width, height in ((640, 360), (321, 241)):
        picture = to_array(portrait(width, height))
        before = picture.copy()
        result = change(picture) if change else picture
        assert (result.shape, result.dtype) == (picture.shape, np.uint8)
        assert np.array_equal(picture, before)


def test_the_drawn_face_is_found_and_followed():
    tracker = FaceTracker()
    for _ in range(3):
        pose = tracker.find(to_array(portrait()))
    assert abs(pose.x - 256) < 15 and abs(pose.y - 151) < 20
    assert abs(pose.angle) < 5
    assert tracker.find(np.zeros((360, 640, 3), np.uint8)) is None


@pytest.mark.parametrize("place", (0.12, 0.3, 0.5, 0.7, 0.88))
def test_a_far_face_is_found_anywhere(place):
    image = scenes.scene("stage", 1280, 720)
    painter = QPainter(image)
    drawings.plain_face(painter, Pose(x=1280 * place, y=300, size=130))
    painter.end()
    pose = FaceTracker().find(to_array(image))
    assert abs(pose.x - 1280 * place) < 25


def test_pose_reads_mouth_and_eyes():
    points = np.zeros((478, 2))
    places = {
        33: (-30, 0), 133: (-10, 0), 159: (-20, -3), 145: (-20, 3),
        362: (10, 0), 263: (30, 0), 386: (20, 0), 374: (20, 0),
        234: (-50, 10), 454: (50, 10), 10: (0, -40), 152: (0, 90), 1: (0, 30),
        13: (0, 50), 14: (0, 75), 61: (-19, 60), 291: (19, 60),
    }  # fmt: skip
    for index, place in places.items():
        points[index] = place
    pose = pose_from(points + 200)
    assert (pose.x, pose.y) == (200, 200)
    assert pose.left_open == 1 and pose.right_open == 0
    assert pose.mouth_open > 0.8
    assert pose.turn == pytest.approx(0)


@pytest.mark.parametrize("costume", drawings.COSTUMES)
def test_every_costume_changes_the_face_only(costume):
    result, found = Studio().render(portrait(), Look(costume=costume, mirrored=False))
    changed = np.any(to_array(result) != to_array(portrait()), axis=2)
    assert found
    assert changed.sum() > 500
    assert not changed[:, 520:].any()


def test_avatar_only_hides_the_person():
    look = Look(costume="fox", only_avatar=True, background="space", mirrored=False)
    result, _found = Studio().render(portrait(), look)
    empty = to_array(scenes.scene("space", 640, 360))
    corner = to_array(result)[330:, 180:330]  # The shoulders were here.
    assert np.array_equal(corner, empty[330:, 180:330])


def test_only_avatar_never_shows_the_room_without_a_face():
    blank = QImage(640, 360, QImage.Format.Format_RGB32)
    blank.fill(0xFF00FF00)
    for background in ("none", "blur", "own"):
        look = Look(costume="fox", only_avatar=True, background=background)
        result, found = Studio().render(blank, look)
        assert not found
        assert np.array_equal(to_array(result), to_array(scenes.scene("stage", 640, 360)))


def test_own_background_and_mirror():
    own = QImage(100, 400, QImage.Format.Format_RGB32)
    own.fill(0xFF0000FF)
    result, _found = Studio().render(portrait(), Look(background="own", own_background=own))
    assert to_array(result)[5, 5].tolist() == [255, 0, 0]
    flipped, _found = Studio().render(portrait(), Look())
    assert np.array_equal(to_array(flipped)[:, ::-1], to_array(portrait()))


def test_images_survive_the_conversion():
    picture = np.random.default_rng(1).integers(0, 255, (31, 33, 3), np.uint8)
    assert np.array_equal(to_array(to_image(picture)), picture)


def test_every_choice_has_an_example(app):
    images = studio.thumbnails()
    assert all(f"filter:{key}" in images for key in FILTERS)
    assert all(f"costume:{key}" in images for key in drawings.COSTUMES)
    assert all(f"background:{key}" in images for key in studio.BACKGROUNDS if key != "own")


def test_opening_the_page_does_not_turn_the_camera_on(window, monkeypatch):
    started = []
    monkeypatch.setattr(CameraSession, "start", lambda _self, device: started.append(device))
    window.show_page("dashboard")
    window.show_page("camera")
    page = window.pages["camera"]
    assert not started and not page.session.active and not page.preview.on
    assert not page.photo.isEnabled() and not page.record.isEnabled()
    page.power.click()
    assert not started
    assert "Nenhuma câmera" in page.preview.message


def test_photo_is_saved_and_leaving_turns_the_camera_off(window):
    page = window.pages["camera"]
    turn_on(page)
    assert page.preview.on and page.preview.sign == "Câmera ligada"
    page.photo.click()
    saved = list(page.folder.glob("foto-*.jpg"))
    assert len(saved) == 1
    assert QImage(str(saved[0])).size() == portrait().size()
    window.show_page("dashboard")
    assert not page.session.active and not page.preview.on
    assert page.latest is None
    pause(60)
    assert page.preview.image is None  # A late picture is not shown.


def test_countdown_can_be_cancelled(window):
    page = window.pages["camera"]
    turn_on(page)
    page.countdown.setInterval(10)
    page.delay.setCurrentIndex(1)
    page.photo.click()
    assert page.preview.count == "3"
    page.photo.click()
    pause(80)
    assert not page.folder.exists()
    page.photo.click()
    wait(lambda: page.folder.exists() and any(page.folder.iterdir()))


def test_video_is_finished_when_the_page_is_left(window):
    page = window.pages["camera"]
    turn_on(page)
    page.record.click()
    assert page.preview.sign.startswith("Gravando 0:00, sem som")
    pause(1200)
    window.show_page("dashboard")
    wait(lambda: not page.recorder.busy)
    videos = list(page.folder.glob("video-*.mp4"))
    assert len(videos) == 1
    assert videos[0].stat().st_size > 2000
    window.show_page("camera")
    page.set_section("captures")
    texts = [item.text() for item in page.panels.currentWidget().findChildren(QLabel)]
    assert any(text.startswith("Vídeo de") for text in texts)


def test_a_failing_effect_turns_the_camera_off(window, monkeypatch):
    page = window.pages["camera"]
    turn_on(page)

    def broken(*_args):
        raise RuntimeError("sem memória")

    monkeypatch.setattr(Studio, "render", broken)
    wait(lambda: not page.session.active)
    assert "sem memória" in page.preview.message


def test_choices_mark_one_tile(window, monkeypatch):
    page = window.pages["camera"]
    page.choose("costume", "cat")
    page.choose("costume", "fox")
    assert page.tiles["avatarscostume:fox"].isChecked()
    assert page.tiles["maskscostume:none"].isChecked()
    assert not page.tiles["maskscostume:cat"].isChecked()
    monkeypatch.setattr(camera_page, "pick_task_image", lambda _parent: None)
    page.tiles["background:own"].click()
    assert page.session.look.background == "none"
    assert page.tiles["background:none"].isChecked()
    assert not page.tiles["background:own"].isChecked()


def test_captures_stay_out_of_backup_and_sharing(window):
    services = window.services
    folder = services.config.camera_dir
    assert folder.name not in FOLDERS
    for shared in services.link.shared_folders():
        assert not folder.is_relative_to(shared.path)


def test_names_do_not_repeat(tmp_path):
    first = new_file(tmp_path, "foto", ".jpg")
    first.touch()
    assert new_file(tmp_path, "foto", ".jpg") != first
