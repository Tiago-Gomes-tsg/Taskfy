"""What Steam keeps on this computer: installed games, time played and covers. Nothing here writes to its files."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from taskfy import __version__
from taskfy.core.errors import TaskfyError, ValidationError

TOKEN = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])')
FIRST_ACCOUNT = 76561197960265728  # What separates the long account number from the one in the folder names.
INSTALLED = 4  # Bit of StateFlags.
COMMON_FILES = 228980  # Libraries shared by the games.
WALLPAPER_ENGINE = 431960  # It has its own page.
OWNED_GAMES = (
    "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
    "?steamid={}&include_appinfo=1&include_played_free_games=1"
)


@dataclass(frozen=True, slots=True)
class Game:
    id: int
    name: str
    installed: bool = True
    size: int = 0
    last_played: int = 0
    minutes: int = 0


def parse(text: str) -> dict:
    """Read Valve's text format. The names come in lower case, because Steam varies them."""
    root: dict = {}
    stack, name = [root], None
    for match in TOKEN.finditer(text):
        if match[2] == "{":
            child: dict = {}
            stack[-1][name or ""] = child
            stack.append(child)
            name = None
        elif match[2] == "}":
            if len(stack) > 1:
                stack.pop()
            name = None
        elif name is None:
            name = match[1].lower()
        else:
            stack[-1][name] = re.sub(r"\\(.)", r"\1", match[1])
            name = None
    return root


def _read(path: Path) -> dict:
    try:
        return parse(path.read_text("utf-8", errors="replace"))
    except OSError:
        return {}


def _group(data: dict, *names: str) -> dict:
    for name in names:
        data = data.get(name) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def _number(value: object) -> int:
    try:
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return 0


def find_steam() -> Path | None:
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            folder = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except OSError:
        return None
    # Windows gives it in lower case, but Wallpaper Engine keeps the settings of each wallpaper by the exact path.
    return folder.resolve() if folder.is_dir() else None


def libraries(steam: Path) -> list[Path]:
    """The `steamapps` folder of each disk that has games."""
    listed = _group(_read(steam / "steamapps" / "libraryfolders.vdf"), "libraryfolders")
    folders = [steam, *(Path(item["path"]) for item in listed.values() if isinstance(item, dict) and item.get("path"))]
    found: dict[str, Path] = {}
    for folder in folders:
        if (apps := folder / "steamapps").is_dir():
            found.setdefault(os.path.normcase(apps.resolve()), apps.resolve())
    return list(found.values())


def account(steam: Path) -> str:
    """The long number of the account that used Steam last, or an empty text."""
    users = _group(_read(steam / "config" / "loginusers.vdf"), "users")
    recent = [number for number, data in users.items() if isinstance(data, dict) and data.get("mostrecent") == "1"]
    return next((number for number in (recent or users) if number.isdigit()), "")


def _played(steam: Path) -> dict:
    number = account(steam)
    if not number:
        return {}
    path = steam / "userdata" / str(int(number) - FIRST_ACCOUNT) / "config" / "localconfig.vdf"
    return _group(_read(path), "userlocalconfigstore", "software", "valve", "steam", "apps")


def installed_games(steam: Path) -> list[Game]:
    played, games = _played(steam), {}
    for folder in libraries(steam):
        for path in folder.glob("appmanifest_*.acf"):
            data = _group(_read(path), "appstate")
            number = _number(data.get("appid"))
            if not number or number in (COMMON_FILES, WALLPAPER_ENGINE) or not _number(data.get("stateflags")) & INSTALLED:
                continue
            history = _group(played, str(number))
            games[number] = Game(
                number,
                data.get("name") or f"Jogo {number}",
                True,
                _number(data.get("sizeondisk")),
                max(_number(data.get("lastplayed")), _number(history.get("lastplayed"))),
                _number(history.get("playtime")),
            )
    return list(games.values())


def cover(steam: Path, number: int) -> Path | None:
    """The upright cover that Steam already downloaded, or the wide one."""
    folder = steam / "appcache" / "librarycache" / str(int(number))
    for name in ("library_600x900*.jpg", "library_capsule*.jpg", "header*.jpg", "library_header*.jpg"):
        if found := next(iter(sorted(folder.rglob(name))), None):
            return found
    return None


def owned_games(key: str, steam_id: str) -> list[Game]:
    """The whole library, from Steam's site. The key goes in a header, so it does not stay in addresses."""
    request = urllib.request.Request(
        OWNED_GAMES.format(int(steam_id)), headers={"x-webapi-key": key, "User-Agent": f"Taskfy/{__version__}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            data = json.loads(answer.read(20_000_000))
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403):
            raise ValidationError("A Steam não aceitou esta chave. Confira se copiou a chave inteira.") from exc
        raise ValidationError(f"A Steam respondeu com um erro ({exc.code}). Tente de novo mais tarde.") from exc
    except (OSError, ValueError) as exc:
        raise ValidationError("Não foi possível falar com a Steam. Confira a internet.") from exc
    return [
        Game(
            _number(item.get("appid")),
            str(item.get("name") or f"Jogo {item.get('appid')}"),
            False,
            0,
            _number(item.get("rtime_last_played")),
            _number(item.get("playtime_forever")),
        )
        for item in (data.get("response") or {}).get("games") or []
        if _number(item.get("appid")) not in (0, WALLPAPER_ENGINE)
    ]


def ask_steam(command: str, number: int) -> None:
    """Hand a request to the Steam program, which asks about whatever it needs to."""
    if command not in ("rungameid", "install", "store"):
        raise ValidationError("A Steam não conhece esta ação.")
    try:
        os.startfile(f"steam://{command}/{int(number)}")  # type: ignore[attr-defined]
    except (OSError, AttributeError) as exc:
        raise TaskfyError("Não foi possível abrir a Steam.") from exc
