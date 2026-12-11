"""The now-playing event: one ``track_changed`` per track, with the details the amplifier reports."""

from __future__ import annotations

import copy
import json
from typing import Any

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.hegel_connect.const import DOMAIN

from .conftest import FIXTURE

NOW_PLAYING = "event.hegel_h150_now_playing"
SPOTIFY_PLAYING = 37
SPOTIFY_PAUSED = 38
RADIO_PLAYING = 42
STOPPED = 46


@pytest.fixture(autouse=True)
def stopped_at_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """The recording starts with a Spotify track; these tests start with nothing playing."""
    stopped = FIXTURE["events"][STOPPED]["e"]["itemValue"]
    monkeypatch.setitem(FIXTURE["snap"], "player:player/data", {"status": 200, "body": json.dumps({"value": stopped})})


@pytest.fixture
def fired(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The data of every event the entity fires (a new event changes the state)."""
    seen: list[dict[str, Any]] = []

    def on_change(event: Event) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if event.data["entity_id"] == NOW_PLAYING and old and new and old.state != new.state:
            seen.append(dict(new.attributes))

    hass.bus.async_listen(EVENT_STATE_CHANGED, on_change)
    return seen


async def _setup(hass: HomeAssistant, config_entry) -> None:
    """Set up with the (disabled by default) event enabled, as a user who switched it on."""
    config_entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "event",
        DOMAIN,
        f"{config_entry.unique_id}_now_playing",
        config_entry=config_entry,
        suggested_object_id="hegel_h150_now_playing",
        translation_key="now_playing",
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def _setup_coordinator(hass: HomeAssistant, config_entry):
    await _setup(hass, config_entry)
    return config_entry.runtime_data


async def _replay(hass: HomeAssistant, fake, first: int, last: int) -> None:
    """Replay the player events of the recorded session (Spotify, then a radio station, then stop)."""
    for index in range(first, last + 1):
        event = FIXTURE["events"][index]["e"]
        if event.get("path") == "player:player/data":
            fake.push(event["path"], event["itemValue"])
            await hass.async_block_till_done()


async def _push_track(hass: HomeAssistant, fake, title: str, state: str = "playing") -> None:
    """The recorded Spotify track with another title (and state)."""
    value = copy.deepcopy(FIXTURE["events"][SPOTIFY_PLAYING]["e"]["itemValue"])
    data = value.get("playLogicData", value)
    data["trackRoles"]["title"] = title
    data["state"] = state
    fake.push("player:player/data", value)
    await hass.async_block_till_done()


async def test_a_new_track_fires_once_with_its_details(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _replay(hass, fake, 35, SPOTIFY_PLAYING)
    assert len(fired) == 1
    event = fired[0]
    assert event["event_type"] == "track_changed"
    assert event["title"] == "Marido Dansa"
    assert event["artist"] == "Franky Rizardo"
    assert event["album"] == "Marido Dansa EP"
    assert event["service"] == "Spotify"
    assert event["source"] == "Network"
    assert event["is_radio"] is False
    assert event["audio_quality"] in ("lossless", "lossy")


async def test_pause_and_resume_do_not_fire(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _replay(hass, fake, 35, SPOTIFY_PLAYING)
    await _replay(hass, fake, SPOTIFY_PAUSED, SPOTIFY_PAUSED)
    await _replay(hass, fake, SPOTIFY_PLAYING, SPOTIFY_PLAYING)  # resume: the same track
    assert len(fired) == 1


async def _push_radio_title(hass: HomeAssistant, fake, title: str) -> None:
    """The recorded radio station (Qmusic), playing, with the text the station reports as the title."""
    value = copy.deepcopy(FIXTURE["events"][RADIO_PLAYING]["e"]["itemValue"])
    data = value.get("playLogicData", value)
    data["trackRoles"]["title"] = title
    fake.push("player:player/data", value)
    await hass.async_block_till_done()


async def test_internet_radio_waits_for_the_song_and_splits_artist_and_title(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _replay(hass, fake, 35, SPOTIFY_PLAYING)
    assert [e["title"] for e in fired] == ["Marido Dansa"]
    # The start of the station only shows its own name as the title: not a track, so no event.
    await _replay(hass, fake, 38, 43)
    assert len(fired) == 1
    await _push_radio_title(hass, fake, "Carole King - You've Got A Friend")
    assert len(fired) == 2
    radio = fired[1]
    assert (radio["artist"], radio["title"]) == ("Carole King", "You've Got A Friend")
    assert radio["station"] == "Qmusic"
    assert radio["service"] == "airable Radio"
    assert radio["is_radio"] is True
    assert radio["audio_quality"] == "lossy"
    assert radio["bitrate"] == 128
    assert "image_url" in radio
    await _push_radio_title(hass, fake, "Carole King - You've Got A Friend")  # the same text again
    assert len(fired) == 2
    await _push_radio_title(hass, fake, "Toto - Pamela")
    assert [(e["artist"], e["title"]) for e in fired[1:]] == [
        ("Carole King", "You've Got A Friend"),
        ("Toto", "Pamela"),
    ]


async def test_a_radio_title_without_a_dash_is_kept_as_it_is(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    await _push_radio_title(hass, fake_hegel[-1], "Radio 10 Hits Non-Stop")
    assert (fired[0]["artist"], fired[0]["title"]) == (None, "Radio 10 Hits Non-Stop")
    await _push_radio_title(hass, fake_hegel[-1], "A - B - C")  # splits at the first dash only
    assert (fired[1]["artist"], fired[1]["title"]) == ("A", "B - C")


async def test_other_services_have_no_station(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    await _push_track(hass, fake_hegel[-1], "One - Two")  # a dash in a Spotify title is not touched
    assert (fired[0]["artist"], fired[0]["title"], fired[0]["station"]) == ("Franky Rizardo", "One - Two", None)


async def test_the_same_track_fires_again_after_another_one(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _push_track(hass, fake, "One")
    await _push_track(hass, fake, "Two")
    await _push_track(hass, fake, "One")
    assert [e["title"] for e in fired] == ["One", "Two", "One"]


async def test_the_same_track_playing_on_does_not_fire_again(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    """Repeat: the amplifier goes through "transitioning" and plays the same track again."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _push_track(hass, fake, "One")
    await _push_track(hass, fake, "One", state="transitioning")
    await _push_track(hass, fake, "One")
    assert len(fired) == 1


async def test_the_same_track_fires_again_after_stopping(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _push_track(hass, fake, "One")
    await _replay(hass, fake, STOPPED, STOPPED)
    await _push_track(hass, fake, "One")
    assert [e["title"] for e in fired] == ["One", "One"]


async def test_a_track_that_plays_when_home_assistant_starts_is_not_announced(
    hass: HomeAssistant, fake_hegel, config_entry, fired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing new happened: only a track that starts while Home Assistant runs is an event."""
    playing = FIXTURE["events"][SPOTIFY_PLAYING]["e"]["itemValue"]
    monkeypatch.setitem(FIXTURE["snap"], "player:player/data", {"status": 200, "body": json.dumps({"value": playing})})
    await _setup(hass, config_entry)
    assert hass.states.get("media_player.hegel_h150").attributes["media_title"] == "Marido Dansa"
    assert fired == []
    await _push_track(hass, fake_hegel[-1], "Two")
    assert [e["title"] for e in fired] == ["Two"]


async def test_another_input_fires_nothing(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("hegel:activePhysicalSource", {"type": "i32_", "i32_": 1})  # an analog input, not the network input
    await hass.async_block_till_done()
    await _push_track(hass, fake, "One")
    assert fired == []


async def test_a_reload_brings_the_old_event_back_without_a_new_one(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    """Unavailable, then the same time and data again: an automation has to ignore that, it is no new track."""
    await _setup(hass, config_entry)
    await _push_track(hass, fake_hegel[-1], "One")
    before = hass.states.get(NOW_PLAYING)
    assert before.attributes["title"] == "One"
    states: list[str] = []

    def on_change(event: Event) -> None:
        if event.data["entity_id"] == NOW_PLAYING:
            states.append(event.data["new_state"].state)

    hass.bus.async_listen(EVENT_STATE_CHANGED, on_change)
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    after = hass.states.get(NOW_PLAYING)
    assert states[0] == "unavailable"
    assert after.state == before.state
    assert dict(after.attributes) == dict(before.attributes)
    # Only the restored time: no second timestamp, so no track_changed was fired by the reload.
    assert set(states) <= {"unavailable", before.state}


async def test_losing_the_connection_does_not_make_the_event_unavailable(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    coordinator = await _setup_coordinator(hass, config_entry)
    await _push_track(hass, fake_hegel[-1], "One")
    before = hass.states.get(NOW_PLAYING)
    coordinator.connected = False
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert hass.states.get(NOW_PLAYING).state == before.state


async def test_the_event_is_disabled_by_default(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    entry = er.async_get(hass).async_get(NOW_PLAYING)
    assert entry is not None
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(NOW_PLAYING) is None


async def test_commercial_markers_are_not_tracks(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    """Some stations send 'commercial-in' as the title around their ads."""
    await _setup(hass, config_entry)
    await _push_radio_title(hass, fake_hegel[-1], "commercial-in")
    await _push_radio_title(hass, fake_hegel[-1], "Commercial-Out")
    assert fired == []
    await _push_radio_title(hass, fake_hegel[-1], "Toto - Pamela")
    assert [(e["artist"], e["title"]) for e in fired] == [("Toto", "Pamela")]


async def test_qmusic_sends_the_title_first_and_the_artist_in_capitals(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    """Seen on an H150: 'Take Me Back - KYGO & MAX MCNOWN' is title - artist, other stations send artist - title."""
    await _setup(hass, config_entry)
    await _push_radio_title(hass, fake_hegel[-1], "Take Me Back - KYGO & MAX MCNOWN")
    await _push_radio_title(hass, fake_hegel[-1], "The Weeknd - In Your Eyes")
    await _push_radio_title(hass, fake_hegel[-1], "ABBA - WATERLOO")  # both in capitals: not guessed
    await _push_radio_title(hass, fake_hegel[-1], "Alive - LIVE")  # a version word, not an artist
    assert [(e["artist"], e["title"]) for e in fired] == [
        ("KYGO & MAX MCNOWN", "Take Me Back"),
        ("The Weeknd", "In Your Eyes"),
        ("ABBA", "WATERLOO"),
        ("Alive", "LIVE"),
    ]


@pytest.mark.parametrize("title", ["Ad break", "AD BREAK", "Qmusic nieuws", "qmusic Foute Uur"])
async def test_ad_breaks_and_station_jingles_are_not_tracks(
    hass: HomeAssistant, fake_hegel, config_entry, fired, title: str
) -> None:
    await _setup(hass, config_entry)
    await _push_radio_title(hass, fake_hegel[-1], title)
    assert fired == []


async def test_a_link_played_from_outside_is_not_a_track(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    """An announcement through the DLNA renderer shows as 'Home Assistant' on 'Media Servers'."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    value = copy.deepcopy(FIXTURE["events"][RADIO_PLAYING]["e"]["itemValue"])
    data = value.get("playLogicData", value)
    data["trackRoles"]["title"] = "Home Assistant"
    data["trackRoles"]["mediaData"]["metaData"]["serviceName"] = "Media Servers"
    fake.push("player:player/data", value)
    await hass.async_block_till_done()
    assert hass.states.get("media_player.hegel_h150").attributes.get("media_title") == "Home Assistant"
    assert fired == []


# ------------------------------------------------------------------ waiting for the details (0.8)


def _nas(title: str, album: str | None, codec: str | None, media_id: str = "song-1") -> dict[str, Any]:
    meta: dict[str, Any] = {"serviceName": "UPnP"}
    if album:
        meta["album"] = album
    media_data: dict[str, Any] = {"metaData": meta}
    if codec:
        media_data["activeResource"] = {"codec": codec, "sampleFrequency": 44100, "bitsPerSample": 16}
    return {
        "state": "playing",
        "mediaRoles": {"id": media_id},
        "trackRoles": {"title": title, "mediaData": media_data},
        "status": {"duration": 245000},
    }


async def _later(hass: HomeAssistant, seconds: float) -> None:
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def test_a_track_without_its_details_waits_and_fires_once(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    """Seen with podcasts on an H150: a first report without the album, then one with it."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas("One", None, None))
    await hass.async_block_till_done()
    assert fired == []  # waits for the details
    fake.push("player:player/data", _nas("One", "Album", "FLAC"))
    await hass.async_block_till_done()
    assert [(e["title"], e["album"], e["audio_quality"]) for e in fired] == [("One", "Album", "cd")]
    assert fired[0]["duration"] == 245
    await _later(hass, 2)
    assert len(fired) == 1  # no second event when the wait is over


async def test_details_that_never_come_fire_after_the_wait(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas("One", None, None))
    await hass.async_block_till_done()
    assert fired == []
    await _later(hass, 2)
    assert [(e["title"], e["album"]) for e in fired] == [("One", None)]
    # The album arrives later: the same track, no second event.
    fake.push("player:player/data", _nas("One", "Album", "FLAC"))
    await hass.async_block_till_done()
    assert len(fired) == 1


async def test_a_skip_during_the_wait_fires_only_the_new_track(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas("One", None, None))
    fake.push("player:player/data", _nas("Two", None, None, media_id="song-2"))
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert [e["title"] for e in fired] == ["Two"]


async def test_a_complete_track_fires_at_once(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas("One", "Album", "FLAC"))
    await hass.async_block_till_done()
    assert [e["title"] for e in fired] == ["One"]
    assert "playback_source" in fired[0]
    assert fired[0]["content_type"] == "music"


# ------------------------------------------------------------------ radio rules from metadata.py (0.8)


def _radio_song(title: str, station: str = "Radio 10") -> dict[str, Any]:
    return {
        "state": "playing",
        "mediaRoles": {"id": "station-10", "title": station},
        "trackRoles": {
            "title": title,
            "mediaData": {
                "metaData": {"serviceName": "Airable", "radioStation": True, "slogan": "Hits all day"},
                "activeResource": {"codec": "MP3", "sampleFrequency": 48000, "nrAudioChannels": 2},
            },
        },
    }


async def test_radio_titles_that_differ_in_capitals_fire_once(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _radio_song("Toto - Pamela"))
    fake.push("player:player/data", _radio_song("TOTO - PAMELA"))
    await hass.async_block_till_done()
    assert [(e["artist"], e["title"]) for e in fired] == [("Toto", "Pamela")]
    assert fired[0]["channels"] == 2
    assert fired[0]["content_type"] == "radio"


async def test_the_slogan_and_programmes_are_no_tracks(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    for title in ("Hits all day", "Radio 10 - Ochtendshow", "Nieuws", "www.radio10.nl"):
        fake.push("player:player/data", _radio_song(title))
    fake.push("player:player/data", _radio_song("Toto \u2013 Pamela - Radio 10"))  # en dash and the station at the end
    await hass.async_block_till_done()
    assert [(e["artist"], e["title"]) for e in fired] == [("Toto", "Pamela")]


# ------------------------------------------------------------------ Cast messages and a lost connection (0.8)


def _cast_message(state: str = "playing") -> dict[str, Any]:
    """What an H150 reports while a Cast message (text-to-speech) plays."""
    return {
        "state": state,
        "mediaRoles": {"id": "cast"},
        "trackRoles": {
            "title": "Google Cast",
            "mediaData": {"metaData": {"serviceName": "Casting Default Media Receiver"}},
        },
    }


async def test_a_cast_message_in_between_fires_nothing(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _radio_song("Toto - Pamela"))
    fake.push("player:player/data", _cast_message())
    fake.push("player:player/data", _cast_message("buffering"))
    fake.push("player:player/data", _radio_song("Toto - Pamela"))  # the same song carries on
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert [e["title"] for e in fired] == ["Pamela"]


async def test_a_waiting_track_does_not_fire_when_the_connection_is_lost(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas("One", None, None))  # waits for its details
    await hass.async_block_till_done()
    await config_entry.runtime_data._async_connection_lost("test")
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert fired == []


# ------------------------------------------------------------------ the final 0.8 round on an H150


def _episode(duration_ms: int) -> dict[str, Any]:
    """A podcast episode as an H150 reports it: title, album and quality first, the length later."""
    return {
        "state": "playing",
        "mediaRoles": {"id": "episodes", "title": "Episodes"},
        "trackRoles": {
            "title": "An episode",
            "mediaData": {
                "metaData": {"serviceName": "airable Podcasts", "album": "A podcast"},
                "activeResource": {"codec": "MP3", "sampleFrequency": 44100, "bitsPerSample": 16},
            },
        },
        "status": {"duration": duration_ms},
    }


async def test_a_podcast_episode_waits_for_its_length(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    """On an H150 the event of an episode had `duration` null while the media player had 1830 s."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _episode(0))
    await hass.async_block_till_done()
    assert fired == []  # waits for the length
    fake.push("player:player/data", _episode(1830000))
    await hass.async_block_till_done()
    assert [(e["title"], e["album"], e["duration"]) for e in fired] == [("An episode", "A podcast", 1830)]
    await _later(hass, 2)
    assert len(fired) == 1


async def test_a_station_name_before_the_report_says_radio_is_no_track(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    """On an H150 a play queue went on from a NAS track to NPO Klassiek: the first report had only the
    station name as its title and did not say radio yet, and it fired an event."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas("One", "Album", "FLAC"))
    await hass.async_block_till_done()
    fake.push(
        "player:player/data",
        {
            "state": "playing",
            "mediaRoles": {"id": "station-k", "title": "NPO Klassiek"},
            "trackRoles": {"title": "NPO Klassiek", "mediaData": {"metaData": {"serviceName": "Airable"}}},
        },
    )
    await hass.async_block_till_done()
    await _later(hass, 2)
    fake.push("player:player/data", _radio_song("Dun, Thomas van - Mokum", station="NPO Klassiek"))
    await hass.async_block_till_done()
    assert [e["title"] for e in fired] == ["One", "Mokum"]


async def test_a_radio_title_with_broken_accents_fires_repaired(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    """0.9: UTF-8 read as Latin-1 ("CafÃ©") is repaired before the event fires."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _radio_song("Bj\u00c3\u00b6rk - Jo\u00c3\u00a9ga"))
    await hass.async_block_till_done()
    assert [(e["artist"], e["title"]) for e in fired] == [("Bj\u00f6rk", "Jo\u00e9ga")]
    assert hass.states.get("media_player.hegel_h150").attributes["media_title"] == "Jo\u00e9ga"
