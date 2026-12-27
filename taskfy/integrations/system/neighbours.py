"""The other people who use this Windows, and whether they can open a folder. It only looks and changes nothing."""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import byref, c_void_p, wintypes
from pathlib import Path

from taskfy.integrations.system.full_access import _free, _own_sid, _text_of

logger = logging.getLogger(__name__)
_PROFILES = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
_PEOPLE = ("S-1-5-21-", "S-1-12-1-")  # Accounts of this computer or of a domain, and of Microsoft Entra.
# Everyone, who is signed in, who is in front of the computer, and the group Users.
_ALL = {"S-1-1-0", "S-1-5-11", "S-1-5-4", "S-1-5-32-545"}
_READ = 0x80000000 | 0x10000000 | 0x1  # Everything, reading, or reading the content.
_ALLOWS = (0, 9)


def others() -> set[str]:
    """Who else already signed in to this Windows."""
    if sys.platform != "win32":
        return set()
    import winreg

    found = set()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _PROFILES, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                sid = winreg.EnumKey(root, index)
                if not sid.startswith(_PEOPLE) or sid.endswith(".bak"):
                    continue
                with winreg.OpenKey(root, sid) as one:
                    place = winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(one, "ProfileImagePath")[0])
                if Path(place).exists():  # Windows may still list an account that was deleted.
                    found.add(sid)
    except OSError:
        logger.info("A lista de usuários do Windows não pôde ser lida", exc_info=True)
    return found - {_own_sid()}


def readers(folder: Path) -> set[str] | None:
    """Who may read what is in a folder, or None when Windows does not tell. A disk without permissions is for everyone."""
    advapi32 = ctypes.WinDLL("advapi32")
    advapi32.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, *[ctypes.POINTER(c_void_p)] * 5
    ]  # fmt: skip
    advapi32.GetAce.argtypes = [c_void_p, wintypes.DWORD, ctypes.POINTER(c_void_p)]
    rules, whole = c_void_p(), c_void_p()
    if advapi32.GetNamedSecurityInfoW(str(folder), 1, 4, None, None, byref(rules), None, byref(whole)):
        return None
    try:
        if not rules:
            return {"S-1-1-0"}
        found = set()
        for index in range(ctypes.c_ushort.from_address(rules.value + 4).value):
            rule = c_void_p()
            if not advapi32.GetAce(rules, index, byref(rule)):
                continue
            # A rule only for what is inside also counts: that is where the files are.
            if ctypes.c_ubyte.from_address(rule.value).value in _ALLOWS and (
                ctypes.c_uint32.from_address(rule.value + 4).value & _READ
            ):
                found.add(_text_of(c_void_p(rule.value + 8)))
        return found
    finally:
        _free(whole)


def open_to_others(folder: Path) -> bool:
    """False too when nobody else uses this computer. A folder that will still be made gets the rules of the one above."""
    people = others()
    if not people:
        return False
    folder = folder.expanduser().resolve()
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    found = readers(folder)
    return bool(found and found & (_ALL | people))
