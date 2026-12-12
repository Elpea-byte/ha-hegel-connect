"""Rules for what the amplifier reports as "now playing": splitting radio titles, telling songs from the rest.

No Home Assistant imports: this goes with the client (api.py) into the library planned for 0.9. The rules come
from what an H150 sent (see the tests); nothing is guessed beyond that.
"""

from __future__ import annotations

# Stream codes some stations send as the title around their commercials: never worth showing.
TECHNICAL_MARKERS = frozenset({"commercial-in", "commercial-out", "ad break"})
# The start of the title an H150 reports while a podcast episode plays ("Title Placeholder Episode ID: <number>").
# The client shows the real title instead (api.PlayerData.title); this is the safety net for anything that reads
# the raw text.
PLACEHOLDER_PREFIX = "title placeholder"
# Whole radio titles that are no song, in English, Dutch, Norwegian, German, French and Spanish. Only a whole
# title counts ("Huey Lewis & The News - Hip to Be Square" stays a song), and only on radio (an album track may
# be called "Weather"). Compared after casefold, so the accents stay.
NON_TRACK_TITLES = frozenset(
    {
        # English
        "commercial",
        "commercial break",
        "advertisement",
        "advert",
        "station id",
        "news",
        "weather",
        "traffic",
        "jingle",
        "promo",
        # Dutch
        "reclame",
        "nieuws",
        "weer",
        "verkeer",
        # Norwegian
        "reklame",
        "nyheter",
        "vær",
        "trafikk",
        # German
        "werbung",
        "nachrichten",
        "wetter",
        "verkehr",
        # French (no bare "pub": too short to be sure)
        "publicité",
        "météo",
        "infos",
        "info trafic",
        # Spanish
        "publicidad",
        "noticias",
        "el tiempo",
        "tráfico",
    }
)
# What the amplifier shows while it plays a link from outside (an announcement through the DLNA renderer).
LINK_TITLES = frozenset({"home assistant", "upnp renderer"})
MEDIA_SERVERS = "media servers"
# Stations with a name shorter than this are only checked for "<station>:" and "<station> -" jingles:
# a plain "<station> " would hide songs ("Joe Cocker - ..." on the station Joe).
JINGLE_MIN_NAME = 5
# A capitalised last part that is no artist: "Song - LIVE" stays "Artist - Title".
VERSION_WORDS = frozenset(
    {"live", "remix", "intro", "edit", "radio edit", "acoustic", "remastered", "instrumental", "extended", "version"}
)
# Between artist and title: a hyphen, an en dash or an em dash, with spaces around it.
SEPARATORS = (" - ", " \u2013 ", " \u2014 ")
URL_PREFIXES = ("http://", "https://", "www.")


def _strip_station(title: str, station: str | None) -> str:
    """Drop the station name at the end: "Toto - Pamela - Radio 10" and "Toto - Pamela | Qmusic"."""
    if not station:
        return title
    name = station.strip().casefold()
    for separator in (" | ", *SEPARATORS):
        head, found, tail = title.rpartition(separator)
        if found and head.strip() and tail.strip().casefold() == name:
            return head.strip()
    return title


def _split(title: str) -> tuple[str, str] | None:
    """The first separator in the title (whichever dash it is) splits it in two."""
    places = [(title.find(separator), separator) for separator in SEPARATORS if separator in title]
    if not places:
        return None
    index, separator = min(places)
    first, second = title[:index].strip(), title[index + len(separator) :].strip()
    return (first, second) if first and second else None


def parse_radio_title(title: str, station: str | None = None) -> tuple[str | None, str]:
    """(artist, title) from the one text a station sends; (None, title) when it does not split.

    Most stations send "Artist - Title". Qmusic sends "Title - ARTIST" with the artist in capitals (seen on
    an H150), so when only the second part is in capitals it is taken as the artist, unless it is a version
    word ("LIVE", "REMIX").
    """
    text = _strip_station(title.strip(), station)
    parts = _split(text)
    if parts is None:
        return None, text
    first, second = parts
    swapped = second.isupper() and not first.isupper() and second.casefold() not in VERSION_WORDS
    return (second, first) if swapped else (first, second)


def is_technical_marker(title: str | None) -> bool:
    """A stream code ("commercial-in"), not something to show as the title."""
    return bool(title) and str(title).strip().casefold() in TECHNICAL_MARKERS


def is_non_track(
    title: str,
    station: str | None = None,
    slogan: str | None = None,
    service: str | None = None,
) -> bool:
    """The text is no song: the station or its slogan, a marker, a jingle, a bare link, a played link, or the
    placeholder of a podcast episode.

    For a listening log or a now-playing message; a player screen may still show programme names.
    """
    text = title.strip().casefold()
    name = (station or "").strip().casefold()
    if not text or text in TECHNICAL_MARKERS or text.startswith(PLACEHOLDER_PREFIX):
        return True
    if name and text in NON_TRACK_TITLES:
        return True  # radio only: see NON_TRACK_TITLES
    if name and text == name:
        return True
    if slogan and text == slogan.strip().casefold():
        return True
    if text.startswith(URL_PREFIXES) and " " not in text:
        return True
    if name and text.startswith((f"{name}:", f"{name} -")):
        return True  # "538: Nieuws", "NPO 2 - Nieuws"
    if len(name) >= JINGLE_MIN_NAME and text.startswith(f"{name} "):
        return True  # "Qmusic nieuws"
    if (service or "").casefold() == MEDIA_SERVERS and text in LINK_TITLES:
        return True
    if station:
        artist, _ = parse_radio_title(title, station)
        if artist and artist.casefold() == name:
            return True  # the station and a programme name, "Radio 10 - Ochtendshow"
    return False
