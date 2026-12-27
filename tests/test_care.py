from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from threading import Event

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services.care_service import WARN, CareService
from taskfy.core.time_utils import local_today
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.integrations.system import administrator, boost, cleaner, monitor, space
from taskfy.integrations.system.cleaner import BUSY, LOOK, SAFE, Cleaner
from taskfy.integrations.system.places import Places, size_text
from taskfy.integrations.system.tidy import Tidier
from taskfy.ui.components import care_space, care_tidy
from taskfy.ui.components.care_parts import VALUE
from taskfy.ui.pages.care_page import CarePage

REAL_TWEAK, REAL_STARTUP = boost.set_on, boost.set_startup
REAL_IS_ON, REAL_ENTRIES = boost.is_on, boost.startup_entries
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Needs Windows.")
OLD = time.time() - 5 * 86400


def wait(ready, seconds: float = 15) -> None:
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "It took too long"
        if app := QApplication.instance():
            app.processEvents()
        time.sleep(0.01)


def put(path: Path, size: int = 2 * 1024**2, *, moment: float = OLD, content: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content or b"x" * size)
    os.utime(path, (moment, moment))
    for folder in path.parents:
        if folder.name in ("Temp", "Local", "AppData") or not folder.exists():
            break
        os.utime(folder, (moment, moment))
    return path


@pytest.fixture()
def places(tmp_path):
    return Places.real(tmp_path / "dados")


@pytest.fixture()
def clean(places):
    return Cleaner(places)


def by_title(found):
    return {junk.title: junk for junk in found}


def shortcut(target: Path, link: Path) -> None:
    """A junction, which any user may create, unlike a symbolic link."""
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


# Cleaning


def test_the_list_says_what_is_safe_and_what_needs_a_look(clean, places):
    put(places.temp / "_MEI000038102/python314.dll")
    put(places.temp / "_MEI000038102/recurso.py")
    put(places.temp / "instalador/dados.bin")
    put(places.temp / "meu-projeto/app.py")
    put(places.temp / "agora/dados.bin", moment=time.time())
    put(places.temp / "ontem/dados.bin", moment=time.time() - 5 * 3600)
    for number in range(3):
        put(places.temp / f"{number}.tmp", 100)
    found = by_title(clean.scan())
    assert {title: junk.state for title, junk in found.items()} == {
        "_MEI000038102": SAFE, "instalador": SAFE, "meu-projeto": LOOK, "agora": BUSY, "ontem": LOOK, "3 arquivos pequenos soltos": SAFE,
    }  # fmt: skip
    assert "app.py" in found["meu-projeto"].why
    assert found["_MEI000038102"].group == "leftovers"


def test_claude_and_taskfy_are_never_rubbish(places, clean):
    ours = put(places.temp / "taskfy-aberto/base.dll").parent
    names = ("claude/s/1/nota.txt", "claude-notas/a.bin")
    for name in names:
        put(places.temp / name)
    put(places.home / ".cache/claude/a.bin")
    put(places.home / ".cache/modelo/a.bin")
    mine = Cleaner(Places(places.home, places.temp, places.local, places.roaming, places.windows, (), (ours,)))
    assert set(by_title(mine.scan())) == {"Cache de modelo"}
    for path in (places.home / ".claude/projects/x.jsonl", places.local / "Packages/Claude_abc/x", places.roaming / "Claude/x"):
        assert places.protected(path)
    assert places.protected(Path(r"\\outro\pasta"))
    assert not places.protected(places.home / "Downloads/claude-guia.pdf")


def test_known_caches_leave_what_the_person_would_miss(clean, places):
    chrome = places.local / "Google/Chrome/User Data/Default"
    kept = [put(chrome / name) for name in ("Login Data", "Network/Cookies", "Bookmarks")]
    put(chrome / "Cache/Cache_Data/f_1")
    put(places.local / "npm-cache/_cacache/a")
    put(places.home / ".gradle/caches/a")
    found = by_title(clean.scan())
    assert found["npm (Node)"].state == SAFE and found["Gradle (Android)"].state == LOOK
    assert clean.remove(found["Google Chrome, Default: Cache"]) == 2 * 1024**2
    assert not (chrome / "Cache").exists() and all(path.exists() for path in kept)


