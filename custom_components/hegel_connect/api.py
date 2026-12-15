"""Client for the local API of Hegel streaming amplifiers (H150, H200, H400, H600).

This module has no Home Assistant dependencies so it can later move to its own
package on PyPI. It talks to the same HTTP API the amplifier's built-in web app
uses:

* ``GET  /api/getData?path=...``   read a value
* ``GET  /api/getRows?path=...``   read a list (inputs, radio favorites, ...)
* ``POST /api/setData``            write a value or trigger an action
* ``POST /api/event/modifyQueue``  subscribe to paths, returns a queue id
* ``GET  /api/event/pollQueue``    long-poll: returns as soon as something changes
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
import ipaddress
import json
import logging
import math
import re
from typing import Any, Literal, NoReturn
import unicodedata
from urllib.parse import quote, quote_plus

import aiohttp

from .places import AIRABLE_PLACES

_LOGGER = logging.getLogger(__name__)

PATH_POWER = "powermanager:target"
PATH_GO_ONLINE = "powermanager:goOnline"
PATH_GO_STANDBY = "powermanager:goNetworkStandby"
PATH_VOLUME = "player:volume"
PATH_MUTE = "settings:/mediaPlayer/mute"
PATH_SOURCE = "hegel:activePhysicalSource"
PATH_SOURCES = "hegel:listPhysicalSources"
PATH_VOLUME_TYPE = "settings:/hegel/volumeType"
PATH_PLAYER = "player:player/data"
# Position in ms. Not subscribed (changes several times a second); read after player events.
PATH_PLAY_TIME = "player:player/data/playTime"
PATH_PLAY_MODE = "player:player/data/playMode"
PATH_CONTROL = "player:player/control"
# Resume a paused Spotify Connect session. A bare "play" control breaks it
# ("Directory is empty"); this is the "Resume Playback" action of the Spotify UI.
PATH_SPOTIFY_RESUME = "spotify:/ui/resume"
PATH_PRODUCT_NAME = "settings:/system/productName"
PATH_DEVICE_NAME = "settings:/deviceName"
PATH_MEMBER = "systemmanager:systemMember"
PATH_FIRMWARE = "settings:/version"
# The streamer's own auto-standby: seconds without activity (0 = off) and the values the amplifier offers.
PATH_MAX_IDLE_TIME = "settings:/system/maxIdleTime"
PATH_MAX_IDLE_TIME_VALUES = "settings:/system/maxIdleTimeValues"
PATH_AIRABLE_ROOT = "airable:"
PATH_PLAY_HISTORY = "ui:/playHistory"
PATH_MEDIA_SERVERS = "ui:/upnp"
PATH_USB = "musiclibrary:/usbFolder"

EVENT_PATHS: tuple[str, ...] = (
    PATH_POWER,
    PATH_VOLUME,
    PATH_MUTE,
    PATH_SOURCE,
    PATH_VOLUME_TYPE,
    PATH_PLAYER,
    PATH_PLAY_MODE,
    # Auto standby: seen on an H150, a change from another app comes as an event at once.
    PATH_MAX_IDLE_TIME,
)

# Play modes as the amplifier names them (shuffle x repeat).
PLAY_MODES: dict[tuple[bool, str], str] = {
    (False, "off"): "normal",
    (True, "off"): "shuffle",
    (False, "one"): "repeatOne",
    (True, "one"): "shuffleRepeatOne",
    (False, "all"): "repeatAll",
    (True, "all"): "shuffleRepeatAll",
}


def play_mode_parts(mode: str | None) -> tuple[bool, str]:
    """(shuffle, repeat) of a play mode; repeat is "off", "one" or "all"."""
    for parts, name in PLAY_MODES.items():
        if name == mode:
            return parts
    return False, "off"


# Codec names (shortCodec, codec). For a bare mime type only the first, unambiguous ones count: an
# "audio/mp4" or "m4a" file can be ALAC, and the format is never guessed from the bitrate.
LOSSY_MIME_TAGS = ("mp3", "mpeg", "aac", "ogg", "vorbis", "opus", "wma")
LOSSY_CODECS = (*LOSSY_MIME_TAGS, "mp4a", "m4a", "he-aac", "aac+", "ac3", "eac3", "dts")
LOSSLESS_CODECS = ("flac", "alac", "wav", "pcm", "aiff", "lpcm", "mqa", "ape", "wv", "wavpack", "tta", "dxd")
# DSD rates in Hz and their usual names.
DSD_RATES = {2822400: "DSD64", 5644800: "DSD128", 11289600: "DSD256", 22579200: "DSD512"}

POWER_ONLINE = "online"
POWER_STANDBY = "networkStandby"
NETWORK_SOURCE_NAME = "Network"

# Answers are read in chunks and refused above this size (the whole recorded test session is 48 KB).
READ_CHUNK = 65536
MAX_RESPONSE = 8 * 1024 * 1024


class HegelError(Exception):
    """Generic error returned by the amplifier."""


class HegelConnectionError(HegelError):
    """The amplifier could not be reached."""


class HegelQueueLost(HegelError):
    """The event queue no longer exists on the amplifier (e.g. after a reboot)."""


def _finite_float(text: str) -> float:
    """json.loads hook: a number like 1e999 becomes inf, which later breaks round() and int()."""
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


# An integer has at most 19 digits (a signed 64-bit value); more than that only comes from a broken answer.
MAX_INT_DIGITS = 19


def _bounded_int(text: str) -> int:
    """json.loads hook: a huge integer parses fine, but dividing it later raises OverflowError."""
    if len(text.lstrip("-")) > MAX_INT_DIGITS:
        raise ValueError("integer too large")
    return int(text)


def _reject_constant(name: str) -> NoReturn:
    """json.loads hook for NaN, Infinity and -Infinity, which are not valid JSON anyway."""
    raise ValueError(f"non-finite constant {name}")


def unwrap(value: Any) -> Any:
    """Turn a typed API value into a plain Python value.

    ``{"type": "i32_", "i32_": 5}`` -> ``5``; ``{"type": "bool_", "bool_": True}``
    -> ``True``; ``{"type": "powerTarget", "powerTarget": {...}}`` -> ``{...}``.
    Values without a type marker (player data) are returned unchanged.
    """
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str) and kind in value:
            return value[kind]
    return value


@dataclass(slots=True)
class HegelSource:
    """A physical input of the amplifier."""

    index: int
    name: str


# Title an H150 reports while a podcast episode plays, and the Cast receiver that plays a Cast message.
PLACEHOLDER_TITLE = "Title Placeholder"
CAST_RECEIVER = "Default Media Receiver"
CAST_TITLE = "Google Cast"
TRACK_TITLES_KEPT = 100
# Radio favorites are read this many at a time, up to FAVORITES_LIMIT.
FAVORITES_PAGE = 50
FAVORITES_LIMIT = 200


# Signs of UTF-8 read as Latin-1 or Windows-1252 ("é" arrives as "Ã©", "°" as "Â°"). Only a quick filter:
# fix_mojibake changes nothing unless the text turns back into valid UTF-8 ("pâté" stays "pâté").
_MOJIBAKE_SIGNS = ("\u00c3", "\u00c2", "\u00e2")


def fix_mojibake(text: str) -> str:
    """Repair UTF-8 that a radio stream sent as Latin-1 or Windows-1252 ("CafÃ©" becomes "Café").

    Reported for internet radio on an H150 by a listening-log app (not in our own recording). Only text
    with such signs is touched, and only when it turns back into valid UTF-8; anything else stays as it is
    ("São Paulo" cannot be decoded that way, so it is left alone).
    """
    for _ in range(2):  # twice: some streams encode the text twice
        if not any(sign in text for sign in _MOJIBAKE_SIGNS):
            break
        for codec in ("cp1252", "latin-1"):
            try:
                fixed = text.encode(codec).decode("utf-8")
            except UnicodeError:
                continue
            break
        else:
            break
        text = fixed
    return text


def _is_dsd(codec: str) -> bool:
    return "dsd" in codec or "dsf" in codec or "dff" in codec


def remember_title(titles: dict[str, str], keys: list[str], title: Any) -> None:
    """Keep the real title of a track under its id and path (the oldest go first).

    Also for a station's name under its track path (``station_titles``): ``remember_title(names, [path], name)``.
    """
    if not isinstance(title, str) or not title or title.startswith(PLACEHOLDER_TITLE):
        return
    for key in keys:
        titles.pop(key, None)
        titles[key] = title
    while len(titles) > TRACK_TITLES_KEPT:
        titles.pop(next(iter(titles)))


def _is_int(value: Any) -> bool:
    """An int that is no bool (in Python True is also an int)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _positive(value: Any) -> int | float | None:
    """A number above zero, else None (a bool or a text is no number)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return value


def _dig(data: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


_SPOTIFY_ID = re.compile(r"(?P<id>[0-9A-Za-z]{22})")
_SPOTIFY_URI = re.compile(r"spotify:(?P<kind>track|album|artist|playlist):(?P<id>[0-9A-Za-z]{22})")
_SPOTIFY_URL = re.compile(
    r"https://open\.spotify\.com/(?:intl-[a-z]+/)?(?P<kind>track|album|artist|playlist)/(?P<id>[0-9A-Za-z]{22})(?:[?#].*)?"
)


@dataclass(slots=True)
class PlayerData:
    """What the streamer is doing (parsed from ``player:player/data``)."""

    raw: dict[str, Any] = field(default_factory=dict)
    # The real title when the amplifier reports a placeholder (a podcast episode), see HegelState.track_titles.
    known_title: str | None = None
    # The station's name when the report has none (see HegelState.station_titles).
    known_station: str | None = None

    @property
    def track_keys(self) -> list[str]:
        """The id and the path of the track, to look up its real title."""
        keys = (_dig(self.raw, "trackRoles", "id"), _dig(self.raw, "trackRoles", "path"))
        return [str(key) for key in keys if key]

    @property
    def has_placeholder_title(self) -> bool:
        """An H150 reports a podcast episode as "Title Placeholder Episode ID: <number>"."""
        title = _dig(self.raw, "trackRoles", "title")
        return isinstance(title, str) and title.startswith(PLACEHOLDER_TITLE)

    @property
    def is_cast_receiver(self) -> bool:
        """Google Cast plays through Cast's own receiver: a message (text-to-speech) or cast music.

        Seen on an H150: service "Casting Default Media Receiver", title "Google Cast" (either is enough, since
        a first report can come without the metadata). Whether it is a message or a song: is_cast_message.
        """
        return CAST_RECEIVER in str(self._meta.get("serviceName") or "") or (
            _dig(self.raw, "trackRoles", "title") == CAST_TITLE
        )

    @property
    def is_cast_message(self) -> bool:
        """Cast's receiver with no song: text-to-speech, or a link without a title and an artist.

        Music cast with its details (seen on an H150: a title, an artist and an album) is a song.
        """
        return self.is_cast_receiver and (self.title in (None, CAST_TITLE) or not self.artist)

    @property
    def track_path(self) -> str | None:
        """Path of the track itself (for a station played from a list, the path of the station)."""
        path = _dig(self.raw, "trackRoles", "path")
        return path if isinstance(path, str) and path else None

    @property
    def service_id(self) -> str | None:
        """The service's own id ("spotify", "airableRadios"), steadier than its shown name."""
        value = self._meta.get("serviceID")
        return value if isinstance(value, str) and value else None

    @property
    def slogan(self) -> str | None:
        """A radio station's slogan, as the amplifier reports it."""
        value = self._radio_text(self._meta.get("slogan"))  # repaired like the title it is compared with
        return value.strip() if value and value.strip() else None

    @property
    def channels(self) -> int | None:
        """Number of audio channels (2 for stereo), when the amplifier reports it."""
        value = self._resource.get("nrAudioChannels")
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    @property
    def media_path(self) -> str | None:
        """Path of what plays (for a radio station the path that starts it again, seen on an H150)."""
        path = _dig(self.raw, "mediaRoles", "path")
        return path if isinstance(path, str) and path else None

    @property
    def state(self) -> str | None:
        """playing, paused, stopped, transitioning or buffering."""
        return self.raw.get("state")

    @property
    def _meta(self) -> dict[str, Any]:
        return (
            _dig(self.raw, "trackRoles", "mediaData", "metaData")
            or _dig(self.raw, "mediaRoles", "mediaData", "metaData")
            or {}
        )

    def _radio_text(self, value: Any) -> str | None:
        """A text field: radio text with broken accents repaired (see fix_mojibake), other services as sent."""
        if not isinstance(value, str) or not value:
            return None
        return fix_mojibake(value) if self.is_radio else value

    @property
    def title(self) -> str | None:
        if self.has_placeholder_title:
            return self.known_title  # None until the real title is known: better than the placeholder
        title = _dig(self.raw, "trackRoles", "title") or _dig(self.raw, "mediaRoles", "title") or None
        return self._radio_text(title)

    @property
    def artist(self) -> str | None:
        return self._radio_text(self._meta.get("artist") or None)

    @property
    def album(self) -> str | None:
        return self._radio_text(self._meta.get("album") or None)

    @property
    def service(self) -> str | None:
        return self._meta.get("serviceName") or None

    @property
    def playback_source(self) -> str | None:
        """What the track plays from: a playlist or album (e.g. "New Dance 2026")."""
        value = self._meta.get("playbackSource")
        return value if isinstance(value, str) and value else None

    @property
    def media_id(self) -> str | None:
        """Id of what is playing (e.g. a radio station); matches the id of a favorites row."""
        media_id = _dig(self.raw, "mediaRoles", "id")
        return str(media_id) if media_id else None

    def _spotify_uri(self, kind: str, key: str) -> str | None:
        """``spotify:<kind>:<id>`` from the metadata, only while Spotify plays.

        The amplifier reports the id as a URI already (``spotify:track:...``); a bare id of 22
        characters or an open.spotify.com link is turned into the same URI.
        """
        if str(self._meta.get("serviceID") or "").lower() != "spotify":
            return None
        value = self._meta.get(key)
        if not isinstance(value, str):
            return None
        value = value.strip()
        match = _SPOTIFY_ID.fullmatch(value) or _SPOTIFY_URI.fullmatch(value) or _SPOTIFY_URL.fullmatch(value)
        if match is None:
            return None
        found_kind, found_id = (match.groupdict().get("kind") or kind), match.group("id")
        return f"spotify:{kind}:{found_id}" if found_kind == kind else None

    @property
    def spotify_track_uri(self) -> str | None:
        return self._spotify_uri("track", "trackId")

    @property
    def spotify_album_uri(self) -> str | None:
        return self._spotify_uri("album", "albumId")

    @property
    def spotify_artist_uri(self) -> str | None:
        return self._spotify_uri("artist", "artistId")

    @property
    def spotify_playlist_uri(self) -> str | None:
        """The playlist the track plays from (not set when it plays from an album or an artist)."""
        return self._spotify_uri("playlist", "playbackSourceId")

    @property
    def is_radio(self) -> bool:
        """Internet radio; a podcast is never radio, also when its stream says it is a station."""
        return bool(self._meta.get("radioStation")) and not self.is_podcast

    @property
    def is_podcast(self) -> bool:
        """A podcast episode: airable's podcasts (an H150 reports the episode with a placeholder title) or a
        Spotify episode (``spotify:episode:``, reported by a listening-log app; not in our own recording)."""
        names = f"{self._meta.get('serviceID') or ''} {self._meta.get('serviceName') or ''}".casefold()
        track_id = self._meta.get("trackId")
        return (
            self.has_placeholder_title
            or "podcast" in names
            or (isinstance(track_id, str) and track_id.startswith("spotify:episode:"))
        )

    @property
    def content_type(self) -> str:
        """What plays: "podcast", "radio" or "music" (a podcast is never counted as radio).

        "music" is also the answer when nothing or a Cast message plays: ask is_cast_message and state first.
        """
        if self.is_podcast:
            return "podcast"
        return "radio" if self.is_radio else "music"

    @property
    def station(self) -> str | None:
        """Name of the radio station; None when something else plays."""
        if not self.is_radio:
            return None
        return self.container_title or self._radio_text(self.known_station)

    @property
    def container_title(self) -> str | None:
        """Name of what plays as a whole (mediaRoles): the station, album, playlist or podcast list.

        Also there when a report does not yet say it is radio (seen on an H150 when a play queue went
        on from a NAS track to a station: the first report had only the station name as its title).
        """
        name = _dig(self.raw, "mediaRoles", "title")
        return self._radio_text(name) if isinstance(name, str) and name else None

    @property
    def image_url(self) -> str | None:
        for icon in (_dig(self.raw, "trackRoles", "icon"), _dig(self.raw, "mediaRoles", "icon")):
            if isinstance(icon, str) and icon.startswith(("http://", "https://")):
                return icon
        return None

    def play_mode_allowed(self, mode: str) -> bool:
        """Whether the current source allows a play mode (controls.playMode), e.g. "shuffle"."""
        controls = self.raw.get("controls")
        modes = controls.get("playMode") if isinstance(controls, dict) else None
        return mode == "normal" or (isinstance(modes, dict) and bool(modes.get(mode)))

    def control_allowed(self, name: str) -> bool:
        """Whether the current service allows a control (e.g. "next_", "previous").

        A missing flag means not allowed, like the amplifier's own web client:
        Spotify Connect only reports {"pause": true} and answers next/previous
        with "Control is not supported".
        """
        controls = self.raw.get("controls")
        return isinstance(controls, dict) and bool(controls.get(name))

    @property
    def _resource(self) -> dict[str, Any]:
        return _dig(self.raw, "trackRoles", "mediaData", "activeResource") or {}

    @property
    def duration(self) -> int | None:
        """Track length in seconds; None for radio and unknown."""
        ms = _dig(self.raw, "status", "duration")
        if not isinstance(ms, (int, float)) or ms <= 0:
            # A podcast episode played from its list reports its length here first (seen on an H150).
            resources = _dig(self.raw, "trackRoles", "mediaData", "resources")
            first = resources[0] if isinstance(resources, list) and resources else {}
            ms = self._resource.get("duration") or (first.get("duration") if isinstance(first, dict) else None)
        if isinstance(ms, bool) or not isinstance(ms, (int, float)) or ms <= 0:
            return None
        return round(ms / 1000)

    @property
    def short_codec(self) -> str | None:
        """Codec name only (e.g. "FLAC", or the AirPlay badge), for the codec sensor."""
        res = self._resource
        return res.get("shortCodec") or res.get("codec") or _dig(res, "quality", "airplayBadging") or None

    @property
    def sample_rate(self) -> float | None:
        """kHz."""
        rate = _positive(self._resource.get("sampleFrequency"))
        return rate / 1000 if rate is not None else None

    @property
    def bit_depth(self) -> int | None:
        bits = _positive(self._resource.get("bitsPerSample"))
        return int(bits) if bits is not None else None

    @property
    def bitrate(self) -> int | None:
        """kbit/s."""
        rate = _positive(self._resource.get("bitRate") or self._resource.get("nominalBitRate"))
        return round(rate / 1000) if rate is not None else None

    @property
    def quality(self) -> str | None:
        """hi_res, cd, lossless, lossy or dsd.

        The codec decides first: internet radio (MP3 16-bit/48 kHz) is lossy, not
        CD quality. Spotify reports no format, only whether it streams lossless.
        """
        res = self._resource
        if not res:
            return None
        spotify = _dig(res, "quality", "spotifyHifi")
        if spotify is not None and not res.get("shortCodec") and not res.get("codec"):
            return "lossless" if spotify else "lossy"
        # AirPlay (e.g. Apple Music) labels the stream itself, like the web client shows.
        badge = str(_dig(res, "quality", "airplayBadging") or "").lower()
        if "hi-res" in badge or "hires" in badge:
            return "hi_res"
        if "lossless" in badge:
            return "lossless"
        name = str(res.get("shortCodec") or res.get("codec") or "").lower()
        codec = name or str(res.get("mimeType") or "").lower()
        if _is_dsd(codec):
            return "dsd"
        if any(tag in codec for tag in (LOSSY_CODECS if name else LOSSY_MIME_TAGS)):
            return "lossy"
        if _dig(res, "quality", "qobuzHiRes"):
            return "hi_res"
        bits, rate = self.bit_depth, _positive(res.get("sampleFrequency")) or 0
        if any(tag in codec for tag in LOSSLESS_CODECS):
            if (bits and bits > 16) or rate > 48000:
                return "hi_res"
            if bits == 16:
                return "cd"
            return "lossless"
        return None

    @property
    def codec(self) -> str | None:
        """Display label with codec and format, e.g. "FLAC · 24-bit/96kHz" (audio_format attribute)."""
        resource = self._resource
        parts = []
        codec = resource.get("shortCodec")
        if _dig(resource, "quality", "spotifyHifi"):
            codec = "Lossless"
        elif _dig(resource, "quality", "airplayBadging"):
            codec = _dig(resource, "quality", "airplayBadging")
        rate = resource.get("sampleFrequency")
        rate = rate if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate > 0 else None
        if _is_dsd(str(resource.get("shortCodec") or resource.get("codec") or "").lower()):
            # "DSD64" says it all; "DSD · 1-bit/2822.4kHz" is how the rate would read otherwise.
            name = DSD_RATES.get(int(rate)) if rate else None
            label = str(codec) if codec and str(codec).upper() != "DSD" else None
            return " · ".join(part for part in (label, name or "DSD") if part)
        if codec:
            parts.append(str(codec))
        if rate:
            khz = float(rate) / 1000
            bits = resource.get("bitsPerSample")
            parts.append(f"{bits}-bit/{khz:g}kHz" if bits else f"{khz:g}kHz")
        return " · ".join(parts) or None


