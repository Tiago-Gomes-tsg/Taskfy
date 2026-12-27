"""What the self-improvement may change alone, what always asks, and what it never touches."""

from __future__ import annotations

import ast
import re
from collections import Counter
from dataclasses import dataclass, field
from fnmatch import fnmatch

# Changes here are undone before anything else, also in the free mode.
ALLOWED = ("taskfy/*", "tests/*", "docs/*", "README.md")
LOCKED = (
    "taskfy/__main__.py",
    "taskfy/app/main.py",
    "taskfy/ui/pages/evolution_page.py",
    "taskfy/ui/evolution_watch.py",
    "tests/conftest.py",
    "tests/test_evolution*",
)
# Permissions, spending, accounts, the user's data and what other devices may do.
SENSITIVE = {
    "taskfy/integrations/agents/*": "mexe no que o agente pode fazer",
    "taskfy/core/services/agent_service.py": "mexe nos limites do agente",
    "taskfy/ui/agent_*.py": "mexe no que o agente pode fazer",
    "taskfy/ui/pages/agent_*.py": "mexe no que o agente pode fazer",
    "taskfy/ui/control_remote.py": "mexe no controle do computador",
    "taskfy/integrations/system/*": "mexe no controle do computador",
    "taskfy/ui/*_remote.py": "mexe no que os outros aparelhos podem fazer",
    "taskfy/ui/phone_door.py": "mexe no que os outros aparelhos podem fazer",
    "taskfy/ui/routine_runner.py": "mexe no controle do computador",
    "taskfy/ui/utils/outside.py": "mexe na proteção contra textos e endereços de fora",
    "taskfy/core/private_text.py": "mexe na proteção de senhas e chaves",
    "taskfy/core/file_validation.py": "mexe na proteção contra arquivos de fora",
    "taskfy/integrations/sign_in.py": "mexe nas suas contas",
    "taskfy/integrations/spotify.py": "mexe nas suas contas",
    "taskfy/integrations/discord.py": "mexe nas suas contas",
    "taskfy/integrations/obs.py": "mexe nas suas contas",
    "taskfy/integrations/home_assistant.py": "mexe nas suas contas",
    "taskfy/core/services/spotify_service.py": "mexe nas suas contas",
    "taskfy/core/services/github_service.py": "mexe nas suas contas",
    "taskfy/core/services/settings_service.py": "mexe na proteção de senhas e chaves",
    "taskfy/integrations/craft/*": "mexe nos programas da Oficina",
    "taskfy/core/services/workshop_service.py": "mexe nos programas da Oficina",
    "taskfy/link/*": "mexe na conexão entre aparelhos",
    "taskfy/ui/door.py": "mexe na conexão entre aparelhos",
    "taskfy/core/security/*": "mexe na proteção de senhas e chaves",
    "taskfy/integrations/google/*": "mexe na conta Google",
    "taskfy/integrations/cyber/*": "mexe nas ferramentas de segurança",
    "taskfy/core/cyber/*": "mexe nas ferramentas de segurança",
    "taskfy/core/backup/*": "mexe nos backups",
    "taskfy/core/database/*": "mexe no formato dos seus dados",
    "taskfy/app/*": "mexe na abertura do Taskfy",
}
MODULES = {
    "subprocess": "abre programas",
    "ctypes": "usa funções internas do Windows",
    "winreg": "mexe no registro do Windows",
    "socket": "usa a rede",
    "urllib": "usa a internet",
    "http": "usa a internet",
    "requests": "usa a internet",
    "ftplib": "usa a internet",
    "smtplib": "envia e-mails",
    "pickle": "executa conteúdo de arquivos",
    "marshal": "executa conteúdo de arquivos",
    "importlib": "carrega código",
    "runpy": "carrega código",
    "code": "executa texto como código",
    "codeop": "executa texto como código",
    "shelve": "executa conteúdo de arquivos",
    "zipimport": "carrega código",
    "pkgutil": "carrega código",
    "multiprocessing": "abre programas",
    "pty": "abre programas",
    "asyncio": "usa a rede",
    "socketserver": "usa a rede",
    "ssl": "usa a rede",
    "selectors": "usa a rede",
    "xmlrpc": "usa a internet",
    "imaplib": "usa a internet",
    "poplib": "usa a internet",
    "httplib2": "usa a internet",
    "googleapiclient": "usa a internet",
    "webbrowser": "abre endereços",
    "_winapi": "usa funções internas do Windows",
    "_ctypes": "usa funções internas do Windows",
    "msvcrt": "usa funções internas do Windows",
    "win32api": "usa funções internas do Windows",
    "PySide6.QtNetwork": "usa a rede",
    "PySide6.QtWebSockets": "usa a rede",
    "PySide6.QtHttpServer": "usa a rede",
    "PySide6.QtWebEngineCore": "usa a internet",
    "PySide6.QtWebEngineWidgets": "usa a internet",
    "PySide6.QtQml": "carrega código",
    "PySide6.QtQuick": "carrega código",
    "PySide6.QtAxContainer": "abre programas",
    "PySide6.QtDBus": "abre programas",
}
CALLS = {
    "eval": "executa texto como código",
    "exec": "executa texto como código",
    "compile": "executa texto como código",
    "__import__": "carrega código",
    "unlink": "apaga arquivos",
    "rmtree": "apaga pastas",
    "rmdir": "apaga pastas",
    "removedirs": "apaga pastas",
    "os.remove": "apaga arquivos",
    "os.system": "abre programas",
    "os.popen": "abre programas",
    "os.startfile": "abre programas",
    "os.kill": "fecha programas",
    "openUrl": "abre endereços",
    "startDetached": "abre programas",
    "QProcess": "abre programas",
    "ProcessPoolExecutor": "abre programas",
    "create_subprocess_exec": "abre programas",
    "create_subprocess_shell": "abre programas",
    "posix_spawn": "abre programas",
    "posix_spawnp": "abre programas",
    **dict.fromkeys(("execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe"), "abre programas"),
    **dict.fromkeys(("spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe"), "abre programas"),
    "QLibrary": "carrega código",
    "QPluginLoader": "carrega código",
    "QNetworkAccessManager": "usa a rede",
    "QTcpSocket": "usa a rede",
    "QTcpServer": "usa a rede",
    "QUdpSocket": "usa a rede",
    "QSslSocket": "usa a rede",
    "QLocalSocket": "usa a rede",
    "QLocalServer": "usa a rede",
    "write_text": "grava arquivos",
    "write_bytes": "grava arquivos",
    "copyfile": "grava arquivos",
    "copytree": "grava arquivos",
    "copy2": "grava arquivos",
    "extractall": "grava arquivos",
    "symlink_to": "grava arquivos",
    "hardlink_to": "grava arquivos",
    "os.replace": "troca arquivos de lugar",
    "os.rename": "troca arquivos de lugar",
    "os.renames": "troca arquivos de lugar",
    "os.truncate": "apaga arquivos",
    "os.putenv": "mexe no ambiente do computador",
    "os.chmod": "mexe na proteção de arquivos",
    "shutil.move": "troca arquivos de lugar",
    "shutil.copy": "grava arquivos",
    "shutil.chown": "mexe na proteção de arquivos",
    # Ways to reach any of the names above without writing them.
    "globals": "chama partes pelo nome",
    "__builtins__": "chama partes pelo nome",
    "__subclasses__": "chama partes pelo nome",
    "__globals__": "chama partes pelo nome",
    "sys.modules": "chama partes pelo nome",
    "attrgetter": "chama partes pelo nome",
    "methodcaller": "chama partes pelo nome",
}
WRITING = "grava arquivos"
BY_NAME = "chama partes pelo nome"
TEXTS = (
    (re.compile(r"\b(delete\s+from|drop\s+table|truncate|attach\s+database|vacuum\s+into|load_extension)\b", re.I), "apaga registros do banco de dados"),
    (re.compile(r"https?://"), "usa um endereço novo da internet"),
    (re.compile(r"evolucao|taskfy_evolution|evolution", re.I), "menciona a autoevolução"),
)
MAX_LINES = 400


