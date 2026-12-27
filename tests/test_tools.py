from __future__ import annotations

import json
import os
import struct
import time
from dataclasses import replace
from datetime import timedelta
from threading import Event, Thread

import psutil
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.time_utils import local_now
from taskfy.core.tools import benchmarks, health
from taskfy.integrations.system import probe
from taskfy.ui.components.device_tests import KeyboardTest, ScreenTest, tone
from taskfy.ui.windows.main_window import MainWindow
from tests.test_link import group, pair  # noqa: F401

GIB = health.GIB
GOOD = {
    "volumes": [{"name": "C:", "path": "C:\\", "free": 100 * GIB, "total": 200 * GIB}],
    "disks": [{"name": "SSD", "kind": "SSD", "health": "Healthy"}],
    "memory": {"total": 16 * GIB, "available": 8 * GIB},
    "battery": {"design": 50000, "full": 48000},
    "antivirus": [{"name": "Defender", "enabled": True, "updated": True}],
    "firewall": {"Domain": True, "Private": True, "Public": True},
    "reboot_pending": False,
    "booted_at": local_now().isoformat(),
    "shutdowns": 0,
    "blue_screens": 0,
    "faulty_devices": [],
}


def states(**changes) -> dict[str, str]:
    return {check.key: check.state for check in health.evaluate({**GOOD, **changes})}


def test_a_healthy_computer():
    checks = health.evaluate(GOOD)
    assert {check.state for check in checks} == {"ok"}
    assert health.summary(checks) == "Nenhum problema encontrado"


def test_missing_facts_are_not_called_healthy():
    found = {check.key: check.state for check in health.evaluate({})}
    assert set(found.values()) == {"unknown"}
    assert "battery" not in found  # A desktop has none.


@pytest.mark.parametrize(
    ("key", "changes", "state"),
    [
        ("storage", {"volumes": [{"name": "C:", "free": 5 * GIB, "total": 200 * GIB}]}, "bad"),
        ("disk", {"disks": [{"name": "HD", "health": "Unhealthy"}]}, "bad"),
        ("disk", {"disks": [{"name": "HD", "health": "Unknown"}]}, "unknown"),
        ("memory", {"memory": {"total": 100, "available": 10}}, "warn"),
        ("battery", {"battery": {"design": 100, "full": 60}}, "warn"),
        ("battery", {"battery": {"design": None, "full": 60}}, "unknown"),
        ("antivirus", {"antivirus": [{"name": "X", "enabled": False, "updated": True}]}, "bad"),
        ("antivirus", {"antivirus": [{"name": "X", "enabled": True, "updated": False}]}, "warn"),
        ("firewall", {"firewall": {"Domain": True, "Public": False}}, "bad"),
        ("updates", {"reboot_pending": True}, "warn"),
        ("uptime", {"booted_at": (local_now() - timedelta(days=9)).isoformat()}, "warn"),
        ("crashes", {"shutdowns": 1}, "warn"),
        ("crashes", {"blue_screens": 4}, "bad"),
        ("devices", {"faulty_devices": ["Wi-Fi"]}, "warn"),
    ],
)
def test_each_check(key, changes, state):
    assert states(**changes)[key] == state


def test_problems_come_first():
    checks = health.evaluate({**GOOD, "reboot_pending": True, "firewall": {"Public": False}})
    assert [check.state for check in checks[:3]] == ["bad", "warn", "ok"]
    assert health.summary(checks) == "1 problema e 1 ponto de atenção"


def test_a_probe_that_fails_leaves_the_facts_out(monkeypatch):
    class Result:
        stdout = b"nada"

    monkeypatch.setattr(probe.subprocess, "run", lambda *_args, **_options: Result())
    assert probe._windows_facts() == {}


def test_the_monitor_reads_the_processor_from_any_thread():
    monitor = probe.Monitor()
    readings = []
    limit = time.monotonic() + 0.4
    while time.monotonic() < limit:  # Keeps one core busy, so zero would be wrong.
        sum(range(1000))
    thread = Thread(target=lambda: readings.append(monitor.read()))
    thread.start()
    thread.join()
    assert 0 < readings[0]["cpu"] <= 100


def test_memory_and_disk_tests(tmp_path):
    mib = benchmarks.MIB
    found = benchmarks.memory(Event(), 300 * mib, 32 * mib)
    assert (found["errors"], found["tested"]) == (0, 32)
    assert benchmarks.disk(Event(), tmp_path, 100 * GIB, 8 * mib)["write"] > 0
    assert list(tmp_path.iterdir()) == []


def test_a_stopped_disk_test_leaves_no_file(tmp_path):
    stop = Event()
    stop.set()
    with pytest.raises(benchmarks.Stopped):
        benchmarks.disk(stop, tmp_path, 100 * GIB)
    assert list(tmp_path.iterdir()) == []


def test_results_keep_the_one_before(tmp_path, monkeypatch):
    service = build_services(AppConfig.for_testing(tmp_path)).tools_service
    for speed in (1000, 2500):
        monkeypatch.setattr(benchmarks, "cpu", lambda _stop, s=speed: {"one": s, "all": s * 5, "threads": 8})
        service.run("cpu")
    assert service.results()["cpu"]["text"].startswith("2.500 MB/s")
    assert service.results()["cpu"]["before"].startswith("1.000 MB/s")


