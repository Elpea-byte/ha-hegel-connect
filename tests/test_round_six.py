"""What the H150 round of 1 December 2026 (dev 6732191) showed, as tests.

- A station played from *Recently played* reports the history list instead of the station: no name, so its
  name and programme names looked like songs. The name is read once from the station's own path.
- A podcast episode played from its list reports its length in its resource before the status has it.
- A change of auto standby from another app is pushed by the amplifier.
- Music cast with a title and an artist is a song, unlike a text-to-speech message.

The retest of 1d64b31 the same day passed all four, and showed a NAS track whose event came without its codec:
the sample rate and bit depth (so the quality) arrived before the codec. The round of 9d9d68e passed, and showed a
large NAS folder that did not open in the media browser within the usual 10 seconds.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.hegel_connect.api import PATH_MAX_IDLE_TIME, PlayerData

from .conftest import FakeHegel

EVENT = "event.hegel_h150_now_playing"
STATION_PATH = "airable:radio/npo-klassiek"


async def _setup(hass: HomeAssistant, config_entry, *enable: tuple[str, str]) -> None:
    """Set up, with (disabled by default) entities enabled as a user who switched them on."""
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for key, domain in enable:
        registry.async_get_or_create(
            domain,
            "hegel_connect",
            f"{config_entry.unique_id}_{key}",
            config_entry=config_entry,
            suggested_object_id=f"hegel_h150_{key}",
            translation_key=key,
        )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


@pytest.fixture
def fired(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The data of every event the now-playing entity fires (a new event changes its state)."""
    seen: list[dict[str, Any]] = []

    @callback
    def _changed(event) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if event.data["entity_id"] == EVENT and old and new and old.state != new.state:
            seen.append(dict(new.attributes))

    hass.bus.async_listen("state_changed", _changed)
    return seen


