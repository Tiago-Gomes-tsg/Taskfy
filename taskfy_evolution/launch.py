"""Opens Taskfy: the installed program or the improved version, going back when the new one does not work."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from taskfy_evolution import runtime
from taskfy_evolution.store import Store, add_event, find, roll_back

CHECK = "--check-version"
AFTER = "--after"
TOOLS = "--agent-tools"
MAX_STARTS = 2  # Times a new version may open without staying open, before Taskfy goes back.


def versions_dir(folder: Path) -> Path:
    return folder / "versoes"


def choose(store: Store, *, counting: bool) -> Path | None:
    """The folder of the version to open, or None for the installed program."""
    state = store.read()
    if not state["active"]:
        return None
    version = find(state["versions"], state["active"])
    folder = versions_dir(store.path.parent) / state["active"]
    if not version or version["runtime"] != runtime.runtime_id():
        return None  # A newer program was installed. The engine offers to bring the improvements to it.
    if not (folder / "taskfy" / "__init__.py").is_file():
        store.update(lambda s: roll_back(s, "Os arquivos da versão nova sumiram. O Taskfy voltou para a anterior."))
        return choose(store, counting=counting)
    if counting and state["trial"]:
        if state["trial"]["starts"] >= MAX_STARTS:
            store.update(
                lambda s: roll_back(s, "A versão nova fechou sozinha duas vezes. O Taskfy voltou para a anterior.")
            )
            return choose(store, counting=counting)
        store.update(lambda s: s["trial"].update(starts=s["trial"]["starts"] + 1))
    return folder


def _closed_well(state: dict) -> None:
    if state["trial"]:
        state["trial"]["starts"] = 0


def confirm(store: Store) -> bool:
    """The version stayed open: it is no longer on trial. Returns whether it was."""

    def change(state: dict) -> bool:
        if not state["trial"]:
            return False
        state["trial"] = None
        add_event(state, "ok", "A versão nova abriu e funcionou.")
        return True

    return bool(store.read()["trial"]) and store.update(change)


def open_again(after: int, *more: str) -> None:
    """Start Taskfy again. The new one waits for the process `after` to end."""
    subprocess.Popen(
        [*runtime.own_command(), AFTER, str(after), *more],
        env=runtime.user_env(),
        cwd=Path.home() if runtime.FROZEN else runtime.ROOT,
        close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


def _wait_for(pid: int, seconds: float = 30) -> None:
    import psutil

    try:
        psutil.Process(pid).wait(timeout=seconds)
    except psutil.Error:
        time.sleep(0.2)


def main() -> int:
    arguments = sys.argv[1:]
    if CHECK in arguments:
        from taskfy_evolution.check import main as check

        return check(*arguments[arguments.index(CHECK) + 1 :][:2])
    if AFTER in arguments:
        position = arguments.index(AFTER)
        _wait_for(int(arguments[position + 1]))
        del sys.argv[position + 1 : position + 3]
    window = TOOLS not in arguments
    store = Store(runtime.evolution_dir())
    folder = choose(store, counting=window)
    if folder:
        sys.path.insert(0, str(folder))
    on_trial = window and folder is not None and bool(store.read()["trial"])
    try:
        from taskfy.app.main import main as open_taskfy

        code = open_taskfy()
    except Exception as error:
        if not on_trial:
            raise
        logging.getLogger("taskfy").exception("A versão nova não abriu")
        code, reason = 1, type(error).__name__
    else:
        reason = f"código {code}"
    if on_trial and store.read()["trial"]:
        if code:
            text = f"A versão nova não abriu ({reason}). O Taskfy voltou para a anterior."
            store.update(lambda state: roll_back(state, text))
            open_again(os.getpid())
        else:
            store.update(_closed_well)
    return code

