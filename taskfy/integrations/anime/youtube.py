"""Lists of episodes from the public feeds of YouTube. The videos play on YouTube itself."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import quote
from xml.etree import ElementTree

from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs import client

FEED = "https://www.youtube.com/feeds/videos.xml"
FEED_LIMIT = 15  # a feed never has more videos than this
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
NUMBERED = re.compile(r"^(.*?)[\s|:–-]*\b(?:EP|EPIS[ÓO]DIO|EPISODE)\b[\s.#:]*(\d{1,4})\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Video:
    id: str
    title: str

    @property
    def series(self) -> str:
        match = NUMBERED.match(self.title)
        return match.group(1).strip().casefold() if match else ""

    @property
    def number(self) -> int:
        match = NUMBERED.match(self.title)
        return int(match.group(2)) if match else 0


def playlist(playlist_id: str) -> tuple[str, list[Video]]:
    """Title and episodes of a playlist.

    The feed has only the first videos of the playlist. When it is full, the recent videos of the
    channel that belong to the same series are added, so weekly series keep growing.
    """
    title, channel_id, videos = _read(f"{FEED}?playlist_id={quote(playlist_id)}")
    names = {video.series for video in videos}
    if len(videos) >= FEED_LIMIT and channel_id and len(names) == 1 and "" not in names:
        try:
            recent = _read(f"{FEED}?channel_id={quote(channel_id)}")[2]
        except ValidationError:
            recent = []
        known = {video.id for video in videos}
        videos += [video for video in recent if video.series in names and video.id not in known]
    return title, videos


def channel(channel_id: str) -> tuple[str, list[Video]]:
    title, _channel, videos = _read(f"{FEED}?channel_id={quote(channel_id)}")
    return title, videos[::-1]  # the newest comes first in the feed


def video(video_id: str) -> tuple[str, list[Video]]:
    address = quote(f"https://www.youtube.com/watch?v={video_id}", safe="")
    data, _url = client.get(f"https://www.youtube.com/oembed?format=json&url={address}")
    try:
        title = str(json.loads(data)["title"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ValidationError("O YouTube não informou o nome deste vídeo.") from exc
    return title, [Video(video_id, title)]


def _read(url: str) -> tuple[str, str, list[Video]]:
    data, _url = client.get(url)
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as exc:
        raise ValidationError("O YouTube não entregou a lista de vídeos. Tente de novo mais tarde.") from exc
    videos = [
        Video(entry.findtext(f"{YT}videoId", ""), " ".join(entry.findtext(f"{ATOM}title", "").split()))
        for entry in root.findall(f"{ATOM}entry")
    ]
    channel_id = root.findtext(f"{YT}channelId", "")
    if channel_id and not channel_id.startswith("UC"):
        channel_id = f"UC{channel_id}"
    return root.findtext(f"{ATOM}title", ""), channel_id, [item for item in videos if item.id]
