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
    "taskfy/ui/control_remote.py": "mexe no controle do computador",
    "taskfy/integrations/system/control.py": "mexe no controle do computador",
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
}
TEXTS = (
    (re.compile(r"\b(delete\s+from|drop\s+table|truncate)\b", re.I), "apaga registros do banco de dados"),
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
            names = [node.module or ""]
        else:
            names = []
        for name in names:
            if reason := MODULES.get(name.split(".")[0]):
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