def test_removing_takes_only_the_chosen_one(clean, places):
    put(places.temp / "um/a.bin")
    os.chmod(put(places.temp / "um/dentro/so-leitura.bin"), 0o444)
    other = put(places.temp / "dois/a.bin")
    assert clean.remove(by_title(clean.scan())["um"]) == 4 * 1024**2
    assert [path.name for path in places.temp.iterdir()] == ["dois"] and other.exists()


def test_a_shortcut_goes_and_what_it_points_to_stays(clean, places):
    document = put(places.home / "Documentos/tese.docx")
    put(places.temp / "resto/a.bin")
    shortcut(document.parent, places.temp / "resto/atalho")
    os.utime(places.temp / "resto", (OLD, OLD))
    shortcut(document.parent, places.temp / "solto")
    found = by_title(clean.scan())
    assert set(found) == {"resto"} and found["resto"].size == 2 * 1024**2 and found["resto"].state == SAFE
    clean.remove(found["resto"])
    assert document.exists() and not (places.temp / "resto").exists()


def test_what_changed_or_is_elsewhere_is_refused(clean, places):
    put(places.temp / "resto/a.bin")
    junk = by_title(clean.scan())["resto"]
    put(places.temp / "resto/novo.docx", moment=time.time())
    with pytest.raises(ValidationError, match="mudou"):
        clean.remove(junk)
    document = put(places.home / "Documentos/tese.docx")
    for path in (document, places.temp, places.local, places.temp / "claude", places.temp / "../../Roaming"):
        forged = cleaner.Junk("temporary", "x", (path,), 10**12, 1, time.time() + 99, SAFE, "")
        with pytest.raises(ValidationError):
            clean.remove(forged)
        with pytest.raises(ValidationError):
            clean.remove(cleaner.Junk("developer", "x", (document,), 10**12, 1, time.time() + 99, SAFE, ""))
    assert document.exists() and (places.temp / "resto/a.bin").exists()


@WINDOWS
def test_an_open_file_keeps_the_whole_folder(clean, places):
    held = put(places.temp / "resto/a.bin")
    put(places.temp / "resto/b.bin")
    junk = by_title(clean.scan())["resto"]
    with held.open("rb"), pytest.raises(ValidationError, match="em uso"):
        clean.remove(junk)
    assert len(list((places.temp / "resto").iterdir())) == 2
    assert clean.remove(junk)


@WINDOWS
def test_a_loaded_library_keeps_the_whole_folder(clean, places):
    """Windows lets the folder change its name in this case, so it is not enough to try."""
    for name in ("python314.dll", "outra.bin"):
        put(places.temp / "_MEI0000a1b3" / name)
        put(places.temp / "outro" / name)
    library = Path(os.environ["SYSTEMROOT"]) / "System32/version.dll"
    for folder in ("_MEI0000a1b3", "outro"):
        shutil.copyfile(library, places.temp / folder / "python314.dll")
        put(places.temp / folder / "outra.bin")
        os.utime(places.temp / folder / "python314.dll", (OLD, OLD))
        os.utime(places.temp / folder, (OLD, OLD))
        junk = by_title(clean.scan())[folder]
        assert junk.state == SAFE
        code = f"import ctypes; ctypes.WinDLL(r'{places.temp / folder / 'python314.dll'}'); print(1, flush=True); input()"
        running = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stdin=subprocess.PIPE)
        try:
            running.stdout.readline()
            with pytest.raises(ValidationError, match="em uso"):
                clean.remove(junk)
            assert len(list((places.temp / folder).iterdir())) == 2
        finally:
            running.kill()
            running.communicate()