async def _later(hass: HomeAssistant, seconds: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


def _from_history(title: str) -> dict[str, Any]:
    """A station played from Recently played, as an H150 reports it: the history list has no name."""
    return {
        "state": "playing",
        "mediaRoles": {"type": "container", "path": "playhistory:", "containerPlayable": True},
        "trackRoles": {
            "title": title,
            "path": STATION_PATH,
            "mediaData": {
                "metaData": {"serviceName": "airable Radio", "radioStation": True},
                "activeResource": {"codec": "MP3", "sampleFrequency": 48000, "bitsPerSample": 16},
            },
        },
    }


async def test_a_station_from_the_history_gets_its_name(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    FakeHegel.raw[STATION_PATH] = {"type": "container", "title": "NPO Klassiek", "audioType": "audioBroadcast"}
    await _setup(hass, config_entry, ("now_playing", "event"))
    fake = fake_hegel[-1]
    for title in ("NPO Klassiek", "NPO Klassiek - De Klassieken - AVROTROS"):
        fake.push("player:player/data", _from_history(title))
        await hass.async_block_till_done()
    await _later(hass, 2)
    assert fired == []  # the station name and a programme are no songs
    fake.push("player:player/data", _from_history("Trevor Duncan - The Girl From Corsica"))
    await hass.async_block_till_done()
    assert [(e["artist"], e["title"], e["station"]) for e in fired] == [
        ("Trevor Duncan", "The Girl From Corsica", "NPO Klassiek")
    ]
    assert hass.states.get("media_player.hegel_h150").attributes["media_channel"] == "NPO Klassiek"


async def test_the_station_name_is_read_once(hass: HomeAssistant, fake_hegel, config_entry, monkeypatch) -> None:
    reads: list[str] = []

    async def get_raw(self, path: str, roles: str = "@all") -> dict:
        reads.append(path)
        return {"title": "NPO Klassiek"}

    monkeypatch.setattr(FakeHegel, "get_raw", get_raw)
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    for title in ("NPO Klassiek", "A - B", "C - D"):
        fake.push("player:player/data", _from_history(title))
        await hass.async_block_till_done()
    assert reads == [STATION_PATH]


async def test_a_station_name_that_cannot_be_read_is_not_asked_again(
    hass: HomeAssistant, fake_hegel, config_entry, fired, monkeypatch
) -> None:
    from custom_components.hegel_connect.api import HegelError

    reads: list[str] = []

    async def refused(self, path: str, roles: str = "@all") -> dict:
        reads.append(path)
        raise HegelError("getData 500")

    monkeypatch.setattr(FakeHegel, "get_raw", refused)
    await _setup(hass, config_entry, ("now_playing", "event"))
    fake = fake_hegel[-1]
    fake.push("player:player/data", _from_history("A - B"))
    fake.push("player:player/data", _from_history("C - D"))
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert reads == [STATION_PATH]
    # Without a name the song still fires after the wait.
    assert [e["title"] for e in fired] == ["D"]


def test_the_length_comes_from_the_resource_first() -> None:
    """A podcast episode from its list on an H150: the resource has the length before the status."""
    resource = {"codec": "MP3", "duration": 1799000}
    assert PlayerData({"trackRoles": {"mediaData": {"activeResource": resource}}}).duration == 1799
    listed = {"trackRoles": {"mediaData": {"resources": [{"duration": 4554000}]}}, "status": {"duration": 0}}
    assert PlayerData(listed).duration == 4554
    assert PlayerData({"status": {"duration": 30000}}).duration == 30
    assert PlayerData({"trackRoles": {"mediaData": {"resources": [{"duration": True}]}}}).duration is None
    assert PlayerData({}).duration is None


async def test_auto_standby_changed_elsewhere_shows_at_once(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry, ("auto_standby", "select"))
    entity = "select.hegel_h150_auto_standby"
    assert hass.states.get(entity).state == "off"
    fake = fake_hegel[-1]
    fake.push(PATH_MAX_IDLE_TIME, {"type": "i32_", "i32_": 1200})
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == "20_min"
    fake.push(PATH_MAX_IDLE_TIME, {"type": "string_", "string_": "x"})  # not a number: ignored
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == "20_min"


def _cast(title: str | None, artist: str | None) -> dict[str, Any]:
    meta: dict[str, Any] = {"serviceName": "Casting Default Media Receiver"}
    if artist:
        meta["artist"] = artist
    track: dict[str, Any] = {"mediaData": {"metaData": meta}}
    if title:
        track["title"] = title
    return {"state": "playing", "mediaRoles": {"id": "cast"}, "trackRoles": track}


def test_a_cast_message_and_cast_music() -> None:
    assert PlayerData(_cast("Google Cast", None)).is_cast_message
    assert PlayerData(_cast("Hello", None)).is_cast_message  # text without an artist
    assert PlayerData(_cast(None, None)).is_cast_message
    music = PlayerData(_cast("Testnummer", "Testartiest"))
    assert music.is_cast_receiver
    assert not music.is_cast_message


async def test_music_cast_with_its_details_fires(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry, ("now_playing", "event"))
    fake = fake_hegel[-1]
    fake.push("player:player/data", _cast("Google Cast", None))
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert fired == []
    fake.push("player:player/data", _cast("Testnummer", "Testartiest"))
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert [(e["title"], e["artist"]) for e in fired] == [("Testnummer", "Testartiest")]


def _nas_track(codec: str | None) -> dict[str, Any]:
    """A NAS track as an H150 reported it in the retest: the format (so Hi-Res) first, the codec name a moment later."""
    resource: dict[str, Any] = {"mimeType": "audio/flac", "sampleFrequency": 192000, "bitsPerSample": 24}
    if codec:
        resource["shortCodec"] = codec
    return {
        "state": "playing",
        "mediaRoles": {"id": "nas-1"},
        "trackRoles": {
            "title": "The Birth Of A Band",
            "mediaData": {"metaData": {"serviceName": "UPnP", "album": "Album"}, "activeResource": resource},
        },
        "status": {"duration": 175000},
    }


async def test_a_nas_track_waits_for_its_codec(hass: HomeAssistant, fake_hegel, config_entry, fired) -> None:
    await _setup(hass, config_entry, ("now_playing", "event"))
    fake = fake_hegel[-1]
    fake.push("player:player/data", _nas_track(None))
    await hass.async_block_till_done()
    assert fired == []  # Hi-Res is known, the codec is not yet
    fake.push("player:player/data", _nas_track("FLAC"))
    await hass.async_block_till_done()
    assert [(e["codec"], e["audio_quality"], e["duration"]) for e in fired] == [("FLAC", "hi_res", 175)]
    await _later(hass, 2)
    assert len(fired) == 1


async def test_a_track_without_a_codec_still_fires_after_the_wait(
    hass: HomeAssistant, fake_hegel, config_entry, fired
) -> None:
    """Cast and some media servers never report a codec: the event fires after EVENT_SETTLE anyway."""
    await _setup(hass, config_entry, ("now_playing", "event"))
    fake_hegel[-1].push("player:player/data", _nas_track(None))
    await hass.async_block_till_done()
    await _later(hass, 2)
    assert [(e["codec"], e["audio_quality"]) for e in fired] == [(None, "hi_res")]


async def test_the_client_passes_a_longer_timeout_for_a_folder(monkeypatch) -> None:
    from custom_components.hegel_connect.api import HegelClient

    seen: list[float | None] = []

    async def request(self, method, endpoint, *, params=None, payload=None, timeout=None):
        seen.append(timeout)
        return {"rows": []}

    monkeypatch.setattr(HegelClient, "_request", request)
    client = HegelClient("192.0.2.10", None)  # type: ignore[arg-type]
    await client.get_rows("upnp:folder", 0, 100, timeout=30)
    await client.get_rows("upnp:folder")
    assert seen == [30, None]  # None: the usual request timeout


async def test_browsing_a_folder_waits_longer(
    hass: HomeAssistant, fake_hegel, config_entry, hass_ws_client, monkeypatch
) -> None:
    from custom_components.hegel_connect.media_player import BROWSE_TIMEOUT

    from .test_media_player import ALBUM, _browse, _library

    timeouts: list[float | None] = []
    plain = FakeHegel.get_rows

    async def get_rows(self, path: str, start: int = 0, count: int = 50, timeout: float | None = None) -> dict:
        if path == ALBUM:
            timeouts.append(timeout)
        return await plain(self, path, start, count, timeout)

    monkeypatch.setattr(FakeHegel, "get_rows", get_rows)
    _library()
    await _setup(hass, config_entry)
    album = await _browse(hass, await hass_ws_client(hass), ALBUM)
    assert album["title"] == "Best of"
    assert timeouts and set(timeouts) == {BROWSE_TIMEOUT}
