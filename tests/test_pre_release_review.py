"""0.8, from a code review before the release (automated tests only; nothing here was tried on an H150 yet).

- Auto standby: a push back to a value the amplifier pushed before (changed back in the Hegel app) is shown at
  once, and a value set in Home Assistant is not undone by an old push on an unrelated update.
- Cast music (a title and an artist through Cast's receiver) counts as a listening session like any service,
  so *play* resumes it instead of Spotify or the station that played before; a Cast message still does not.
- A station name that could not be read is not asked again on every report, but is after a reconnect.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import DOMAIN as MP_DOMAIN
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.hegel_connect.api import PATH_MAX_IDLE_TIME, HegelError

from .conftest import FakeHegel

PLAYER = "media_player.hegel_h150"
STANDBY = "select.hegel_h150_auto_standby"
STATION_PATH = "airable:radio/npo-klassiek"


async def _setup(hass: HomeAssistant, config_entry, *enable: tuple[str, str]) -> None:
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


# ------------------------------------------------------------------ auto standby pushes


def _idle(seconds: int) -> dict[str, Any]:
    return {"type": "i32_", "i32_": seconds}


async def _push(hass: HomeAssistant, fake: FakeHegel, path: str, value: Any) -> None:
    fake.push(path, value)
    await hass.async_block_till_done()


async def _reconnect(hass: HomeAssistant, config_entry) -> None:
    coordinator = config_entry.runtime_data
    await coordinator._async_connection_lost("test")
    await hass.async_block_till_done()
    coordinator.connected = True
    coordinator.async_update_listeners()
    await hass.async_block_till_done()


async def test_auto_standby_follows_every_push(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry, ("auto_standby", "select"))
    fake = fake_hegel[-1]
    # 1. The value read at the start is not overwritten by an unrelated update.
    assert hass.states.get(STANDBY).state == "off"
    await _push(hass, fake, "player:volume", {"type": "i32_", "i32_": 12})
    assert hass.states.get(STANDBY).state == "off"
    # 2. A push shows at once.
    await _push(hass, fake, PATH_MAX_IDLE_TIME, _idle(600))
    assert hass.states.get(STANDBY).state == "10_min"
    # 3. Set in Home Assistant, not echoed by the amplifier: an unrelated update does not undo it.
    await hass.services.async_call(
        SELECT_DOMAIN, "select_option", {ATTR_ENTITY_ID: STANDBY, "option": "20_min"}, blocking=True
    )
    assert hass.states.get(STANDBY).state == "20_min"
    await _push(hass, fake, "player:volume", {"type": "i32_", "i32_": 13})
    assert hass.states.get(STANDBY).state == "20_min"
    # 4. Changed back in the Hegel app to the value pushed before: still a new push.
    await _push(hass, fake, PATH_MAX_IDLE_TIME, _idle(600))
    assert hass.states.get(STANDBY).state == "10_min"


async def test_auto_standby_push_back_after_a_reconnect(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry, ("auto_standby", "select"))
    fake = fake_hegel[-1]
    await _push(hass, fake, PATH_MAX_IDLE_TIME, _idle(600))
    assert hass.states.get(STANDBY).state == "10_min"
    FakeHegel.idle_seconds = 1200  # changed while the connection was gone: the read after it has the new value
    await _reconnect(hass, config_entry)
    assert hass.states.get(STANDBY).state == "20_min"
    await _push(hass, fake, "player:volume", {"type": "i32_", "i32_": 12})
    assert hass.states.get(STANDBY).state == "20_min"  # the push from before the reconnect is old
    await _push(hass, fake, PATH_MAX_IDLE_TIME, _idle(600))
    assert hass.states.get(STANDBY).state == "10_min"


async def test_auto_standby_enabled_later_ignores_older_pushes(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """A push that came before the select was added is older than the value it reads itself."""
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _push(hass, fake, PATH_MAX_IDLE_TIME, _idle(600))
    FakeHegel.idle_seconds = 1200
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        SELECT_DOMAIN, "hegel_connect", f"{config_entry.unique_id}_auto_standby", config_entry=config_entry
    )
    registry.async_update_entity(entry.entity_id, disabled_by=None)
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    fake = fake_hegel[-1]
    await _push(hass, fake, "player:volume", {"type": "i32_", "i32_": 12})
    assert hass.states.get(entry.entity_id).state == "20_min"


# ------------------------------------------------------------------ Cast music and Cast messages


def _cast(state: str, title: str | None = None, artist: str | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {"serviceName": "Casting Default Media Receiver"}
    if artist:
        meta["artist"] = artist
    return {
        "state": state,
        "mediaRoles": {"id": "cast"},
        "trackRoles": {"title": title or "Google Cast", "mediaData": {"metaData": meta}},
    }


def _spotify() -> dict[str, Any]:
    return {"state": "playing", "trackRoles": {"title": "Song", "mediaData": {"metaData": {"serviceName": "Spotify"}}}}


def _radio() -> dict[str, Any]:
    return {
        "state": "playing",
        "mediaRoles": {"id": "fav-1"},
        "trackRoles": {"title": "Qmusic", "mediaData": {"metaData": {"serviceName": "Airable", "radioStation": True}}},
    }


async def _play(hass: HomeAssistant) -> None:
    await hass.services.async_call(MP_DOMAIN, "media_play", {ATTR_ENTITY_ID: PLAYER}, blocking=True)


async def test_play_resumes_paused_cast_music_after_spotify(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _spotify())
    fake.push("player:player/data", _cast("playing", "Testnummer", "Testartiest"))
    fake.push("player:player/data", _cast("paused", "Testnummer", "Testartiest"))
    await hass.async_block_till_done()
    assert config_entry.runtime_data.data.last_service == "Casting Default Media Receiver"
    fake.calls.clear()
    await _play(hass)
    # A paused stream is resumed the way the web client does it (pause is a toggle), not Spotify.
    assert fake.calls == [("control", "pause")]


async def test_play_resumes_paused_cast_music_after_radio(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _radio())
    fake.push("player:player/data", _cast("playing", "Testnummer", "Testartiest"))
    fake.push("player:player/data", _cast("paused", "Testnummer", "Testartiest"))
    await hass.async_block_till_done()
    assert config_entry.runtime_data.data.last_radio_id is None
    fake.calls.clear()
    await _play(hass)
    assert fake.calls == [("control", "pause")]


async def test_a_full_read_during_cast_music_forgets_the_station(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _radio())
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data
    assert coordinator.data.last_radio_id == "fav-1"
    fake.values["player:player/data"] = _cast("playing", "Testnummer", "Testartiest")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator.data.last_radio_id is None


async def test_a_cast_message_still_keeps_spotify_and_the_station(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("player:player/data", _radio())
    fake.push("player:player/data", _spotify())
    fake.push("player:player/data", _cast("buffering"))  # text-to-speech: no title, no artist
    await hass.async_block_till_done()
    data = config_entry.runtime_data.data
    assert data.last_service == "Spotify"
    fake.calls.clear()
    await _play(hass)
    assert fake.calls == [("resume_spotify",)]


# ------------------------------------------------------------------ station names that could not be read


def _from_history(title: str) -> dict[str, Any]:
    return {
        "state": "playing",
        "mediaRoles": {"type": "container", "path": "playhistory:", "containerPlayable": True},
        "trackRoles": {
            "title": title,
            "path": STATION_PATH,
            "mediaData": {"metaData": {"serviceName": "airable Radio", "radioStation": True}},
        },
    }


async def test_a_failed_station_name_is_read_again_after_a_reconnect(
    hass: HomeAssistant, fake_hegel, config_entry, monkeypatch
) -> None:
    reads: list[str] = []
    answer: dict[str, Any] = {"fail": True}

    async def get_raw(self, path: str, roles: str = "@all") -> dict:
        reads.append(path)
        if answer["fail"]:
            raise HegelError("getData 500")
        return {"title": "NPO Klassiek"}

    monkeypatch.setattr(FakeHegel, "get_raw", get_raw)
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    await _push(hass, fake, "player:player/data", _from_history("A - B"))
    await _push(hass, fake, "player:player/data", _from_history("C - D"))
    assert reads == [STATION_PATH]  # not asked again on the next report
    answer["fail"] = False
    await _reconnect(hass, config_entry)
    await _push(hass, fake, "player:player/data", _from_history("E - F"))
    assert reads == [STATION_PATH, STATION_PATH]
    assert hass.states.get(PLAYER).attributes["media_channel"] == "NPO Klassiek"


async def test_the_station_reads_stay_bounded(hass: HomeAssistant, fake_hegel, config_entry, monkeypatch) -> None:
    from custom_components.hegel_connect.const import RADIO_PATHS_KEPT

    async def refused(self, path: str, roles: str = "@all") -> dict:
        raise HegelError("getData 500")

    monkeypatch.setattr(FakeHegel, "get_raw", refused)
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    for number in range(RADIO_PATHS_KEPT + 5):
        state = coordinator.data
        state.apply_event(
            "player:player/data",
            {
                **_from_history("A - B"),
                "trackRoles": {**_from_history("A - B")["trackRoles"], "path": f"airable:radio/{number}"},
            },
        )
        coordinator._read_station_name(state)
    await hass.async_block_till_done()
    assert len(coordinator._station_reads) == RADIO_PATHS_KEPT
    assert "airable:radio/0" not in coordinator._station_reads  # the oldest went first


# ------------------------------------------------------------------ debug lines around a track change


async def test_a_track_change_and_its_play_time_are_logged_at_debug(
    hass: HomeAssistant, fake_hegel, config_entry, caplog
) -> None:
    """From the H150 round of 641dc29: a report about the position needs to show what the amplifier answered."""
    import logging

    caplog.set_level(logging.DEBUG, logger="custom_components.hegel_connect.coordinator")
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    track = {
        "state": "playing",
        "trackRoles": {"title": "04 - Something", "mediaData": {"metaData": {"serviceName": "UPnP"}}},
        "status": {"duration": 183000},
    }
    await _push(hass, fake, "player:player/data", track)
    assert "Track changed:" in caplog.text
    assert "'04 - Something'" in caplog.text
    assert "Play time read:" in caplog.text
    caplog.clear()
    await _push(hass, fake, "player:player/data", {**track, "state": "paused"})
    assert "Track changed:" not in caplog.text  # the same track: no line