@WINDOWS
def test_a_program_that_is_running_is_seen(clean, places):
    """As a program made with PyInstaller: open, with its own folder of files in the temporary one."""
    folder = places.temp / "_MEI0000a1b2"
    folder.mkdir()
    program = folder / "espera.exe"
    shutil.copy(Path(os.environ["SYSTEMROOT"]) / "System32/PING.EXE", program)
    os.utime(program, (OLD, OLD))
    os.utime(folder, (OLD, OLD))
    running = subprocess.Popen([str(program), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
    try:
        time.sleep(0.5)
        assert by_title(clean.scan())["_MEI0000a1b2"].state == BUSY
    finally:
        running.kill()
        running.wait()
    wait(lambda: by_title(clean.scan())["_MEI0000a1b2"].state == SAFE)


def test_the_bin_is_asked_to_windows(clean, monkeypatch, pretend_places):
    monkeypatch.setattr(cleaner, "bin_size", lambda: (500, 2))
    junk = by_title(clean.scan())["Tudo o que está na Lixeira"]
    assert junk.state == LOOK and clean.remove(junk) == 500 and pretend_places == ["bin"]


def test_sizes_are_written_as_windows_does():
    assert [size_text(size) for size in (0, 900, 2048, 1.5 * 1024**2, 300 * 1024**2, 45 * 1024**3)] == [
        "0 bytes", "900 bytes", "2 KB", "1,5 MB", "300 MB", "45,0 GB",
    ]  # fmt: skip


# Space


def test_the_map_adds_the_folders_up(tmp_path):
    root = tmp_path / "disco"
    put(root / "a/b/grande.bin", 12 * 1024**2)
    put(root / "a/pequeno.bin", 100)
    put(root / "solto.bin", 50)
    shortcut(root / "a", root / "volta")
    found = space.scan(root, Event())
    assert found.size == 12 * 1024**2 + 150 and found.files == 3
    assert found.folders[root] == [(root / "a", 12 * 1024**2 + 100)]
    assert found.folders[root / "a"] == [(root / "a/b", 12 * 1024**2)]
    assert [item.path.name for item in found.largest] == ["grande.bin", "pequeno.bin", "solto.bin"]
    stop = Event()
    stop.set()
    with pytest.raises(ValidationError, match="parou"):
        space.scan(root, stop)


def test_repeated_files_are_compared_to_the_last_byte(places):
    root = places.home / "Downloads"
    body = b"y" * (2 * 1024**2)
    put(root / "original.bin", content=body, moment=OLD - 99)
    put(root / "x/copia.bin", content=body)
    put(root / "quase.bin", content=body[:-1] + b"z")
    for kept in ("projeto/node_modules/a.dll", "repo/a.bin", "../AppData/Local/App/a.dll"):
        put(root / kept, content=body)
    (root / "repo/.git").mkdir()
    os.link(root / "original.bin", root / "mesmo-arquivo.bin")
    groups = space.repeated(places.home, places, Event())
    assert len(groups) == 1 and len(groups[0]) == 2 and groups[0][1].path.name == "copia.bin"
    with pytest.raises(ValidationError):
        space.repeated(places.windows, places, Event())


def test_only_files_of_the_person_go_to_the_bin(places, monkeypatch):
    sent = []
    monkeypatch.setattr(space, "_move_to_trash", lambda path: sent.append(path.name) or True)
    for path in (places.windows / "a.dll", places.home / "Programas/a.exe", places.home / ".claude/a.jsonl"):
        put(path, 10)
        with pytest.raises(ValidationError):
            space.to_bin(path, places)
    space.to_bin(put(places.home / "Downloads/filme.mkv", 10), places)
    assert sent == ["filme.mkv"]


# Tidying


def test_tidying_and_putting_back(places, tmp_path):
    tidier = Tidier(places, tmp_path / "organizar.json")
    folder = places.home / "Downloads"
    names = ["foto.JPG", "nota.pdf", "musica.mp3", "sem-tipo", "coisa.xyz"]
    for name in names:
        put(folder / name, 10)
    left = [put(folder / name, 10) for name in ("baixando.crdownload", "atalho.lnk", "Minha pasta/dentro.pdf")]
    put(folder / "PDF/nota.pdf", 20)
    moves = tidier.plan(folder)
    assert {move.source.name: move.target.parent.name for move in moves} == {
        "foto.JPG": "Imagens", "nota.pdf": "PDF", "musica.mp3": "Músicas", "sem-tipo": "Outros", "coisa.xyz": "Outros",
    }  # fmt: skip
    assert tidier.apply(folder, moves) == (5, [])
    assert (folder / "PDF/nota.pdf").stat().st_size == 20 and (folder / "PDF/nota (2).pdf").stat().st_size == 10
    assert all(path.exists() for path in left) and tidier.plan(folder) == []
    assert tidier.last()["folder"] == str(folder)
    assert tidier.undo() == (5, [])
    assert all((folder / name).exists() for name in names) and not (folder / "Imagens").exists() and (folder / "PDF/nota.pdf").exists()
    with pytest.raises(ValidationError):
        tidier.undo()


def test_tidying_by_month_and_by_age(places, tmp_path):
    tidier = Tidier(places, tmp_path / "organizar.json")
    folder = places.home / "Downloads"
    put(folder / "velho.pdf", 10, moment=1_700_000_000)
    put(folder / "novo.pdf", 10, moment=time.time())
    assert [move.target.parent.name for move in tidier.plan(folder, "month", 30)] == ["2023-11"]


def test_projects_and_windows_are_not_tidied(places, tmp_path):
    tidier = Tidier(places, tmp_path / "organizar.json")
    put(places.home / "projeto/package.json", 10)
    put(places.home / "projeto/src/a.js", 10)
    for folder in (places.home / "projeto", places.home / "projeto/src", places.windows, places.home / ".claude", Path(places.home.anchor),
                   Path(r"\\outro\pasta"), places.home / "nao-existe"):  # fmt: skip
        with pytest.raises(ValidationError):
            tidier.plan(folder)


def test_a_changed_history_moves_nothing_from_elsewhere(places, tmp_path):
    history = tmp_path / "organizar.json"
    secret = put(places.home / "Documentos/segredo.txt", 10)
    folder = str(places.home / "Downloads")
    moves = [["roubado.txt", "../Documentos/segredo.txt"], ["../fora.txt", "PDF/a.pdf"], ["x.txt", str(secret)]]
    history.write_text(json.dumps([{"folder": folder, "at": "2026-01-01", "moves": moves}]), "utf-8")
    back, failed = Tidier(places, history).undo()
    assert back == 0 and len(failed) == 3 and secret.exists()
    history.write_text("quebrado", "utf-8")
    assert Tidier(places, history).last() is None


# Optimization


@WINDOWS
def test_settings_and_startup_change_and_come_back(monkeypatch):
    """With the real registry, in a folder of its own."""
    import winreg

    root = rf"Software\Taskfy-teste-{os.getpid()}"
    monkeypatch.setattr(boost, "_RUN", root + r"\Run")
    monkeypatch.setattr(boost, "_ALLOWED", root + r"\StartupApproved")
    monkeypatch.setenv("APPDATA", root)
    monkeypatch.setenv("PROGRAMDATA", root)
    tweak = boost.Tweak("x", "X", "", ((root, "Um", 0, 1), (root, "Dois", 5, 7)))
    try:
        assert not REAL_IS_ON(tweak)
        REAL_TWEAK(tweak, True)
        assert REAL_IS_ON(tweak)
        REAL_TWEAK(tweak, False)
        assert not REAL_IS_ON(tweak)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, root + r"\Run") as key:
            winreg.SetValueEx(key, "Programa", 0, winreg.REG_SZ, "programa.exe")

        def entry():
            return next(one for one in REAL_ENTRIES() if one.name == "Programa")

        assert entry().on and entry().mine
        REAL_STARTUP(entry(), False)
        assert not entry().on
        REAL_STARTUP(entry(), True)
        assert entry().on
        with pytest.raises(ValidationError):
            REAL_STARTUP(boost.StartupEntry("a", "a", True, False, "Run"), False)
    finally:
        for name in (r"\Run", r"\StartupApproved\Run", r"\StartupApproved", ""):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, root + name)