# Rows of a search the amplifier gives at most per request.
SEARCH_LIMIT = 20
# The search within a country runs next to the normal search (0.1 to 1.1 s on an H150); a search never waits
# longer for it than this, counted from its start.
COUNTRY_TIMEOUT = 3.0

# Player states in which something is really playing (or about to).
ACTIVE_STATES = ("playing", "paused", "buffering", "transitioning")


@dataclass(slots=True)
class HegelState:
    """Current state of the amplifier."""

    power: str | None = None
    volume: int | None = None
    muted: bool | None = None
    source_index: int | None = None
    volume_fixed: bool | None = None
    player: PlayerData = field(default_factory=PlayerData)
    # normal, shuffle, repeatOne, repeatAll, shuffleRepeatOne, shuffleRepeatAll
    play_mode: str | None = None
    # Last streaming service seen (player data can lose it while paused).
    last_service: str | None = None
    # Id and path of the radio station that played last; emptied when something else plays.
    last_radio_id: str | None = None
    last_radio_path: str | None = None
    # Playback position (seconds) and when it was read.
    position: int | None = None
    position_at: datetime | None = None
    # Real titles of tracks by id and path (shared with the client, which adds the tracks it starts).
    track_titles: dict[str, str] = field(default_factory=dict)
    # Station names by track path, for a station that plays from a list without its name (shared with the
    # client; the caller reads a missing name once, with get_raw on the track path).
    station_titles: dict[str, str] = field(default_factory=dict)
    # Auto standby in seconds, when the amplifier pushed it (None until a change comes).
    idle_time: int | None = None
    # How many auto-standby pushes this state has applied: a push of the same value as before (changed back
    # in the Hegel app) is still a new push.
    idle_time_updates: int = 0

    def set_play_time(self, value: Any) -> None:
        ms = unwrap(value)
        if not isinstance(ms, bool) and isinstance(ms, (int, float)) and ms >= 0 and self.player.duration:
            self.position = round(ms / 1000)
            self.position_at = datetime.now(UTC)
        else:
            self.position = None
            self.position_at = None

    @property
    def is_on(self) -> bool:
        return self.power == POWER_ONLINE

    def apply_event(self, path: str, value: Any) -> bool:
        """Apply a push event. Returns True if something we track changed."""
        if path == PATH_POWER:
            data = unwrap(value)
            target = data.get("target") if isinstance(data, dict) else None
            if target:
                self.power = target
            return True
        if path in (PATH_VOLUME, PATH_SOURCE, PATH_VOLUME_TYPE) and isinstance(unwrap(value), bool):
            return False
        if path == PATH_VOLUME:
            self.volume = int(unwrap(value))
            return True
        if path == PATH_MUTE:
            self.muted = bool(unwrap(value))
            return True
        if path == PATH_SOURCE:
            self.source_index = int(unwrap(value))
            return True
        if path == PATH_VOLUME_TYPE:
            self.volume_fixed = int(unwrap(value)) == 1
            return True
        if path == PATH_MAX_IDLE_TIME:
            seconds = unwrap(value)
            if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 0:
                return False
            self.idle_time = seconds
            self.idle_time_updates += 1
            return True
        if path == PATH_PLAY_MODE:
            mode = unwrap(value)
            self.play_mode = mode if isinstance(mode, str) else None
            return True
        if path == PATH_PLAYER:
            data = unwrap(value)
            if isinstance(data, dict) and "playLogicData" in data:
                data = data["playLogicData"]
            old = self.player
            self.player = player = PlayerData(data if isinstance(data, dict) else {})
            if player.has_placeholder_title:
                known = (self.track_titles[key] for key in player.track_keys if key in self.track_titles)
                player.known_title = next(known, None)
            elif player.title:
                remember_title(self.track_titles, player.track_keys, player.title)
            if player.track_path:
                player.known_station = self.station_titles.get(player.track_path)
            if (player.title, player.duration) != (old.title, old.duration):
                # Next track: start at 0 at once instead of showing the old track's
                # position until it is read again (the progress bar would run backwards).
                self.set_play_time(0)
            if player.is_cast_message:
                # A Cast message is no listening session: keep what played before it, so play can resume that.
                # Cast music (a title and an artist) is one, and counts like any other service.
                return True
            if player.service:
                self.last_service = player.service
            if player.state in ACTIVE_STATES and player.is_radio:
                self.last_radio_id, self.last_radio_path = player.media_id, player.media_path
            elif player.state in ("playing", "paused"):
                # Something else really plays. Not on "buffering": a first report often has no metadata yet.
                self.last_radio_id = self.last_radio_path = None
            return True
        return False