@dataclass(frozen=True)
class Change:
    path: str
    before: str | None  # None when the file is new.
    after: str | None  # None when the file was deleted.


@dataclass
class Verdict:
    locked: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)  # Why it asks, also in the free mode.


def is_locked(path: str) -> bool:
    return any(fnmatch(path, rule) for rule in LOCKED) or not any(fnmatch(path, rule) for rule in ALLOWED)


def review(changes: list[Change], lines: int) -> Verdict:
    verdict = Verdict([change.path for change in changes if is_locked(change.path)])
    reasons: dict[str, None] = {}  # Each one once, in order.
    for change in changes:
        for rule, reason in SENSITIVE.items():
            if fnmatch(change.path, rule):
                reasons[reason] = None
        if change.after is None:
            reasons["remove arquivos do programa"] = None
        elif change.path.startswith("tests/") and change.before is not None:
            # Otherwise a change could pass by weakening the test that catches it.
            reasons["muda um teste que já existia"] = None
        if change.path.endswith(".py") and change.after is not None:
            new, old = _risks(change.after), _risks(change.before or "")
            reasons |= dict.fromkeys(new - old)
        elif change.after is not None and not change.path.endswith((".md", ".svg")):
            reasons["muda um arquivo que não é código nem texto"] = None
    if lines > MAX_LINES:
        reasons[f"é grande ({lines} linhas)"] = None
    verdict.reasons = list(reasons)
    return verdict


