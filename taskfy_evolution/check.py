"""Opens a version out of sight, with a copy of the data, and visits every page."""

from __future__ import annotations

import ast
import compileall
import importlib.util
import sys
import traceback
import zipfile
from pathlib import Path

from taskfy_evolution.runtime import SOURCE_ZIP


def main(folder: str, report: str) -> int:
    try:
        text, code = _visit(folder), 0
    except BaseException:
        text, code = traceback.format_exc(), 1
    # The packaged program has no console.
    Path(report).write_text(text, encoding="utf-8")
    return code


def _imports(sources: list[str]) -> set[str]:
    names: set[str] = set()
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names.update(item.name for item in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module)
    return names


def _missing_modules(folder: Path) -> set[str]:
    """Modules the version uses and the installed program does not have. The tests run in another Python."""

    def missing(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is None
        except (ImportError, ValueError):
            return True

    before: set[str] = set()
    if SOURCE_ZIP.is_file():
        with zipfile.ZipFile(SOURCE_ZIP) as archive:
            files = [name for name in archive.namelist() if name.startswith("taskfy/") and name.endswith(".py")]
            before = _imports([archive.read(name).decode("utf-8") for name in files])
    wanted = _imports([path.read_text(encoding="utf-8") for path in folder.rglob("*.py")])
    return {name for name in wanted - before if missing(name)}


def _visit(folder: str) -> str:
    sys.path.insert(0, folder)
    problems: list[str] = []
    if missing := _missing_modules(Path(folder)):
        raise RuntimeError(f"Usa partes que este programa não tem: {', '.join(sorted(missing))}")

    import taskfy

    if not Path(taskfy.__file__).resolve().is_relative_to(Path(folder).resolve()):
        raise RuntimeError(f"Abriu outra versão: {taskfy.__file__}")
    from PySide6.QtWidgets import QApplication

    from taskfy.app.bootstrap import build_services
    from taskfy.app.config import AppConfig
    from taskfy.ui.windows.main_window import MainWindow

    sys.excepthook = lambda *error: problems.append("".join(traceback.format_exception(*error)))
    app = QApplication([])
    app.setStyle("Fusion")
    services = build_services(AppConfig.load())
    services.settings_service.set_bool("privacy.offline_mode", True)
    window = MainWindow(services)
    window.show()
    for key in window.pages:
        window.show_page(key)
        app.processEvents()
    pages = len(window.pages)
    window.force_quit = True
    window.close()
    app.processEvents()
    if problems:
        raise RuntimeError(problems[0])
    # The packaged program does not keep what it compiles, and without it each start would take longer.
    compileall.compile_dir(folder, quiet=2)
    return f"{pages} páginas abertas"
