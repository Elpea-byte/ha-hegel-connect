"""0.8: one place for the radio and metadata rules (metadata.py, no Home Assistant), and what uses them.

The forms come from an H150 (Qmusic's "Title - ARTIST", "Qmusic nieuws", commercial markers, the slogan in
metaData, nrAudioChannels in the recording); the extra dashes and station suffixes are covered by tests only.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
import pytest

from custom_components.hegel_connect.api import PlayerData, fix_mojibake
from custom_components.hegel_connect.metadata import (
    is_non_track,
    is_technical_marker,
    parse_radio_title,
)

ENTITY = "media_player.hegel_h150"


# ------------------------------------------------------------------ splitting radio titles


@pytest.mark.parametrize(
    ("title", "station", "expected"),
    [
        ("Toto - Pamela", None, ("Toto", "Pamela")),
        ("Toto \u2013 Pamela", None, ("Toto", "Pamela")),  # en dash
        ("Toto \u2014 Pamela", None, ("Toto", "Pamela")),  # em dash
        ("Toto - Pamela - Radio 10", "Radio 10", ("Toto", "Pamela")),
        ("Toto - Pamela | Qmusic", "Qmusic", ("Toto", "Pamela")),
        ("Take Me Back - KYGO & MAX MCNOWN", "Qmusic", ("KYGO & MAX MCNOWN", "Take Me Back")),
        ("Song - LIVE", None, ("Song", "LIVE")),  # a version word, no artist
        ("AC/DC - Thunderstruck - Live", None, ("AC/DC", "Thunderstruck - Live")),
        ("Pamela", "Radio 10", (None, "Pamela")),
        ("Radio 10", "Radio 10", (None, "Radio 10")),
        ("Pamela-Jones", None, (None, "Pamela-Jones")),  # no spaces: no separator
    ],
)
def test_parse_radio_title(title: str, station: str | None, expected: tuple[str | None, str]) -> None:
    assert parse_radio_title(title, station) == expected


# ------------------------------------------------------------------ what is no song


@pytest.mark.parametrize("title", ["commercial-in", "Commercial-Out", "Ad break"])
def test_technical_markers(title: str) -> None:
    assert is_technical_marker(title)
    assert is_non_track(title, station="Qmusic")


@pytest.mark.parametrize(
    ("title", "station", "slogan", "service"),
    [
        ("Qmusic", "Qmusic", None, None),  # the station itself
        ("Q sounds better with you", "Qmusic", "Q sounds better with you", None),  # its slogan
        ("Qmusic nieuws", "Qmusic", None, None),  # a jingle of a long station name
        ("538: Nieuws", "538", None, None),  # a short station name with a colon
        ("NPO 2 - Nieuws", "NPO 2", None, None),
        ("BBC 1 - Breakfast", "BBC 1", None, None),
        ("Nieuws", "Radio 10", None, None),
        ("reclame", "Radio 10", None, None),
        ("https://www.qmusic.nl", "Qmusic", None, None),
        ("www.radio10.nl", "Radio 10", None, None),
        ("Radio 10 - Ochtendshow", "Radio 10", None, None),  # station and programme, after splitting
        ("Home Assistant", None, None, "Media Servers"),  # a link played through the DLNA renderer
    ],
)
def test_non_tracks(title: str, station: str | None, slogan: str | None, service: str | None) -> None:
    assert is_non_track(title, station=station, slogan=slogan, service=service)


@pytest.mark.parametrize(
    ("title", "station"),
    [
        ("Toto - Pamela", "Radio 10"),
        ("Joe Cocker - Unchain My Heart", "Joe"),  # a short station name only counts with ":" or " -"
        ("538 Miles", "538"),
        ("Weer en weer", "Radio 10"),  # a word in a title, not the whole title
        ("Home Assistant", None),  # only on Media Servers
    ],
)
def test_songs_stay_songs(title: str, station: str | None) -> None:
    assert not is_non_track(title, station=station)


@pytest.mark.parametrize(
    "title",
    [
        "Commercial break",
        "Station ID",
        "News",
        "Advertisement",
        "Reclame",
        "Nyheter",
        "Vær",
        "Werbung",
        "Nachrichten",
        "Publicité",
        "MÉTÉO",  # capitals with accents
        "Info trafic",
        "Publicidad",
        "El tiempo",
        "Tráfico",
    ],
)
def test_whole_titles_in_six_languages_are_no_tracks(title: str) -> None:
    assert is_non_track(title, station="Radio 10")


@pytest.mark.parametrize(
    "title",
    [
        "Huey Lewis & The News - Hip to Be Square",
        "Crowded House - Weather With You",
        "Traffic - Dear Mr. Fantasy",
        "News from Nowhere",
        "Pub",  # no bare French "pub"
    ],
)
def test_songs_with_those_words_stay_songs(title: str) -> None:
    assert not is_non_track(title, station="Radio 10")


@pytest.mark.parametrize(
    ("title", "service"),
    [
        ("Title Placeholder Episode ID: 123456", "airable Podcasts"),  # as an H150 reports it
        ("title placeholder", None),
    ],
)
def test_a_podcast_placeholder_is_no_track(title: str, service: str | None) -> None:
    assert is_non_track(title, service=service)


def test_a_title_with_placeholder_later_on_stays_a_song() -> None:
    assert not is_non_track("The Title Placeholder Blues", service="Media Servers")


@pytest.mark.parametrize("title", ["Weather", "News", "Jingle"])
def test_an_album_track_with_such_a_title_stays_a_song(title: str) -> None:
    """Outside radio (a NAS, a streaming service) a track may be called just "Weather"."""
    assert not is_non_track(title, service="Media Servers")


# ------------------------------------------------------------------ PlayerData: fields and the audio format


def _player(resource: dict[str, Any], meta: dict[str, Any] | None = None) -> PlayerData:
    return PlayerData({"trackRoles": {"title": "x", "mediaData": {"metaData": meta or {}, "activeResource": resource}}})


def test_slogan_service_id_and_channels() -> None:
    player = _player({"nrAudioChannels": 2}, {"serviceID": "airableRadios", "slogan": " Q sounds better with you "})
    assert player.service_id == "airableRadios"
    assert player.slogan == "Q sounds better with you"
    assert player.channels == 2


@pytest.mark.parametrize("value", [0, -1, True, "2", None])
def test_channels_only_a_real_count(value: Any) -> None:
    assert _player({"nrAudioChannels": value}).channels is None


@pytest.mark.parametrize(
    ("resource", "label"),
    [
        ({"shortCodec": "FLAC", "bitsPerSample": 24, "sampleFrequency": 96000}, "FLAC · 24-bit/96kHz"),
        ({"shortCodec": "FLAC", "sampleFrequency": 48000}, "FLAC · 48kHz"),  # no bit depth reported
        ({"shortCodec": "DSD", "bitsPerSample": 1, "sampleFrequency": 2822400}, "DSD64"),
        ({"shortCodec": "DSD", "sampleFrequency": 5644800}, "DSD128"),
        ({"shortCodec": "DSF", "sampleFrequency": 11289600}, "DSF · DSD256"),
        ({"shortCodec": "DSD", "sampleFrequency": 22579200}, "DSD512"),
        ({"shortCodec": "DSD", "sampleFrequency": 1234567}, "DSD"),  # not a usual DSD rate
        ({"shortCodec": "MP3"}, "MP3"),
    ],
)
def test_audio_format(resource: dict[str, Any], label: str) -> None:
    assert _player(resource).codec == label


@pytest.mark.parametrize(
    ("resource", "quality"),
    [
        ({"shortCodec": "HE-AAC"}, "lossy"),
        ({"shortCodec": "mp4a"}, "lossy"),
        ({"shortCodec": "AC3"}, "lossy"),
        ({"shortCodec": "EAC3"}, "lossy"),
        ({"shortCodec": "DTS"}, "lossy"),
        ({"shortCodec": "APE", "bitsPerSample": 16, "sampleFrequency": 44100}, "cd"),
        ({"shortCodec": "WavPack", "bitsPerSample": 24, "sampleFrequency": 96000}, "hi_res"),
        ({"shortCodec": "TTA", "bitsPerSample": 16, "sampleFrequency": 44100}, "cd"),
        ({"shortCodec": "DXD", "bitsPerSample": 24, "sampleFrequency": 352800}, "hi_res"),
        # A bare mime type of a container is not guessed (it can hold ALAC), as before.
        ({"mimeType": "audio/x-m4a"}, None),
        ({"mimeType": "audio/mpeg"}, "lossy"),
    ],
)
def test_more_codecs(resource: dict[str, Any], quality: str | None) -> None:
    assert _player(resource).quality == quality


# ------------------------------------------------------------------ the media player shows radio split


async def _setup(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


def _radio(title: str, station: str = "Qmusic") -> dict[str, Any]:
    return {
        "state": "playing",
        "mediaRoles": {"id": "station-1", "title": station},
        "trackRoles": {"title": title, "mediaData": {"metaData": {"serviceName": "Airable", "radioStation": True}}},
    }


@pytest.mark.parametrize(
    ("title", "media_title", "media_artist"),
    [
        ("Run - SNOW PATROL", "Run", "SNOW PATROL"),
        ("Toto - Pamela", "Pamela", "Toto"),
        ("commercial-in", "Qmusic", None),  # a stream code shows the station
        ("Qmusic nieuws", "Qmusic nieuws", None),  # a programme stays visible
        ("Qmusic", "Qmusic", None),
        ("Qmusic - De Ochtendshow", "Qmusic - De Ochtendshow", None),  # station and programme
    ],
)
async def test_the_media_player_splits_internet_radio(
    hass: HomeAssistant, fake_hegel, config_entry, title: str, media_title: str, media_artist: str | None
) -> None:
    await _setup(hass, config_entry)
    fake_hegel[-1].push("player:player/data", _radio(title))
    await hass.async_block_till_done()
    attributes = hass.states.get(ENTITY).attributes
    assert attributes.get("media_title") == media_title
    assert attributes.get("media_artist") == media_artist
    assert attributes.get("media_channel") == "Qmusic"


async def test_other_services_are_not_split(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry)
    fake_hegel[-1].push(
        "player:player/data",
        {
            "state": "playing",
            "trackRoles": {"title": "Intro - Outro", "mediaData": {"metaData": {"serviceName": "UPnP"}}},
        },
    )
    await hass.async_block_till_done()
    attributes = hass.states.get(ENTITY).attributes
    assert attributes.get("media_title") == "Intro - Outro"
    assert attributes.get("media_artist") is None
    assert attributes.get("media_channel") is None


@pytest.mark.parametrize(
    ("resource", "quality", "label"),
    [
        ({"shortCodec": "DSD", "sampleFrequency": 2822400}, "dsd", "DSD64"),
        ({"shortCodec": "MP3", "quality": {"qobuzHiRes": True}}, "lossy", "MP3"),  # the codec decides first
        ({"codec": "unknown", "quality": {"qobuzHiRes": True}}, "hi_res", None),
        ({"shortCodec": "FLAC"}, "lossless", "FLAC"),  # neither bit depth nor rate reported
        ({"quality": {"spotifyHifi": True}}, "lossless", "Lossless"),
        ({"quality": {"airplayBadging": "Hi-Res Lossless"}}, "hi_res", "Hi-Res Lossless"),
        ({"quality": {"airplayBadging": "Lossless"}}, "lossless", "Lossless"),
    ],
)
def test_quality_and_label_paths(resource: dict[str, Any], quality: str, label: str | None) -> None:
    player = _player(resource)
    assert (player.quality, player.codec) == (quality, label)


def test_player_data_inside_play_logic_data_is_read() -> None:
    from custom_components.hegel_connect.api import HegelState

    state = HegelState()
    assert state.apply_event("player:player/data", {"playLogicData": {"state": "playing"}})
    assert state.player.state == "playing"
    assert not state.apply_event("some:other/path", {"x": 1})  # not followed


# ------------------------------------------------------------------ 0.9: broken accents and what plays


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CafÃ© del Mar", "Café del Mar"),  # UTF-8 read as Latin-1
        ("10 \u00e2\u201a\u00ac", "10 \u20ac"),  # the euro sign, read as Windows-1252
        ("CafÃ\u0083Â©", "Café"),  # encoded twice
        ("São Paulo", "São Paulo"),  # correct text stays
        ("p\u00e2t\u00e9", "p\u00e2t\u00e9"),  # also with a sign in it
        ("Ã bientôt", "Ã bientôt"),  # a sign, but no valid UTF-8 behind it
        ("Toto - Pamela", "Toto - Pamela"),
        ("☃ Snow", "☃ Snow"),  # not Latin-1 at all
    ],
)
def test_fix_mojibake(text: str, expected: str) -> None:
    assert fix_mojibake(text) == expected


def _broken_radio(title: str, meta: dict[str, Any] | None = None, station: str = "CafÃ© FM") -> PlayerData:
    meta = {"radioStation": True, **(meta or {})}
    return PlayerData(
        {"mediaRoles": {"title": station}, "trackRoles": {"title": title, "mediaData": {"metaData": meta}}}
    )


def test_radio_texts_are_repaired() -> None:
    player = _broken_radio("RosÃ© - Song", {"artist": "BjÃ¶rk", "album": "DÃ©but"})
    assert player.title == "Rosé - Song"
    assert player.artist == "Björk"
    assert player.album == "Début"
    assert player.station == "Café FM"


def test_a_repaired_slogan_still_filters_a_repaired_title() -> None:
    player = _broken_radio("Caf\u00c3\u00a9 hits", {"slogan": "Caf\u00c3\u00a9 hits"})
    assert player.slogan == "Caf\u00e9 hits"
    assert is_non_track(player.title or "", station=player.station, slogan=player.slogan)


def test_other_services_are_left_alone() -> None:
    player = PlayerData({"trackRoles": {"title": "CafÃ©", "mediaData": {"metaData": {"artist": "BjÃ¶rk"}}}})
    assert player.title == "CafÃ©"
    assert player.artist == "BjÃ¶rk"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"trackRoles": {"title": "Song", "mediaData": {"metaData": {"serviceID": "spotify"}}}}, "music"),
        ({"trackRoles": {"title": "Song", "mediaData": {"metaData": {"radioStation": True}}}}, "radio"),
        ({"trackRoles": {"title": "Ep", "mediaData": {"metaData": {"serviceID": "airablePodcasts"}}}}, "podcast"),
        ({"trackRoles": {"title": "Ep", "mediaData": {"metaData": {"serviceName": "airable Podcasts"}}}}, "podcast"),
        ({"trackRoles": {"title": "Title Placeholder Episode ID: 1"}}, "podcast"),
        (
            {"trackRoles": {"title": "Ep", "mediaData": {"metaData": {"trackId": "spotify:episode:" + "a" * 22}}}},
            "podcast",
        ),
        # A podcast is never counted as radio, even when the stream says it is a station.
        (
            {
                "trackRoles": {
                    "title": "Ep",
                    "mediaData": {"metaData": {"radioStation": True, "serviceID": "airablePodcasts"}},
                }
            },
            "podcast",
        ),
        ({"trackRoles": {"title": "Song", "mediaData": {"metaData": {"trackId": 12}}}}, "music"),
        ({}, "music"),
    ],
)
def test_content_type(raw: dict[str, Any], expected: str) -> None:
    assert PlayerData(raw).content_type == expected