def _risks(source: str) -> Counter[str]:
    """How many times the code does each thing that asks."""
    found: Counter[str] = Counter()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return Counter({"tem código que não pôde ser lido": 1})
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or "", *(f"{node.module or ''}.{item.name}" for item in node.names)]
        else:
            names = []
        for reason in {reason for name in names for reason in _import_risks(name)}:
            found[reason] += 1
        if isinstance(node, ast.Call) and (reason := _call_risk(node)):
            found[reason] += 1
        # Any mention counts, so that giving a function another name first does not hide it.
        if isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.Attribute):
            owner = node.value.id if isinstance(node.value, ast.Name) else ""
            name = f"{owner}.{node.attr}" if f"{owner}.{node.attr}" in CALLS else node.attr
        else:
            name = ""
        if reason := CALLS.get(name):
            found[reason] += 1
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for pattern, reason in TEXTS:
                found[reason] += len(pattern.findall(node.value))
    return +found


def _import_risks(name: str) -> set[str]:
    """What a program can do after importing `name`, which is a module or something inside one."""
    parts = name.split(".")
    found = {MODULES[key] for size in range(1, len(parts) + 1) if (key := ".".join(parts[:size])) in MODULES}
    found |= {CALLS[key] for key in (name, parts[-1]) if key in CALLS}
    if parts[0] == "taskfy":
        paths = {"/".join(parts[:size]) + ending for size in range(2, len(parts) + 1) for ending in (".py", "/__init__.py")}
        found |= {f"usa uma parte que {why}" for rule, why in SENSITIVE.items() if any(fnmatch(path, rule) for path in paths)}
    return found


def _call_risk(node: ast.Call) -> str:
    called = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
    if called == "getattr" and len(node.args) > 1:
        wanted = node.args[1]
        if not isinstance(wanted, ast.Constant):
            return BY_NAME
        return next((why for key, why in CALLS.items() if key.rpartition(".")[2] == wanted.value), "")
    if called == "open":
        # The mode comes second in open(path, mode) and first in path.open(mode).
        place = 1 if isinstance(node.func, ast.Name) else 0
        mode = next((item.value for item in node.keywords if item.arg == "mode"), None)
        mode = mode or (node.args[place] if len(node.args) > place else None)
        if mode is None:
            return ""
        if not isinstance(mode, ast.Constant) or set(str(mode.value)) & set("wax+"):
            return WRITING
    return ""
