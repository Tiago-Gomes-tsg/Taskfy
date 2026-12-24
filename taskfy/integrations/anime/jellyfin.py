"""The user's own Jellyfin server."""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import quote

from taskfy import __version__
from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs import client

MAX_TITLES = 500


@dataclass(frozen=True, slots=True)
class Session:
    server: str
    user_id: str
    token: str


@dataclass(frozen=True, slots=True)
class Title:
    id: str
    name: str
    is_movie: bool


@dataclass(frozen=True, slots=True)
class Episode:
    id: str
    title: str


def sign_in(server: str, username: str, password: str, device_id: str) -> Session:
    body = json.dumps({"Username": username, "Pw": password}).encode()
    answer = _call(f"{server}/Users/AuthenticateByName", _header(device_id), body)
    try:
        return Session(server, str(answer["User"]["Id"]), str(answer["AccessToken"]))
    except (KeyError, TypeError) as exc:
        raise ValidationError("Este endereço não respondeu como um servidor Jellyfin.") from exc


def titles(session: Session, device_id: str) -> list[Title]:
    answer = _call(
        f"{session.server}/Items?userId={quote(session.user_id)}&includeItemTypes=Series,Movie"
        f"&recursive=true&sortBy=SortName&limit={MAX_TITLES}",
        _header(device_id, session.token),
    )
    return [Title(str(item["Id"]), str(item["Name"]), item.get("Type") == "Movie") for item in _items(answer)]


def episodes(session: Session, series_id: str, device_id: str) -> list[Episode]:
    answer = _call(
        f"{session.server}/Shows/{quote(series_id)}/Episodes?userId={quote(session.user_id)}",
        _header(device_id, session.token),
    )
    found = []
    for item in _items(answer):
        season, number = item.get("ParentIndexNumber"), item.get("IndexNumber")
        place = f"T{season} E{number} · " if season is not None and number is not None else ""
        found.append(Episode(str(item["Id"]), f"{place}{item['Name']}"))
    return found


def stream_url(session: Session, item_id: str) -> str:
    return f"{session.server}/Videos/{quote(item_id)}/stream?static=true&ApiKey={quote(session.token)}"


def cover_url(server: str, item_id: str) -> str:
    return f"{server}/Items/{quote(item_id)}/Images/Primary?fillWidth=240"


def _header(device_id: str, token: str = "") -> str:
    header = f'MediaBrowser Client="Taskfy", Device="PC", DeviceId="{device_id}", Version="{__version__}"'
    return f'{header}, Token="{token}"' if token else header


def _call(url: str, authorization: str, body: bytes | None = None) -> dict:
    try:
        answer = json.loads(client.get(url, authorization=authorization, body=body)[0])
    except ValueError as exc:
        raise ValidationError("Este endereço não respondeu como um servidor Jellyfin.") from exc
    if not isinstance(answer, dict):
        raise ValidationError("Este endereço não respondeu como um servidor Jellyfin.")
    return answer


def _items(answer: dict) -> list[dict]:
    return [item for item in answer.get("Items") or [] if item.get("Id") and item.get("Name")]