def test_offline_mode_blocks_the_internet_test(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    services.settings_service.set_bool("privacy.offline_mode", True)
    with pytest.raises(ValidationError, match="offline"):
        services.tools_service.run("network")


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.show()
    window.show_page("tools")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    app.processEvents()


def wait(condition, seconds: float = 8) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "a tela não chegou ao estado esperado"
        QApplication.processEvents()
        time.sleep(0.005)


def test_the_page_shows_the_analysis(window):
    page = window.pages["tools"]
    wait(lambda: page.summary.text() == "1 problema")
    assert page.checks.count() > 5


def test_a_test_runs_and_can_be_stopped(window, monkeypatch):
    page = window.pages["tools"]
    page.set_mode("tests")

    def slow(stop):
        assert stop.wait(5)
        raise benchmarks.Stopped()

    monkeypatch.setattr(benchmarks, "cpu", slow)
    page.test_buttons["cpu"].click()
    assert not page.test_buttons["disk"].isEnabled()
    QTest.qWait(50)
    page.test_buttons["cpu"].click()
    wait(lambda: not page.running)
    assert page.test_buttons["disk"].isEnabled()

    monkeypatch.setattr(benchmarks, "cpu", lambda _stop: {"one": 5, "all": 9, "threads": 2})
    page.test_buttons["cpu"].click()
    wait(lambda: "núcleo" in page.test_results["cpu"].text())


def test_keyboard_panel_takes_every_key(window):
    page = window.pages["tools"]
    page.open_panel(KeyboardTest)
    panel = window.findChild(KeyboardTest)
    QApplication.processEvents()
    for key, code in ((Qt.Key.Key_Escape, 0x01), (Qt.Key.Key_Tab, 0x0F), (Qt.Key.Key_N, 0x31)):
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.ControlModifier, code, 0, 0)
        QApplication.sendEvent(panel, event)
    assert panel.pressed == {0x01, 0x0F, 0x31}
    assert panel.isVisible()
    panel.close_button.click()
    QTest.qWait(20)
    assert window.findChild(KeyboardTest) is None


def test_screen_test_ends_after_the_last_color(window):
    test = ScreenTest(window)
    closed = []
    test.destroyed.connect(lambda: closed.append(True))
    test.show()
    for _ in ScreenTest.COLORS:
        test.advance()
    wait(lambda: closed)


def test_tone_plays_only_on_the_chosen_side():
    samples = struct.unpack("<" + "h" * 2000, tone(True, False)[8000:12000])
    assert max(samples[0::2]) > 1000
    assert set(samples[1::2]) == {0}


def test_results_survive_a_damaged_setting(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    for value in ("{", json.dumps([1])):
        services.settings_service.set("tools.results", value)
        assert services.tools_service.results() == {}


# Other devices


def test_health_of_another_computer(group):  # noqa: F811
    here, there = group("aqui"), group("sala")
    pair(there, here)
    peer = here.tools_service.devices()[0]
    facts, _moment = here.tools_service.device_facts(peer)
    assert facts["name"] == "teste"
    there.link.stop()
    # What it said last is still there after it is turned off.
    assert here.tools_service.device_facts(peer)[0] == facts


def test_a_slow_reading_does_not_look_like_a_computer_out_of_reach(group, monkeypatch):  # noqa: F811
    here, there = group("aqui"), group("sala")
    pair(there, here)
    tools, ready, times = there.tools_service, Event(), []

    def slow():
        times.append(1)
        ready.wait(20)
        return probe.quick() | {"system": "Windows completo"}

    monkeypatch.setattr(tools, "facts", slow)
    monkeypatch.setattr("taskfy.core.services.tools_service.ANSWER_SECONDS", 0.2)
    ask = lambda: here.link.ask(there.link.device_id, "GET", "/saude")["facts"]  # noqa: E731
    first = ask()
    assert first["memory"]["total"] and first["system"] != "Windows completo"
    ready.set()
    monkeypatch.setattr("taskfy.core.services.tools_service.ANSWER_SECONDS", 20)
    assert ask()["system"] == ask()["system"] == "Windows completo" and len(times) == 1


def test_a_phone_sends_its_health(group):  # noqa: F811
    here, there = group("aqui"), group("celular")
    pair(there, here)
    peer = here.tools_service.devices()[0]
    peer = replace(peer, kind="phone")
    with pytest.raises(TaskfyError, match="Abra o Taskfy"):
        here.tools_service.device_facts(peer)
    target = there.tools_service.devices()[0].device_id
    with pytest.raises(TaskfyError):
        there.link.ask(target, "POST", "/saude", {"facts": {"volumes": [{"name": "x"}]}})
    phone = {"kind": "phone", "name": "Celular", "memory": GOOD["memory"], "volumes": GOOD["volumes"]}
    there.link.ask(target, "POST", "/saude", {"facts": phone})
    facts, _moment = here.tools_service.device_facts(peer)
    assert facts == phone
    assert not {"antivirus", "firewall"} & {check.key for check in health.evaluate(facts)}


def test_the_page_changes_device(group):  # noqa: F811
    app = QApplication.instance() or QApplication([])
    here, there = group("aqui"), group("sala")
    pair(there, here)
    window = MainWindow(here)
    window.show()
    window.show_page("tools")
    page = window.pages["tools"]
    wait(lambda: page.facts)
    assert page.device_choice.isVisible()
    page._choose_device(1)
    wait(lambda: page.facts)
    assert (page.about_title.text(), page.now.isVisible()) == ("sala", False)
    window.force_quit = True
    window.close()
    app.processEvents()


def test_the_programs_are_read_with_their_memory():
    found = {}
    for name, used in probe.program_memory():
        found[name.lower()] = max(used, found.get(name.lower(), 0))
    own = psutil.Process()
    assert found[own.name().lower()] >= own.memory_info().rss * 0.8
    assert not probe.SYSTEM_PROCESSES & {name for name, _used in probe.Monitor().read()["programs"]}