def play_request(track: dict[str, Any], parent: dict[str, Any] | None, index: int) -> dict[str, Any]:
    """The play command of the Hegel web client (player:player/control).

    Inside a playable folder (album, playlist, play history) the folder goes along
    as mediaRoles with type "itemInContainer", so the amplifier keeps playing the
    next items. Radio stations (audioBroadcast) are always played on their own.
    """
    media: dict[str, Any] = track
    kind: str | None = None
    if (
        parent
        and track.get("audioType") != "audioBroadcast"
        and parent.get("type") == "container"
        and parent.get("containerPlayable")
    ):
        media, kind = parent, "itemInContainer"
    return {"control": "play", "mediaRoles": media, "trackRoles": track, "type": kind, "index": index}


def _is_lone_track(item: Any) -> bool:
    """A "container" that is really one playable item: its own audio resources, nothing to open."""
    if not isinstance(item, dict) or item.get("containerPlayable"):
        return False
    resources = _dig(item, "mediaData", "resources")
    return isinstance(resources, list) and bool(resources)


async def _read_text(resp: aiohttp.ClientResponse) -> str:
    """The body as text, read in chunks so a runaway answer cannot fill the memory."""
    body = bytearray()
    async for chunk in resp.content.iter_chunked(READ_CHUNK):
        body += chunk
        if len(body) > MAX_RESPONSE:
            raise HegelError("response too large")
    try:
        return body.decode(resp.charset or "utf-8", errors="replace")
    except LookupError:  # a charset Python does not know
        return body.decode("utf-8", errors="replace")


