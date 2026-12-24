"""Opening Taskfy together with Windows, straight to the tray. Windows keeps it in the user's own `Run` key."""

from __future__ import annotations

import contextlib
import logging
import sys

FLAG = "--bandeja"
NAME = "Taskfy"
_PLACE = r"Software\Microsoft\Windows\CurrentVersion\Run"
logger = logging.getLogger(__name__)


def possible() -> bool:
    """Only the installed program: from the source there is no single file for Windows to open."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def command() -> str:
    return f'"{sys.executable}" {FLAG}'


def set_on(on: bool) -> bool:
    """Write the program that is open now, so a new version takes the place of the old one."""
    if not possible():
        return False
    import winreg

    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _PLACE, 0, winreg.KEY_SET_VALUE) as folder:
            if on:
                winreg.SetValueEx(folder, NAME, 0, winreg.REG_SZ, command())
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(folder, NAME)
    except OSError:
        logger.warning("O Windows não deixou mudar a abertura do Taskfy.", exc_info=True)
        return False
    return True
