"""Media player commands and browsing paths that the other tests do not reach (0.8 coverage round).

Each test checks behaviour the user sees: the command sent to the amplifier, or the error shown.
"""

from __future__ import annotations

from homeassistant.components.media_player import DOMAIN as MP_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.hegel_connect.api import PATH_USB, HegelError

from .conftest import FakeHegel

ENTITY = "media_player.hegel_h150"


async def _setup(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def _call(hass: HomeAssistant, service: str, **data) -> None:
    await hass.services.async_call(MP_DOMAIN, service, {ATTR_ENTITY_ID: ENTITY, **data}, blocking=True)


async def _browse(hass: HomeAssistant, ws_client, content_id: str | None = None) -> dict:
    ws = await ws_client(hass)
    message = {"id": 1, "type": "media_player/browse_media", "entity_id": ENTITY}
    if content_id is not None:
        message |= {"media_content_id": content_id, "media_content_type": "hegel_path"}
    await ws.send_json(message)
    return await ws.receive_json()


@pytest.mark.parametrize(
    ("service", "data", "call"),
    [
        ("turn_on", {}, ("power_on",)),
        ("turn_off", {}, ("power_off",)),
        ("volume_mute", {"is_volume_muted": True}, ("set_mute", True)),
        ("media_next_track", {}, ("control", "next")),
        ("media_previous_track", {}, ("control", "previous")),
    ],
)
async def test_commands_reach_the_amplifier(
    hass: HomeAssistant, fake_hegel, config_entry, service: str, data: dict, call: tuple
) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    # Next and previous are only offered while the streamer allows them.
    fake.push("player:player/data", {"state": "playing", "controls": {"next_": True, "previous": True}})
    await hass.async_block_till_done()
    await _call(hass, service, **data)
    assert call in fake.calls


async def test_no_volume_on_an_input_with_fixed_volume(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry)
    fake = fake_hegel[-1]
    fake.push("settings:/hegel/volumeType", {"type": "i32_", "i32_": 1})
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "volume_set", volume_level=0.2)
    assert err.value.translation_key == "fixed_volume"
    assert not [c for c in fake.calls if c[0] == "set_volume"]


@pytest.mark.parametrize("media_id", ["root", "favorites", "ui:/upnp", PATH_USB])
async def test_folders_that_cannot_play_say_so(hass: HomeAssistant, fake_hegel, config_entry, media_id: str) -> None:
    await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "play_media", media_content_type="hegel_path", media_content_id=media_id)
    assert err.value.translation_key == "not_playable"


async def test_the_root_shows_usb_only_when_something_is_on_it(
    hass: HomeAssistant, fake_hegel, config_entry, hass_ws_client
) -> None:
    FakeHegel.rows[PATH_USB] = {"rows": [{"type": "container", "path": f"{PATH_USB}/music", "title": "Music"}]}
    await _setup(hass, config_entry)
    reply = await _browse(hass, hass_ws_client)
    assert "USB" in [child["title"] for child in reply["result"]["children"]]
    FakeHegel.rows[PATH_USB] = {"rows": [{"type": "action", "path": f"{PATH_USB}/scan", "title": "Scan"}]}
    reply = await _browse(hass, hass_ws_client)
    assert "USB" not in [child["title"] for child in reply["result"]["children"]]


async def test_the_favorites_folder_is_found_on_the_amplifier(
    hass: HomeAssistant, fake_hegel, config_entry, hass_ws_client
) -> None:
    FakeHegel.rows["airable:fav"] = {
        "rows": [
            {
                "type": "container",
                "containerPlayable": True,
                "audioType": "audioBroadcast",
                "path": "airable:fav/qmusic",
                "title": "Qmusic",
            }
        ],
        "roles": {"title": "Favorites"},
    }
    await _setup(hass, config_entry)
    reply = await _browse(hass, hass_ws_client, "favorites")
    assert [child["title"] for child in reply["result"]["children"]] == ["Qmusic"]


async def test_a_folder_the_amplifier_refuses_shows_an_error(
    hass: HomeAssistant, fake_hegel, config_entry, hass_ws_client, monkeypatch
) -> None:
    async def refused(self, path: str, start: int = 0, count: int = 50, timeout: float | None = None) -> dict:
        raise HegelError("getRows 500")

    await _setup(hass, config_entry)
    monkeypatch.setattr(FakeHegel, "get_rows", refused)
    reply = await _browse(hass, hass_ws_client, "upnp:/uuid:x/folder")
    assert not reply["success"]
    assert "getRows 500" in reply["error"]["message"]


async def test_a_large_folder_is_read_in_pages(hass: HomeAssistant, fake_hegel, config_entry, hass_ws_client) -> None:
    tracks = [{"type": "audio", "path": f"upnp:/lib/{n}", "title": f"Track {n}"} for n in range(250)]
    FakeHegel.rows["upnp:/lib"] = {"rows": tracks, "roles": {"title": "Library"}}
    await _setup(hass, config_entry)
    reply = await _browse(hass, hass_ws_client, "upnp:/lib")
    assert len(reply["result"]["children"]) == 250
