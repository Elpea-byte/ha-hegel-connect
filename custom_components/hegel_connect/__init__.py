"""Hegel Connect: local push integration for Hegel H150, H200, H400 and H600.

Unofficial; not affiliated with Hegel Music Systems AS.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .api import HegelClient
from .const import CACHE_STORAGE_VERSION, CONF_SOURCE_NAMES, DOMAIN, PLATFORMS, VOLUMES_STORAGE_VERSION
from .coordinator import HegelCoordinator

type HegelConfigEntry = ConfigEntry[HegelCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: HegelConfigEntry) -> bool:
    """Set up an amplifier from a config entry."""
    client = HegelClient(entry.data[CONF_HOST], async_get_clientsession(hass))
    coordinator = HegelCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, coordinator.async_listen(), f"hegel_connect_listen_{entry.entry_id}")
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HegelConfigEntry) -> bool:
    """Unload; the background listener is cancelled automatically."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: HegelConfigEntry) -> None:
    """The amplifier is removed: take the saved volumes and the saved copy of its inputs (see coordinator) along."""
    await Store(hass, VOLUMES_STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.volumes").async_remove()
    await Store(hass, CACHE_STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.cache").async_remove()


async def _async_entry_updated(hass: HomeAssistant, entry: HegelConfigEntry) -> None:
    """Options changed: show hidden inputs at once; a new input name reloads.

    Hiding needs no reload. A renamed input does: the start volume entities carry the input's name,
    which Home Assistant only reads when an entity is added.
    """
    if (coordinator := getattr(entry, "runtime_data", None)) is None:
        return
    if dict(entry.options.get(CONF_SOURCE_NAMES) or {}) != coordinator.names_at_setup:
        hass.config_entries.async_schedule_reload(entry.entry_id)
        return
    coordinator.async_update_listeners()
