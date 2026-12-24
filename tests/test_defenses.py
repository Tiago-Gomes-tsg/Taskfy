from __future__ import annotations

import json
import os
import sys
from threading import Event, Timer

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.cyber import defenses
from taskfy.core.errors import ValidationError
from taskfy.integrations.cyber import defenses as tools
from taskfy.ui.components.defense_panel import DefensePanel


@pytest.fixture
def service(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path)).security_service


def states(checks):
    return [check.state for check in checks]


def test_every_tool_teaches_and_can_be_read():
    assert set(defenses.READERS) == {item.key for item in defenses.DEFENSES}
    for item in defenses.DEFENSES:
        assert len(item.steps) >= 3 and len(item.exercise) == 3 and item.protects and item.limits
        assert bool(item.package) == bool(item.size and item.program and item.files)


def test_defender_answers():
    assert states(defenses.read_defender(0, "found no threats")) == ["ok"]
    threat = "Threat                  : Virus:DOS/Teste\nResources               : 1 total\n    file                : C:\\a b.txt\n"
    found = defenses.read_defender(2, threat)[0]
    assert found.state == "bad" and "Virus:DOS/Teste" in found.value and "C:\\a b.txt" in found.value
    with pytest.raises(ValidationError):
        defenses.read_defender(2, "CmdTool: Failed with hr = 0x80508023")


def test_the_list_of_winget_is_read_by_its_columns():
    text = (
        "\r   - \rNome            ID                Versão    Disponível\r\n" + "-" * 58 + "\r\n"
        "Any Desk 9      AnyDesk.AnyDesk   ad 9.7.3  9.8.6\r\n"
        "Git             Git.Git           2.54.0    2.56.1.2\r\n"
        "2 atualizações disponíveis.\r\n"
    )
    first, second = defenses.read_updates(0, text)
    assert first.title == "Any Desk 9" and first.value.startswith("ad 9.7.3 → 9.8.6\n")
    assert "--id Git.Git " in second.value
    assert states(defenses.read_updates(0, "Nenhuma atualização.\r\n")) == ["ok"]


def test_yara_and_gitleaks_answers():
    assert states(defenses.read_yara(0, '{"matches": []}')) == ["unknown"]
    with pytest.raises(ValidationError, match="regra"):
        defenses.read_yara(1, "")
    leak = {"RuleID": "github-pat", "File": "a.py", "StartLine": 2}
    assert defenses.read_secrets(0, json.dumps([leak]))[0].value == "a.py, linha 2"
    assert states(defenses.read_secrets(0, "[]")) == ["ok"]
    assert len(defenses.read_secrets(0, json.dumps([leak] * 100))) == defenses.LARGEST_LIST + 1


def test_paths_start_at_the_examined_folder(tmp_path):
    inside = f"nome\n{tmp_path / 'a' / 'b.txt'}"
    assert defenses.shown_inside(inside, tmp_path) == "nome\na › b.txt"
    assert defenses.shown_inside(f"{tmp_path.as_posix()}/a/b.py, linha 2", tmp_path) == "a › b.py, linha 2"
    assert defenses.shown_inside("outra/coisa", tmp_path) == "outra/coisa"


def test_packages_are_joined_and_sorted_by_severity():
    def package(name, score, *ids):
        return {"package": {"name": name, "version": "1"}, "groups": [{"ids": [ids[0]], "aliases": list(ids), "max_severity": score}]}

    answer = {"results": [
        {"packages": [package("leve", "", "PYSEC-1")]},
        {"packages": [package("grave", "9.8", "PYSEC-2", "CVE-2020-1"), package("leve", "4.1", "PYSEC-1")]},
    ]}
    grave, leve = defenses.read_packages(1, json.dumps(answer))
    assert grave.title == "grave 1" and grave.state == "bad" and "9,8 de 10" in grave.value and "CVE-2020-1" in grave.value
    assert leve.state == "warn" and leve.value.startswith("1 falha")
    assert states(defenses.read_packages(0, '{"results": []}')) == ["ok"]
    with pytest.raises(ValidationError, match="lista"):
        defenses.read_packages(128, "")


def test_exercises_keep_changes_and_invent_the_key(service):
    secrets = defenses.by_key("secrets")
    path = service.exercise_file(secrets)
    text = path.read_text("utf-8")
    assert defenses.FAKE_KEY not in text and "gh" + "p_" in text
    path.write_text("mudei", "utf-8")
    assert service.exercise_file(secrets).read_text("utf-8") == "mudei"


def test_what_is_refused(service, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "find", lambda _defense: "")
    with pytest.raises(ValidationError, match="não está"):
        service.defend(defenses.by_key("yara"))
    monkeypatch.setattr(tools, "find", lambda _defense: "x")
    monkeypatch.setattr(tools, "run", lambda *_args: pytest.fail("não devia rodar"))
    with pytest.raises(ValidationError, match="pasta"):
        service.defend(defenses.by_key("defender"), tmp_path / "nada")
    service.settings.set_bool("privacy.offline_mode", True)
    for key in ("packages", "updates"):
        with pytest.raises(ValidationError, match="offline"):
            service.defend(defenses.by_key(key), tmp_path)


def test_a_tool_can_be_stopped():
    stop = Event()
    Timer(0.3, stop.set).start()
    with pytest.raises(ValidationError, match="parou"):
        tools.run([sys.executable, "-c", "import time; time.sleep(30)"], stop)


def test_the_panel_installs_only_after_a_yes(service, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tools, "find", lambda _defense: "")
    monkeypatch.setattr(tools, "install", lambda _defense: pytest.fail("não devia instalar"))
    panel = DefensePanel(service)
    asked = []
    monkeypatch.setattr("taskfy.ui.components.defense_panel.confirm", lambda _source, title, *_rest: asked.append(title))
    panel.show_tool("yara")
    tool = panel.panels["yara"][2]
    assert not tool.install.isHidden() and tool.start.isHidden() and tool.remove.isHidden()
    assert "rule carta_falsa" in tool.editor.toPlainText()
    tool.install.click()
    assert asked == ["Instalar YARA-X?"]
    monkeypatch.setattr(tools, "find", lambda _defense: "x")
    panel.refresh()
    assert tool.install.isHidden() and not tool.remove.isHidden() and tool.practise.isEnabled()
    panel.deleteLater()
    app.processEvents()