def url_host(host: str) -> str:
    """Host as it goes into a URL: IPv6 addresses need square brackets."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    return f"[{host.replace('%', '%25')}]" if address.version == 6 else host


def _result_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows of a search result, without the filter rows (by location, language and genre)."""
    rows = data.get("rows")
    return [
        row
        for row in (rows if isinstance(rows, list) else [])
        if isinstance(row, dict) and row.get("path") and "/filter" not in str(row.get("id") or row["path"])
    ]


def _words(text: str) -> list[str]:
    """The words of a name, without capitals, accents and punctuation ("Café 100%" -> cafe, 100)."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"\w+", "".join(char for char in plain if not unicodedata.combining(char)))


def _own_country_first(
    rows: list[dict[str, Any]], own: list[dict[str, Any]], query: str, country: str
) -> list[dict[str, Any]]:
    """The stations of the own country that match the search first, then the rest in the amplifier's order.

    Within a country the amplifier also gives stations that hardly match (seen on an H150: "Classic FM" in the
    Netherlands starts with Beat FM). So only a station whose name is the search, and then those with it in
    their name (whole words, in that order: "NPO Radio 2" for "Radio 2", not "Radio 202"), go first. The
    others stay where the amplifier put them, or are left out.
    """
    wanted = _words(query)

    def rank(row: dict[str, Any]) -> int | None:
        words = _words(str(row["title"]))
        if "".join(words) == "".join(wanted):
            return 0
        size = len(wanted)
        return 1 if any(words[i : i + size] == wanted for i in range(len(words))) else None

    own = [{**row, "country": country} for row in own]
    first = [row for match in (0, 1) for row in own if wanted and rank(row) == match]
    mine = {str(row.get("id") or row["path"]): row for row in own}
    merged: dict[str, dict[str, Any]] = {}
    for row in [*first, *rows]:
        key = str(row.get("id") or row["path"])
        merged.setdefault(key, mine.get(key, row))
    return list(merged.values())


class HegelClient:
    """Async client for one amplifier."""

    def __init__(self, host: str, session: aiohttp.ClientSession, request_timeout: float = 10) -> None:
        self.host = host
        self.base_url = f"http://{url_host(host)}"
        self._session = session
        self._timeout = request_timeout
        self._client_timeout = aiohttp.ClientTimeout(total=request_timeout)
        # One search at a time: the amplifier gives every search its own form.
        self._search_lock = asyncio.Lock()
        self._search_forms: dict[str, str] = {}
        # Real titles of the tracks this client started (see HegelState.track_titles).
        self.track_titles: dict[str, str] = {}
        # Names of stations that played without one (see HegelState.station_titles).
        self.station_titles: dict[str, str] = {}

    def __repr__(self) -> str:
        return f"HegelClient({self.host!r})"

    # ---------------------------------------------------------------- basics

    async def _request(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        url = f"{self.base_url}/api/{endpoint}"
        try:
            async with self._session.request(
                method,
                url,
                params=params,
                json=payload,
                timeout=self._client_timeout if timeout is None else aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                text = await _read_text(resp)
                if resp.status >= 400:
                    if endpoint == "event/pollQueue":
                        raise HegelQueueLost(text[:200])
                    raise HegelError(f"{endpoint} {resp.status}: {text[:200]}")
        except (TimeoutError, aiohttp.ClientError) as err:
            # Without the address: the log line and the error shown to the user already say which amplifier.
            detail = str(err)
            raise HegelConnectionError(f"no answer ({type(err).__name__}{': ' + detail if detail else ''})") from err
        if not text:
            return None
        try:
            return json.loads(text, parse_float=_finite_float, parse_int=_bounded_int, parse_constant=_reject_constant)
        except ValueError as err:
            raise HegelError(f"{endpoint}: invalid JSON") from err

    async def get_raw(self, path: str, roles: str = "@all") -> Any:
        """Full getData answer (value, title, edit range, ...)."""
        return await self._request("GET", "getData", params={"path": path, "roles": roles})

    async def get_value(self, path: str) -> Any:
        """Plain value of a path."""
        data = await self._request("GET", "getData", params={"path": path, "roles": "value"})
        if isinstance(data, dict) and "value" in data:
            data = data["value"]
        return unwrap(data)

    async def get_rows(
        self, path: str, start: int = 0, count: int = 50, timeout: float | None = None
    ) -> dict[str, Any]:
        """A list on the amplifier (inputs, favorites, browse folders).

        ``timeout`` overrides the request timeout: a large folder on a media server can take longer.
        """
        data = await self._request(
            "GET",
            "getRows",
            params={"path": path, "roles": "@all", "from": str(start), "to": str(start + count)},
            timeout=timeout,
        )
        return data if isinstance(data, dict) else {}

    async def set_value(self, path: str, value: dict[str, Any]) -> None:
        """Write a typed value (e.g. {"type": "i32_", "i32_": 20}) to a path."""
        await self._request("POST", "setData", payload={"path": path, "role": "value", "value": value})

    async def activate(self, path: str, value: dict[str, Any] | None = None, **extra: Any) -> None:
        """Trigger an action path (power, play, ...); ``extra`` adds keys to the request like the web client."""
        payload = {"path": path, "role": "activate", "value": value or {}, **extra}
        await self._request("POST", "setData", payload=payload)

    # ------------------------------------------------------------ device info

    async def product_name(self) -> str:
        """Model as reported by the amplifier, e.g. "H150"."""
        name = await self.get_value(PATH_PRODUCT_NAME)
        if not isinstance(name, str) or not name.strip():
            raise HegelError("No product name reported")
        return name.strip()

    async def device_name(self) -> str | None:
        """Name given to the amplifier in the Hegel app (None if not set)."""
        try:
            name = await self.get_value(PATH_DEVICE_NAME)
        except HegelError:
            return None
        return str(name) if name else None

    async def unique_id(self) -> str | None:
        """Stable id of the amplifier, e.g. "hegelh600-<uuid>".

        The StreamSDK system member id. The same id is announced as the "uuid" TXT
        record of the _sues800device mDNS service, so discovery can match it before
        connecting. Falls back to the id in the player data.
        """
        try:
            member = await self.get_value(PATH_MEMBER)
        except HegelConnectionError:
            raise
        except HegelError:
            member = None
        if isinstance(member, dict) and isinstance(member.get("systemMember"), dict):
            member = member["systemMember"]
        member_id = member.get("id") if isinstance(member, dict) else None
        if isinstance(member_id, str) and member_id:
            return member_id
        try:
            data = await self.get_value(PATH_PLAYER)
        except HegelError:
            return None
        player_id = _dig(data, "playId", "systemMemberId")
        return player_id if isinstance(player_id, str) and player_id else None

    async def firmware(self) -> str | None:
        """Firmware version for the device info (None if not readable)."""
        try:
            version = await self.get_value(PATH_FIRMWARE)
        except HegelError:
            return None
        return str(version) if version else None

    async def sources(self) -> list[HegelSource]:
        """The inputs as (index, name), in the amplifier's order."""
        data = await self.get_rows(PATH_SOURCES)
        result: list[HegelSource] = []
        for row in data.get("rows", []):
            if isinstance(row, dict):
                name, value = row.get("title"), row.get("value")
            elif isinstance(row, list) and len(row) >= 2:
                name, value = row[0], row[1]
            else:
                continue
            index = unwrap(value)
            if isinstance(name, str) and _is_int(index):
                result.append(HegelSource(index, name))
        return result

    async def idle_time(self) -> int:
        """Seconds of inactivity after which the amplifier goes to standby by itself (0 = off)."""
        value = await self.get_value(PATH_MAX_IDLE_TIME)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise HegelError(f"unexpected auto-standby value: {value!r}")
        return value

    async def idle_time_options(self) -> list[int]:
        """The auto-standby times the amplifier offers, in seconds, in its own order."""
        data = await self.get_rows(PATH_MAX_IDLE_TIME_VALUES)
        options: list[int] = []
        for row in data.get("rows", []):
            seconds = unwrap(row.get("value")) if isinstance(row, dict) else None
            if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds >= 0:
                options.append(seconds)
        if not options:
            raise HegelError("no auto-standby times offered")
        return options

    async def set_idle_time(self, seconds: int) -> None:
        await self.set_value(PATH_MAX_IDLE_TIME, {"type": "i32_", "i32_": seconds})

    async def volume_max(self) -> int:
        """Upper end of the volume range as reported by the amplifier."""
        try:
            data = await self.get_raw(PATH_VOLUME)
            return int(_dig(data, "edit", "max") or 100)
        except (HegelError, ValueError, TypeError, OverflowError):
            return 100

    async def play_time(self) -> Any:
        """Position in the current track (typed value, milliseconds); not pushed, read on demand."""
        return await self.get_value(PATH_PLAY_TIME)

    async def fetch_state(self) -> HegelState:
        """Read everything once (used at start-up and after reconnecting)."""
        state = HegelState(track_titles=self.track_titles, station_titles=self.station_titles)
        state.apply_event(PATH_POWER, await self.get_value(PATH_POWER))
        for path in (PATH_VOLUME, PATH_MUTE, PATH_SOURCE, PATH_VOLUME_TYPE):
            try:
                state.apply_event(path, await self.get_value(path))
            except HegelConnectionError:
                raise
            except (HegelError, ValueError, TypeError, OverflowError) as err:
                _LOGGER.debug("Path %s not available: %s", path, err)
        if state.is_on:
            # In network standby this path does not return valid data.
            try:
                state.apply_event(PATH_PLAYER, await self.get_value(PATH_PLAYER))
                if state.player.duration:
                    state.set_play_time(await self.get_value(PATH_PLAY_TIME))
            except HegelConnectionError:
                raise
            except HegelError as err:
                _LOGGER.debug("Player data not available: %s", err)
            try:
                state.apply_event(PATH_PLAY_MODE, await self.get_value(PATH_PLAY_MODE))
            except HegelConnectionError:
                raise
            except HegelError as err:
                _LOGGER.debug("Play mode not available: %s", err)
        return state

    # --------------------------------------------------------------- commands

    async def power_on(self) -> None:
        """Wake the amplifier from network standby."""
        await self.activate(PATH_GO_ONLINE)

    async def power_off(self) -> None:
        """Put the amplifier in network standby (it stays reachable)."""
        await self.activate(PATH_GO_STANDBY)

    async def set_volume(self, volume: int) -> None:
        """Set the volume in the amplifier's own steps (0..volume_max)."""
        await self.set_value(PATH_VOLUME, {"type": "i32_", "i32_": int(volume)})

    async def set_mute(self, mute: bool) -> None:
        """Mute or unmute."""
        await self.set_value(PATH_MUTE, {"type": "bool_", "bool_": bool(mute)})

    async def set_source(self, index: int) -> None:
        """Select an input by its index (see sources()); no retry: an amplifier that refuses has a reason."""
        await self.set_value(PATH_SOURCE, {"type": "i32_", "i32_": int(index)})

    async def control(self, command: str) -> None:
        """play, pause, stop, next or previous."""
        await self.activate(PATH_CONTROL, {"control": command})

    async def seek(self, position_ms: int) -> None:
        """Jump to a position in the current track, in milliseconds (like the web client's progress bar)."""
        await self.activate(PATH_CONTROL, {"control": "seekTime", "time": max(0, int(position_ms))})

    async def set_play_mode(self, mode: str) -> None:
        """Shuffle/repeat, as the web client does: one of the PLAY_MODES names."""
        await self.activate(PATH_CONTROL, {"control": "changePlayMode", "playMode": mode})

    async def resume_spotify(self) -> None:
        """Resume a paused Spotify Connect session."""
        await self.activate(PATH_SPOTIFY_RESUME, {})

    async def play_path(self, path: str) -> None:
        """Play a browse item by its path.

        A track plays directly. A folder (radio favorite, album, playlist, USB
        folder) plays from its first item; albums and folders then continue
        with the next tracks.
        """
        try:
            item = await self.get_raw(path)
        except HegelConnectionError:
            raise  # the amplifier is gone: reading the folder would only wait for the timeout again
        except HegelError:
            item = None
        if isinstance(item, dict) and item.get("type") not in (None, "container"):
            await self._play(item, None, 0)
            return
        try:
            await self.play_in_container(path, 0, item if isinstance(item, dict) else None)
        except HegelConnectionError:
            raise
        except HegelError:
            # A podcast episode: getData calls it a container (with its own audio), but it has no rows, so the
            # amplifier refuses getRows on it (seen on an H150). Play it as the track it is in its episode list.
            if not isinstance(item, dict) or not _is_lone_track(item):
                raise
            await self._play({**item, "type": "audio"}, None, 0)

    async def play_in_container(self, path: str, index: int, parent: dict[str, Any] | None = None) -> None:
        """Play item number `index` of a folder, and continue with the rest."""
        detail = await self.get_rows(path, index, 1)
        rows = [row for row in detail.get("rows", []) if isinstance(row, dict)]
        if not rows:
            raise HegelError(f"Nothing playable at {path}")
        if parent is None:
            roles = detail.get("roles")
            if isinstance(roles, dict) and roles.get("containerPlayable"):
                parent = roles
            else:
                try:
                    raw = await self.get_raw(path)
                except HegelError:
                    raw = None
                parent = raw if isinstance(raw, dict) else None
        await self._play(rows[0], parent, index)

    async def _play(self, track: dict[str, Any], parent: dict[str, Any] | None, index: int) -> None:
        """Send the play command (see play_request)."""
        # Same request as the Hegel web client (including "platform"), live-tested
        # with radio favorites and media server albums.
        # The row has the real title; while it plays, a podcast episode only reports a placeholder.
        keys = [str(track[k]) for k in ("id", "path") if track.get(k)]
        remember_title(self.track_titles, keys, track.get("title"))
        await self.activate(PATH_CONTROL, play_request(track, parent, index), platform="windows")

    async def favorites_path(self) -> str:
        """The radio favorites folder (its path contains a per-device Airable id)."""
        root = await self.get_rows(PATH_AIRABLE_ROOT, 0, 10)
        rows = [r for r in root.get("rows", []) if isinstance(r, dict)]
        radios = next((r.get("path") for r in rows if str(r.get("path", "")).endswith("/radios")), None)
        if radios is None:
            raise HegelError("No radio section found")
        return f"{radios}/favorites"

    async def favorites(self, limit: int = FAVORITES_LIMIT) -> list[dict[str, Any]]:
        """Radio favorites as saved in the Hegel Control app: title, icon, path, id.

        Read 50 at a time; a full page means there may be more (an H150 with five favorites needs one read).
        """
        path = await self.favorites_path()
        rows: list[Any] = []
        while len(rows) < limit:
            page = (await self.get_rows(path, len(rows), FAVORITES_PAGE)).get("rows", [])
            if not isinstance(page, list) or not page:
                break
            rows.extend(page)
            if len(page) < FAVORITES_PAGE:
                break
        result = []
        for row in rows[:limit]:
            if not isinstance(row, dict) or not row.get("path") or not row.get("title"):
                continue
            icon = row.get("icon")
            result.append(
                {
                    "title": row["title"],
                    "path": row["path"],
                    "id": row.get("id"),
                    "icon": icon if isinstance(icon, str) and icon.startswith(("http://", "https://")) else None,
                }
            )
        return result

    async def _submit_search(self, form: str, query: str) -> str:
        """Fill in and send a search form; the path of the result list."""
        await self.set_value(f"{form}:q", {"type": "string_", "string_": query})
        payload = {"path": f"{form}:submit", "role": "activate", "value": {}}
        reply = await self._request("POST", "setData", payload=payload)
        result = _dig(reply, "result", "path")
        if not isinstance(result, str) or not result:
            raise HegelError("The search gave no result list")
        return result

    async def _country_rows(self, section: str, country: str, query: str, limit: int) -> list[dict[str, Any]]:
        """The radio stations of one country that match a search; empty when that does not work (in time).

        This is the "By Location" filter of a result list, with the number of the country filled in. It is
        read like a folder: no form, so it can run next to a search.
        """
        place = AIRABLE_PLACES.get(country.strip().upper())
        if place is None:
            return []
        path = f"{section}/filter\\?o\\={place}&q\\={quote_plus(query)}"
        try:
            async with asyncio.timeout(COUNTRY_TIMEOUT):
                data = await self.get_rows(path, 0, max(limit, 1) - 1)
        except (HegelError, TimeoutError) as err:
            _LOGGER.debug("No stations of the own country (%s): %s", country, err)
            return []
        return [row for row in _result_rows(data) if row.get("title")]

    async def search_airable(
        self,
        kind: Literal["radio", "podcast"],
        query: str,
        limit: int = SEARCH_LIMIT,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search internet radio (``kind`` "radio") or podcasts ("podcast").

        The result list is a folder with the text in its path, so one read is enough. The web client
        goes through a search form instead; that way is kept for an amplifier that does not give the
        list directly (see _search_form).
        The result rows are returned as the amplifier gives them, without the three filter rows
        (by location, language and genre) that start every list. At most ``limit`` rows (the
        amplifier gives 20 per request).

        With a ``country`` (ISO 3166-1 alpha-2, such as "NL"; radio only) the stations of that country
        whose name matches the search come first, and every row known to be from that country gets a
        ``country`` key. An unknown country, or a country search that fails or takes too long, changes
        nothing: the answer is then the normal search.
        """
        sections = {"radio": "radios", "podcast": "feeds"}
        if kind not in sections:
            raise ValueError(f"kind must be 'radio' or 'podcast', not {kind!r}")
        section = sections[kind]
        query = query.strip()
        if not query:
            return []
        root = await self.get_rows(PATH_AIRABLE_ROOT, 0, 10)
        base = next(
            (
                r.get("path")
                for r in root.get("rows", [])
                if isinstance(r, dict) and str(r.get("path", "")).endswith(f"/{section}")
            ),
            None,
        )
        if not isinstance(base, str):
            raise HegelError(f"No {section} section found")
        own: asyncio.Task[list[dict[str, Any]]] | None = None
        if kind == "radio" and country:
            own = asyncio.create_task(self._country_rows(base, country, query, limit))
        try:
            rows = await self._search_rows(base, query, limit)
            if own is not None and country:
                rows = _own_country_first(rows, await own, query, country.strip().upper())
        finally:
            if own is not None:
                own.cancel()  # the search failed or was cancelled; nothing happens when it is done
        return rows[:limit]

    async def _search_rows(self, base: str, query: str, limit: int) -> list[dict[str, Any]]:
        """The results of a search in a section, read directly, or else through the search form.

        The path is the one the form gives on an H150. An empty list is an answer: nothing was found. The
        form is only used when the amplifier refuses the path, or answers with something that is no list
        (an H150 points to a form, with ``rowsRedirect``, when it does not understand the search path).
        """
        path = f"{base}/search\\?q\\={quote(query, safe='')}"
        try:
            data = await self.get_rows(path, 0, max(limit, 1) - 1)
        except HegelConnectionError:
            raise  # the amplifier is gone: the form would not help
        except HegelError as err:
            _LOGGER.debug("No direct search results, using the search form: %s", err)
        else:
            if isinstance(data.get("rows"), list) and not data.get("rowsRedirect"):
                return _result_rows(data)
        return await self._search_form(base, query, limit)

    async def _search_form(self, base: str, query: str, limit: int) -> list[dict[str, Any]]:
        """The results of the search form of a section, as the web client gets them.

        The section's search node redirects to a form (``airable:formN``, N counts up), the text goes
        into its ``q`` field, activating ``submit`` answers with the path of the result list, and that
        list is read like any other folder.
        """
        async with self._search_lock:
            result = None
            if (known := self._search_forms.get(base)) is not None:
                # Use the same form again: every new one stays in the amplifier until it loses power.
                try:
                    result = await self._submit_search(known, query)
                except HegelConnectionError:
                    raise  # the amplifier is gone: a new form would not help
                except HegelError:
                    del self._search_forms[base]
            if result is None:
                form = await self.get_rows(f"{base}/search", 0, 1)
                redirect = form.get("rowsRedirect")
                if not isinstance(redirect, str) or not redirect.startswith("airable:"):
                    raise HegelError("The amplifier gave no search form")
                result = await self._submit_search(redirect, query)
                self._search_forms[base] = redirect
            return _result_rows(await self.get_rows(result, 0, max(limit, 1) - 1))

    # ------------------------------------------------------------------ push

    async def subscribe(self, paths: tuple[str, ...] = EVENT_PATHS) -> str:
        """Create an event queue for the given paths."""
        queue_id = await self._request(
            "POST",
            "event/modifyQueue",
            payload={
                "queueId": "",
                "subscribe": [{"path": p, "type": "itemWithValue"} for p in paths],
                "unsubscribe": [],
            },
        )
        if not isinstance(queue_id, str) or not queue_id:
            raise HegelError(f"Unexpected modifyQueue answer: {queue_id!r}")
        return queue_id

    async def poll(self, queue_id: str, timeout: int = 30) -> list[dict[str, Any]]:
        """Wait up to ``timeout`` seconds for events."""
        data = await self._request(
            "GET",
            "event/pollQueue",
            params={"queueId": queue_id, "timeout": str(timeout)},
            timeout=timeout + 15,
        )
        return [event for event in data or [] if isinstance(event, dict)]


# Older Hegel amplifiers (H95, H120, H190(V), H390, H590, Röst) have no web API but
# speak Hegel's IP control protocol on TCP 50001. They belong in Home Assistant's
# built-in "hegel" integration; recognising them lets setup say so.
IP_CONTROL_PORT = 50001
IP_CONTROL_READ_LIMIT = 1024


async def async_has_ip_control(host: str, timeout: float = 3) -> bool:
    """True if the device answers an IP control power query ("-p.?") on port 50001.

    Read-only: the query only asks for the power state. Older models reply
    "-p.0"/"-p.1" (or "-e.x" on an error). Anything else, or no reply, is False.
    """
    writer = None
    try:
        async with asyncio.timeout(timeout):
            # A small buffer: an answer is a few bytes, and another device on this port may send a lot.
            reader, writer = await asyncio.open_connection(host, IP_CONTROL_PORT, limit=IP_CONTROL_READ_LIMIT)
            writer.write(b"-p.?\r")
            await writer.drain()
            reply = await reader.readuntil(b"\r")
    except Exception:  # noqa: BLE001 - any failure simply means "not an older Hegel"
        return False
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), 0.5)
    return reply.startswith((b"-p.", b"-e."))
