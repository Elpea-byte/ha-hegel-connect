"""0.8: the saved copy of the inputs, volume range and firmware lives in its own Store.

It moved from the config entry (one-time migration), is read again when the amplifier answers after a
start without it (or after it was gone), and is removed with the entry.
"""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hegel_connect.const import DOMAIN

from .conftest import FakeHegel

PLAYER = "media_player.hegel_h150"
# Older versions kept this in the config entry.
OLD_CACHE = {
    "sources": [[1, "Network"], [2, "RCA"], [3, "XLR"]],
    "volume_max": 100,
    "firmware": "1100.0001",
}


def _firmware(hass: HomeAssistant, entry: MockConfigEntry) -> str | None:
    registry = dr.async_get(hass)
    [device] = dr.async_entries_for_config_entry(registry, entry.entry_id)
    return device.sw_version


def _key(entry: MockConfigEntry) -> str:
    return f"{DOMAIN}.{entry.entry_id}.cache"


def _entry(**data: Any) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Hegel H150",
        unique_id="00000000-0000-0000-0000-000000000000",
        data={"host": "192.0.2.10", "model": "H150", **data},
    )


async def _connect(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The amplifier answers again; the listener (in the background) connects."""
    FakeHegel.reachable = True
    coordinator = entry.runtime_data
    coordinator.request_reconnect()
    for _ in range(100):
        if coordinator.connected and not coordinator.started_offline:
            break
        await asyncio.sleep(0)
    await hass.async_block_till_done()


async def test_the_copy_is_saved_in_its_own_store(hass: HomeAssistant, fake_hegel, hass_storage: dict) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    saved = hass_storage[_key(entry)]["data"]
    assert saved["sources"] == [[s.index, s.name] for s in entry.runtime_data.sources]
    assert saved["firmware"] == "1205.1011"
    assert "cache" not in entry.data


async def test_the_old_copy_in_the_entry_moves_to_the_store_once(
    hass: HomeAssistant, fake_hegel, hass_storage: dict
) -> None:
    """Started without the amplifier right after the update: the old copy is used, then moved."""
    entry = _entry(cache=OLD_CACHE)
    entry.add_to_hass(hass)
    FakeHegel.reachable = False
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(PLAYER).attributes["source_list"] == ["Network", "RCA", "XLR"]
    assert "cache" not in entry.data
    assert hass_storage[_key(entry)]["data"] == OLD_CACHE


async def test_after_a_start_without_the_amplifier_its_inputs_and_firmware_are_read_again(
    hass: HomeAssistant, fake_hegel, hass_storage: dict
) -> None:
    entry = _entry()
    hass_storage[_key(entry)] = {"version": 1, "key": _key(entry), "data": OLD_CACHE}
    entry.add_to_hass(hass)
    FakeHegel.reachable = False
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    first = entry.runtime_data
    assert first.started_offline
    assert _firmware(hass, entry) == "1100.0001"

    await _connect(hass, entry)
    assert _firmware(hass, entry) == "1205.1011"  # what the amplifier reports now
    saved = hass_storage[_key(entry)]["data"]
    assert saved["firmware"] == "1205.1011"
    assert len(saved["sources"]) > 3
    # The inputs changed (the recording has nine): reloaded once, so the entities match them.
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not first
    assert len(hass.states.get(PLAYER).attributes["source_list"]) > 3


async def test_the_same_inputs_need_no_reload(hass: HomeAssistant, fake_hegel, hass_storage: dict) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    FakeHegel.reachable = False
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    first = entry.runtime_data
    await _connect(hass, entry)
    assert entry.runtime_data is first
    assert not first.started_offline


async def test_removing_the_entry_removes_the_copy(hass: HomeAssistant, fake_hegel, hass_storage: dict) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _key(entry) in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _key(entry) not in hass_storage


async def test_a_failed_firmware_read_keeps_the_known_version(
    hass: HomeAssistant, fake_hegel, hass_storage: dict, monkeypatch
) -> None:
    """firmware() gives None when its read fails; that must not empty the version on the device."""
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    FakeHegel.reachable = False
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def no_firmware(self) -> None:
        return None

    monkeypatch.setattr(FakeHegel, "firmware", no_firmware)
    await _connect(hass, entry)
    assert entry.runtime_data.firmware == "1205.1011"
    assert _firmware(hass, entry) == "1205.1011"
    assert hass_storage[_key(entry)]["data"]["firmware"] == "1205.1011"