@WINDOWS
def test_scripts_run_and_the_administrator_is_asked(monkeypatch, pretend_places):
    import base64

    monkeypatch.setattr(boost, "_powershell", lambda: Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    good, bad = boost.Script("a", "A", "", "'oi'"), boost.Script("b", "B", "", "cmd /c exit 3")
    monkeypatch.setattr(boost, "SCRIPTS", (*boost.SCRIPTS, good, bad))
    assert boost.run(good) == "Terminou."
    with pytest.raises(TaskfyError, match="código 3"):
        boost.run(bad)
    with pytest.raises(ValidationError):
        boost.run(boost.Script("z", "Outro", "", "'x'"))
    trim = next(script for script in boost.SCRIPTS if script.key == "trim")
    assert boost.run(trim) == "Terminou."
    name, parameters = pretend_places[-1]
    code = base64.b64decode(parameters.split()[-1]).decode("utf-16-le")
    assert name == "powershell.exe" and "Optimize-Volume" in code
    monkeypatch.setattr(administrator, "run", lambda *_: None)
    with pytest.raises(ValidationError, match="recusado"):
        boost.run(trim)


@WINDOWS
def test_every_script_is_valid_powershell():
    """Read by PowerShell without running anything."""
    code = "\n".join(
        f"$e = $null; $null = [Management.Automation.Language.Parser]::ParseInput($env:S{place}, [ref]$null, [ref]$e); if ($e) {{ '{one.key}' }}"
        for place, one in enumerate(boost.SCRIPTS)
    )
    env = os.environ | {f"S{place}": one.code for place, one in enumerate(boost.SCRIPTS)}
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", code], capture_output=True, text=True, env=env, timeout=60)
    assert (result.returncode, result.stdout.strip(), result.stderr.strip()) == (0, "", "")


# Monitor


def test_the_monitor_sees_the_work_of_this_program():
    watch = monitor.DetailedMonitor()
    first = watch.read()
    assert first.cpu == 0 and first.read == 0 and first.memory_total > first.memory_used > 0
    end = time.monotonic() + 0.6
    while time.monotonic() < end:
        sum(range(1000))
    now = watch.read()
    watch.close()
    own = Path(sys.executable).name.lower()
    used = next(one for one in now.programs if one.name.lower() == own)
    assert used.cpu > 0 and used.memory > 10 * 1024**2
    assert 0 <= now.cpu <= 100 and len(now.cores) == os.cpu_count()
    assert now.graphics is None or 0 <= now.graphics <= 100


@WINDOWS
def test_ending_a_program(tmp_path):
    program = tmp_path / f"taskfy-teste-{os.getpid()}.exe"
    shutil.copy(Path(os.environ["SYSTEMROOT"]) / "System32/PING.EXE", program)
    running = subprocess.Popen([str(program), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
    try:
        assert monitor.end_program(program.name) == 1
        assert running.wait(5) is not None
        assert monitor.end_program(program.name) == 0
    finally:
        running.kill()
    for name in ("csrss.exe", "explorer.exe", Path(sys.executable).name):
        with pytest.raises(ValidationError):
            monitor.end_program(name)


# The room of the disks


def test_the_warning_comes_once_a_day(tmp_path, monkeypatch):
    services = build_services(AppConfig.for_testing(tmp_path))
    care = services.care_service
    gib = 1024**3
    volume = {"name": "C:", "path": "C:\\", "free": 14 * gib, "total": 240 * gib}
    small = {"name": "R:", "path": "R:\\", "free": gib, "total": 5 * gib}
    monkeypatch.setattr(care, "volumes", lambda: [volume, small])
    assert care.watch() == "C: tem só 14,0 GB livres" and care.watch() == ""
    care.set_warn_limit(0)
    assert care.watch() == "" and care.warn_limit() == 0
    before = (local_today() - timedelta(days=3)).isoformat()
    care.settings.set("care.space", json.dumps({"C:": [[before, 20 * gib]]}))
    care.watch()
    assert care.change("C:") == -6 * gib and care.change("R:") is None
    for broken in ("[1]", "{", '{"C:": 3}'):
        care.settings.set("care.space", broken)
        assert care.history() == {}
    care.settings.set(WARN, "muitos")
    assert CareService(care.settings, tmp_path).warn_limit() == 15


# The agent


def test_the_agent_only_deletes_what_is_safe(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    places = services.care_service.places
    box = ToolBox(services)
    put(places.temp / "resto/a.bin")
    project = put(places.temp / "projeto/a.py")
    seen = box.call("ver_limpeza", {})
    assert "resto: 2,0 MB, pode apagar" in seen and "projeto: 2,0 MB, só o usuário decide" in seen
    answer = box.call("limpar_disco", {"itens": ["resto", "projeto", "outro"]})
    assert answer.startswith("2,0 MB liberados.") and answer.count("não está entre") == 2
    assert project.exists() and not (places.temp / "resto").exists()
    put(places.home / "Downloads/a.pdf", 10)
    folder = {"pasta": str(places.home / "Downloads")}
    assert "a.pdf vai para PDF" in box.call("ver_organizacao", folder)
    assert box.call("organizar_pasta", folder) == "1 arquivos organizados."
    assert box.call("desfazer_organizacao", {}) == "1 arquivos voltaram."
    assert "a.pdf" in box.call("ver_espaco", folder)
    assert "Processador" in box.call("ver_uso_do_computador", {})
    for name in ("ver_espaco", "ver_organizacao"):
        with pytest.raises(ValidationError):
            box.call(name, {"pasta": r"\\outro\pasta"})


# The page


@pytest.fixture()
def page(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    services = build_services(AppConfig.for_testing(tmp_path))
    downloads = services.care_service.places.home / "Downloads"
    monkeypatch.setattr(care_tidy, "usual_folders", lambda: [("Downloads", downloads)])
    monkeypatch.setattr(care_tidy, "show_folder", lambda _path: None)
    for module in ("care_clean", "care_space", "care_boost"):
        monkeypatch.setattr(f"taskfy.ui.components.{module}.confirm", lambda _page, title, text, _ok, go: (asked.append((title, text)), go()))
    asked: list = []
    page = CarePage(services)
    page.asked, page.places = asked, services.care_service.places
    page.resize(1000, 700)
    page.show()
    app.processEvents()
    yield page
    page.hide()
    page.deleteLater()


def test_cleaning_on_the_page(page):
    panel, places = page.panels["clean"], page.places
    put(places.temp / "resto/a.bin")
    project = put(places.temp / "projeto/a.py")
    put(places.temp / "agora/a.bin", moment=time.time())
    panel.scan()
    wait(lambda: panel.found and not panel.work.running)
    assert panel.marked() == [] and not panel.remove_button.isEnabled()
    panel.mark_safe()
    assert [junk.title for junk in panel.marked()] == ["resto"]
    group = panel.tree.groups()[0]
    group.setCheckState(0, Qt.CheckState.Checked)
    assert {junk.title for junk in panel.marked()} == {"resto", "projeto"}, "What is in use cannot be marked"
    panel.mark_safe()
    panel.ask()
    wait(lambda: not panel.work.running)
    assert "não há como voltar" in page.asked[0][1] and project.exists() and not (places.temp / "resto").exists()
    assert panel.summary.text() == "2,0 MB liberados"


def test_repeated_files_on_the_page_always_leave_one(page, monkeypatch):
    panel, places = page.panels["space"], page.places
    page.set_mode("space")
    sent = []
    monkeypatch.setattr(care_space.space, "to_bin", lambda path, _places: sent.append(path.name))
    for number, name in enumerate(("antigo.bin", "novo.bin")):
        put(places.home / "Downloads" / name, moment=OLD + number)
    panel.set_view("repeated")
    panel.where.setCurrentIndex(panel.where.count() - 1)
    panel.scan()
    wait(lambda: panel.repeated.lines() and not panel.work.running)
    panel.repeated.mark(lambda _item: True)
    panel.ask()
    assert not page.asked
    panel.mark_newest()
    panel.ask()
    wait(lambda: sent and not panel.work.running)
    assert sent == ["novo.bin"]
    panel.set_view("folders")
    panel.scan()
    wait(lambda: panel.map and not panel.work.running)
    assert {line.data(0, VALUE).path.name for line in panel.large.lines()} >= {"antigo.bin", "novo.bin"}


def test_tidying_on_the_page(page):
    panel, folder = page.panels["tidy"], page.places.home / "Downloads"
    page.set_mode("tidy")
    put(folder / "a.pdf", 10)
    put(folder / "b.mp3", 10)
    panel.plan()
    wait(lambda: panel.tree.lines() and not panel.work.running)
    panel.tree.lines()[0].setCheckState(0, Qt.CheckState.Unchecked)
    panel.apply()
    wait(lambda: not panel.work.running and panel.undo_button.isVisible())
    assert (folder / "PDF/a.pdf").exists() != (folder / "Músicas/b.mp3").exists()
    panel.undo()
    wait(lambda: not panel.work.running)
    assert (folder / "a.pdf").exists() and (folder / "b.mp3").exists() and not panel.undo_button.isVisible()


def test_optimizing_on_the_page(page, pretend_places):
    panel = page.panels["boost"]
    page.set_mode("boost")
    wait(lambda: panel.loaded)
    panel.tweaks["transparency"].click()
    assert "transparency" in pretend_places and panel.tweaks["transparency"].isChecked()
    panel.ask(next(script for script in boost.SCRIPTS if script.key == "trim"))
    wait(lambda: any(isinstance(one, tuple) and one[0] == "nao-existe.exe" for one in pretend_places))
    wait(lambda: not panel.work.running)


def test_the_monitor_on_the_page(page):
    panel = page.panels["monitor"]
    page.set_mode("monitor")
    wait(lambda: panel.sample and panel.programs.topLevelItemCount())
    panel._sort_by(2)
    sizes = {one.name: one.memory for one in panel.sample.programs}
    shown = [sizes[line.data(0, VALUE)] for line in panel.programs.groups()]
    assert shown == sorted(shown, reverse=True)
    name = panel.programs.topLevelItem(3).data(0, VALUE)
    panel.programs.setCurrentItem(panel.programs.topLevelItem(3))
    panel._sort_by(0)
    assert panel._chosen() == name
    page.set_mode("clean")
    assert not panel.timer.isActive()
