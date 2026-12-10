"""Push-driven coordinator: one long-poll connection per amplifier."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from datetime import datetime
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    NETWORK_SOURCE_NAME,
    PATH_PLAYER,
    PATH_SOURCE,
    PATH_VOLUME,
    HegelClient,
    HegelConnectionError,
    HegelError,
    HegelQueueLost,
    HegelSource,
    HegelState,
)
from .const import (
    BACKOFF_MAX,
    BACKOFF_START,
    CACHE_KEY,
    CACHE_STORAGE_VERSION,
    CONF_HIDDEN_SOURCES,
    CONF_SOURCE_NAMES,
    DEFAULT_MAX_VOLUME,
    DOMAIN,
    FAVORITES_INTERVAL,
    FAVORITES_RETRIES,
    FAVORITES_RETRY_DELAY,
    POLL_TIMEOUT,
    POWER_ON_WAIT,
    RADIO_PATHS_KEPT,
    SOURCE_ATTEMPTS,
    SOURCE_VERIFY_WAIT,
    UNREACHABLE_ISSUE_AFTER,
    VOLUMES_SAVE_DELAY,
    VOLUMES_STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

# Seconds after a seek before the position is read back (the amplifier buffers first).
SEEK_CHECK_DELAY = 2.5


def queue_lost_delay(lost: int) -> float:
    """Wait before subscribing again after the event queue was lost ``lost`` times in a row.

    The first time at once (normal after a reboot of the amplifier), then
    BACKOFF_START, doubling up to BACKOFF_MAX.
    """
    if lost <= 1:
        return 0
    return float(min(BACKOFF_START * 2 ** (lost - 2), BACKOFF_MAX))


class HegelCoordinator(DataUpdateCoordinator[HegelState]):
    """Keeps the amplifier state up to date via the event queue (no polling)."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: HegelClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {client.host}",
            update_interval=None,  # push, see async_listen
        )
        self.client = client
        # The input names from the options when this entry was set up; a change reloads (see __init__).
        self.names_at_setup: dict[str, str] = dict(entry.options.get(CONF_SOURCE_NAMES) or {})
        self.sources: list[HegelSource] = []
        self.volume_max = 100
        self.firmware: str | None = None
        self.started_offline = False
        self.favorites: list[dict[str, str | None]] = []
        # Volume ceiling, set by the "Maximum volume" number entity.
        self.max_volume = DEFAULT_MAX_VOLUME
        self.connected = False
        # True until the first state read (the one at setup) has been tried.
        self._first_read = True
        # Optional volume per input; all off by default, so nothing changes unless you set it:
        # a start volume per input index (0 = off) and "remember the last volume of each input".
        self.start_volumes: dict[int, int] = {}
        self.remember_volume = False
        self.last_volumes: dict[int, int] = {}
        # Inputs seen with fixed volume (learned when you switch to them); a start volume does nothing there.
        self.fixed_inputs: set[int] = set()
        self._volume_store: Store[dict[str, Any]] = Store(
            hass, VOLUMES_STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.volumes"
        )
        # The inputs, volume range and firmware as read last, to start while the amplifier is off at the mains.
        self._cache_store: Store[dict[str, Any]] = Store(
            hass, CACHE_STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.cache"
        )
        self._cache: dict[str, Any] = {}
        # Read the inputs, volume range and firmware again when the amplifier answers (after a start from the
        # saved copy, or after it was gone: a firmware update restarts it).
        self._static_stale = False
        # Radio started from Home Assistant by path (search, media browser): (path, radio id before it).
        # Once the amplifier reports the new station, its id is bound to that path, so *play* after a
        # stop can start it again like a favorite. At most RADIO_PATHS_KEPT ids are kept.
        self._started_radio: tuple[str, str | None] | None = None
        self.radio_paths: dict[str, str] = {}
        # Station paths whose name is being read or could not be read (see _read_station_name).
        # Station paths whose name is being read or could not be read on this connection: not asked again on
        # every report. Insertion-ordered, at most RADIO_PATHS_KEPT, and emptied when the connection is lost.
        self._station_reads: dict[str, None] = {}
        # Favorites read again after a start that gave none (see async_refresh_favorites).
        self._favorites_retries = 0
        self._favorites_retry: Callable[[], None] | None = None
        self._favorites_read = False  # a list (even an empty one) was accepted once
        # Repair issue when the amplifier has not answered for a long time (see _watch_unreachable).
        self._unreachable_timer: Callable[[], None] | None = None
        # Set by a refresh (homeassistant.update_entity) while the listener waits to reconnect.
        self._reconnect_now = asyncio.Event()
        # Pending position check after a seek (cancel callback), see position_seeked().
        self._seek_check: Callable[[], None] | None = None

    async def _async_setup(self) -> None:
        """Read the static facts; fall back to the copy saved at the last start.

        Off at the mains (e.g. a power strip switched off at night) while Home
        Assistant starts: set up from the saved copy, show the amplifier as
        unavailable and let the listener connect as soon as it is back.
        """
        await self._async_load_cache()
        try:
            self.sources = await self.client.sources()
            self.volume_max = await self.client.volume_max()
            self.firmware = await self.client.firmware()
        except HegelConnectionError as err:
            if not self._use_cache():
                raise UpdateFailed(str(err)) from err
            _LOGGER.info("Hegel at %s not reachable; starting from saved data", self.client.host)
        except HegelError as err:
            raise UpdateFailed(str(err)) from err
        else:
            await self._async_save_cache()
            await self.async_refresh_favorites()
        # Also when started offline: the favorites are then read on connecting
        # (async_listen) and refreshed by this timer like normal.
        self.config_entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_favorites_tick, FAVORITES_INTERVAL)
        )
        self.config_entry.async_on_unload(self._cancel_seek_check)
        self.config_entry.async_on_unload(self._cancel_favorites_retry)
        self.config_entry.async_on_unload(self._clear_unreachable)
        if self.started_offline:
            self._watch_unreachable()
        saved = await self._volume_store.async_load()
        saved = saved or {}
        # Earlier dev versions saved the volumes alone, without the "volumes" key.
        volumes = saved.get("volumes", saved) if isinstance(saved.get("volumes", saved), dict) else {}
        self.last_volumes = {int(k): int(v) for k, v in volumes.items() if isinstance(v, int)}
        self.fixed_inputs = {int(i) for i in saved.get("fixed", []) if isinstance(i, int)}

    async def _async_favorites_tick(self, _now: datetime) -> None:
        """Periodic favorites refresh (only while connected; offline is skipped)."""
        if self.connected:
            await self.async_refresh_favorites()

    async def async_refresh_favorites(self, raise_errors: bool = False) -> None:
        """Re-read the radio favorites (they change only in the Hegel Control app).

        ``raise_errors``: for a press of the button, which tells the user when the amplifier refuses.
        """
        try:
            favorites = await self.client.favorites()
        except HegelError as err:
            _LOGGER.debug("Radio favorites not available: %s", err)
            self._retry_favorites()  # the last good list stays
            if raise_errors:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="command_failed",
                    translation_placeholders={"error": str(err)},
                ) from err
            return
        # Right after power-on the amplifier can answer before its cloud part is ready and give an empty list:
        # keep what is known and read again in a moment instead. Only when favorites were seen before or none
        # was read yet: an amplifier that really has none is not asked again and again.
        if not favorites and (self.favorites or not self._favorites_read) and self._retry_favorites():
            return
        self._favorites_read = True
        self._favorites_retries = 0
        self._cancel_favorites_retry()
        if favorites != self.favorites:
            self.favorites = favorites
            if self.data is not None:
                self.async_update_listeners()

    def _retry_favorites(self) -> bool:
        """Read the favorites again in a moment; False once the retries are used up (the answer then counts)."""
        if self._favorites_retries >= FAVORITES_RETRIES:
            self._favorites_retries = 0
            return False
        self._favorites_retries += 1
        if self._favorites_retry is None:

            async def _again(_now: datetime) -> None:
                self._favorites_retry = None
                if self.connected:
                    await self.async_refresh_favorites()
                else:
                    self._favorites_retries = 0  # gone again: reading on reconnect starts afresh

            self._favorites_retry = async_call_later(self.hass, FAVORITES_RETRY_DELAY, _again)
        return True

    # ------------------------------------------------------------ repair issue

    @property
    def _issue_id(self) -> str:
        return f"unreachable_{self.config_entry.entry_id}"

    def _watch_unreachable(self) -> None:
        """Gone: raise a repair issue if the amplifier still does not answer after UNREACHABLE_ISSUE_AFTER.

        Longer than a night or a weekend without power, so a power strip switched off at night raises none.
        """
        if self._unreachable_timer is not None:
            return

        @callback  # in the event loop: the issue registry may not be touched from another thread
        def _raise(_now: datetime) -> None:
            self._unreachable_timer = None
            if self.connected:
                return
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue_id,
                is_fixable=False,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="unreachable",
                translation_placeholders={
                    "name": self.config_entry.title,
                    "host": self.client.host,
                    "hours": str(round(UNREACHABLE_ISSUE_AFTER.total_seconds() / 3600)),
                },
            )

        self._unreachable_timer = async_call_later(self.hass, UNREACHABLE_ISSUE_AFTER, _raise)

    def _clear_unreachable(self) -> None:
        """Answering again (or unloaded): no timer, no issue."""
        if self._unreachable_timer is not None:
            self._unreachable_timer()
            self._unreachable_timer = None
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)

    def _cancel_favorites_retry(self) -> None:
        if self._favorites_retry is not None:
            self._favorites_retry()
            self._favorites_retry = None

    async def _async_load_cache(self) -> None:
        """Read the saved copy; once, move one that older versions kept in the config entry into the Store."""
        self._cache = await self._cache_store.async_load() or {}
        entry = self.config_entry
        if CACHE_KEY not in entry.data:
            return
        old = entry.data[CACHE_KEY]
        if not self._cache and isinstance(old, dict):
            self._cache = dict(old)
            await self._cache_store.async_save(self._cache)
        data = {key: value for key, value in entry.data.items() if key != CACHE_KEY}
        self.hass.config_entries.async_update_entry(entry, data=data)

    async def _async_save_cache(self) -> None:
        cache = {
            "sources": [[s.index, s.name] for s in self.sources],
            "volume_max": self.volume_max,
            "firmware": self.firmware,
        }
        if cache != self._cache:
            self._cache = cache
            await self._cache_store.async_save(cache)

    def _use_cache(self) -> bool:
        cache = self._cache
        if not cache or not cache.get("sources"):
            return False
        self.sources = [HegelSource(int(i), str(n)) for i, n in cache["sources"]]
        self.volume_max = int(cache.get("volume_max") or 100)
        self.firmware = cache.get("firmware")
        self.started_offline = self._static_stale = True
        return True

    async def _async_refresh_static(self) -> None:
        """The amplifier answers again: read the inputs, volume range and firmware it has now.

        New inputs (another firmware) reload the integration once, because entities are made per input;
        a new firmware version goes to the device. A failed read keeps what is known and tries next time.
        """
        try:
            sources = await self.client.sources()
            volume_max = await self.client.volume_max()
            firmware = await self.client.firmware()
        except HegelError as err:
            _LOGGER.debug("Inputs and firmware of %s not read again: %s", self.client.host, err)
            return
        self._static_stale = False
        reload = bool(sources) and [(s.index, s.name) for s in sources] != [(s.index, s.name) for s in self.sources]
        old_firmware = self.firmware
        self.sources = sources or self.sources
        self.volume_max = volume_max
        # firmware() gives None when that one read fails: keep the version that is known then.
        self.firmware = firmware = firmware or old_firmware
        self.started_offline = False
        await self._async_save_cache()
        if firmware != old_firmware:
            registry = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
                registry.async_update_device(device.id, sw_version=firmware)
        if reload:
            _LOGGER.info("Inputs of Hegel at %s changed; reloading", self.client.host)
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    async def _async_update_data(self) -> HegelState:
        # Every entity shares this refresh, so homeassistant.update_entity on any of them lands here.
        self.request_reconnect()
        first, self._first_read = self._first_read, False
        try:
            state = self._carry_over(await self.client.fetch_state())
        except HegelConnectionError as err:
            if self.started_offline or self.data is not None:
                # Not reachable: keep the last data; the entities are unavailable while connected is False.
                return self.data or HegelState()
            raise UpdateFailed(str(err)) from err
        except HegelError as err:
            raise UpdateFailed(str(err)) from err
        if first and not self.connected:
            # The first read at setup worked, so the amplifier answers: do not show the entities as
            # unavailable for the moment until the listener has subscribed. Only this first read:
            # a later one (update_entity) leaves "connected" to the listener, which also reads the
            # favorites when it connects.
            _LOGGER.info("Connected to Hegel at %s", self.client.host)
            self.connected = True
            self._clear_unreachable()
        return state

    def _carry_over(self, state: HegelState) -> HegelState:
        """Keep what a fresh read cannot know (the last streaming service)."""
        if self.data is not None and not state.last_service:
            state.last_service = self.data.last_service
        # The last station stays unless something else really plays (not a Cast message; cast music does count).
        something_else = state.player.state in ("playing", "paused") and not state.player.is_cast_message
        if self.data is not None and state.last_radio_id is None and not something_else:
            state.last_radio_id, state.last_radio_path = self.data.last_radio_id, self.data.last_radio_path
        self._read_station_name(state)
        return state

    def _read_station_name(self, state: HegelState) -> None:
        """Read the name of a station that plays without one, once per station.

        Seen on an H150: a station played from *Recently played* reports the history list instead of the
        station (no name), so the station name and its programme names looked like songs. The station's own
        path (the track path) gives the name.
        """
        player = state.player
        path = player.track_path
        if (
            not player.is_radio
            or player.station
            or not path
            or path in self.client.station_titles
            or path in self._station_reads
        ):
            return
        self._station_reads[path] = None
        while len(self._station_reads) > RADIO_PATHS_KEPT:
            self._station_reads.pop(next(iter(self._station_reads)))
        self.config_entry.async_create_task(self.hass, self._async_read_station_name(path))

    async def _async_read_station_name(self, path: str) -> None:
        try:
            data = await self.client.get_raw(path)
        except HegelError as err:
            _LOGGER.debug("Could not read the station name of %s: %s", path, err)
            return  # stays in _station_reads: not asked again on every report until the connection is lost
        title = data.get("title") if isinstance(data, dict) else None
        if not isinstance(title, str) or not title:
            return
        names = self.client.station_titles
        names[path] = title
        self._station_reads.pop(path, None)
        while len(names) > RADIO_PATHS_KEPT:
            names.pop(next(iter(names)))
        state = self.data
        if state is not None and state.player.track_path == path:
            state.player.known_station = title
            self.async_set_updated_data(state)

    def last_radio_path(self) -> str | None:
        """Path of the station that played last, if radio was the last thing played.

        A favorite, a station Home Assistant started by its path (search, media browser), or else the path the
        amplifier reported for the station (any station, also after a restart of Home Assistant).
        """
        radio_id = self.data.last_radio_id if self.data is not None else None
        if not radio_id or self.data is None:
            return None
        favorite = next((f["path"] for f in self.favorites if f["id"] == radio_id and f["path"]), None)
        return favorite or self.radio_paths.get(radio_id) or self.data.last_radio_path

    def radio_started(self, path: str) -> None:
        """Home Assistant started ``path`` (an internet radio path); bind it once the station plays."""
        self._started_radio = (path, self.data.last_radio_id if self.data is not None else None)

    def radio_not_started(self, path: str) -> None:
        """The amplifier refused to start ``path``: do not bind a station started later to it."""
        if self._started_radio is not None and self._started_radio[0] == path:
            self._started_radio = None

    def _bind_started_radio(self, state: HegelState) -> None:
        if self._started_radio is None:
            return
        if state.player.state in ("playing", "paused") and not state.player.is_radio:
            # What was started is no station (a podcast episode), or something else took over: forget it.
            # Not while buffering: a station starts with a report without the radio mark (seen on an H150).
            self._started_radio = None
            return
        if not state.last_radio_id:
            return
        path, before = self._started_radio
        if state.last_radio_id == before:
            return  # still the station from before the command
        self._started_radio = None
        self.radio_paths.pop(state.last_radio_id, None)
        self.radio_paths[state.last_radio_id] = path
        while len(self.radio_paths) > RADIO_PATHS_KEPT:
            self.radio_paths.pop(next(iter(self.radio_paths)))

    # ------------------------------------------------------------------ push

    def request_reconnect(self) -> None:
        """Ask the listener to stop waiting and try again now; nothing happens while connected."""
        if not self.connected:
            self._reconnect_now.set()

    async def _wait(self, delay: float) -> bool:
        """Wait between listener attempts (own method, so tests can patch it per coordinator).

        Ends early, returning True, when a refresh asks to reconnect.
        """
        try:
            async with asyncio.timeout(delay):
                await self._reconnect_now.wait()
        except TimeoutError:
            return False
        return True

    async def _backoff_wait(self, backoff: float) -> float:
        """Wait before the next attempt; returns the wait after that.

        A reconnect request ends the wait and starts over at the shortest wait.
        """
        if await self._wait(backoff):
            self._reconnect_now.clear()
            return BACKOFF_START
        return min(backoff * 2, BACKOFF_MAX)

    async def async_listen(self) -> None:
        """Run forever: subscribe, wait for events, reconnect with backoff."""
        backoff: float = BACKOFF_START
        lost = 0
        self._reconnect_now.clear()  # a request from before the listener existed does not count
        while True:
            try:
                queue_id = await self.client.subscribe()
                state = self._carry_over(await self.client.fetch_state())
                if not self.connected:
                    _LOGGER.info("Connected to Hegel at %s", self.client.host)
                    self._clear_unreachable()
                    if self._static_stale:
                        await self._async_refresh_static()
                    if not self.favorites:
                        self.config_entry.async_create_task(self.hass, self.async_refresh_favorites())
                self.connected = True
                self._reconnect_now.clear()
                backoff = BACKOFF_START
                self.note_fixed_volume(state.source_index, state.volume_fixed)
                self.async_set_updated_data(state)
                while True:
                    started = time.monotonic()
                    events = await self.client.poll(queue_id, POLL_TIMEOUT)
                    # Only a poll that worked counts as "queue is fine again"
                    # (subscribe can succeed while every poll fails).
                    lost = 0
                    if events:
                        self._apply(events)
                    elif time.monotonic() - started < 1:
                        await self._wait(2)  # never spin if the device answers at once
            except asyncio.CancelledError:
                raise
            except HegelQueueLost:
                # Normal after a reboot of the amplifier: subscribe again at once.
                # If it keeps happening (e.g. HTTP 500 on every poll), back off.
                lost += 1
                _LOGGER.debug("Event queue lost on %s (%s), subscribing again", self.client.host, lost)
                if delay := queue_lost_delay(lost):
                    await self._wait(delay)
                continue
            except HegelError as err:
                await self._async_connection_lost(str(err))
                backoff = await self._backoff_wait(backoff)
            except Exception:
                # Safety net: an unexpected answer must never stop push updates
                # until a restart. Log it, then reconnect like a lost connection.
                _LOGGER.exception("Unexpected error in the Hegel listener for %s", self.client.host)
                await self._async_connection_lost("unexpected error")
                backoff = await self._backoff_wait(backoff)

    async def _async_connection_lost(self, reason: str) -> None:
        """Mark the amplifier as gone until it answers again: its entities turn unavailable."""
        if self.connected:
            _LOGGER.warning("Lost connection to Hegel at %s: %s", self.client.host, reason)
            # Switched off at the mains, unplugged or network down: the network sensor goes off and
            # the entities that need the amplifier become unavailable (standby is not this).
            self.connected = False
            self._static_stale = True
            self._watch_unreachable()
            self._cancel_favorites_retry()
            self._favorites_retries = 0
            # A name that could not be read (a hiccup) is tried again after the reconnect.
            self._station_reads.clear()
            self.async_update_listeners()

    def _apply(self, events: list[dict[str, Any]]) -> None:
        state = self.data or HegelState()
        was_on = state.is_on
        old_title = state.player.title
        changed = False
        player_changed = False
        volume_changed = False
        for event in events:
            path = event.get("path")
            if isinstance(path, str) and "itemValue" in event:
                try:
                    applied = state.apply_event(path, event["itemValue"])
                except (TypeError, ValueError, OverflowError, AttributeError, KeyError) as err:
                    _LOGGER.debug("Ignoring event %s: %s", path, err)
                    continue
                changed |= applied
                player_changed |= applied and path == PATH_PLAYER
                volume_changed |= applied and path == PATH_VOLUME
        if player_changed and state.player.title != old_title:
            # One line per track change, so a log can show what the play time read right after it gave.
            _LOGGER.debug("Track changed: %r -> %r", old_title, state.player.title)
        # Just after a seek the amplifier is still buffering; the seek check reads the position.
        if player_changed and state.is_on and self._seek_check is None:
            if state.player.duration:
                self.config_entry.async_create_task(self.hass, self.async_update_position())
            else:
                state.set_play_time(None)
        if not was_on and state.is_on:
            # Just switched on: read everything once (player data was invalid in standby).
            self.config_entry.async_create_task(self.hass, self.async_request_refresh())
        if volume_changed:
            # Only a volume change counts: right after a switch the amplifier still reports the old volume.
            self._remember(state)
        if player_changed:
            self._bind_started_radio(state)
            self._read_station_name(state)
        if changed:
            self.async_set_updated_data(state)

    def forget_volumes(self) -> None:
        """Throw away the remembered volumes (the switch for remembering was turned off)."""
        self.last_volumes.clear()
        self._volume_store.async_delay_save(self._volumes_to_save, VOLUMES_SAVE_DELAY)

    async def async_enforce_max_volume(self) -> None:
        """After lowering the maximum volume: bring a volume above it down at once.

        Only while the amplifier is on and answering, and not on a fixed-volume input.
        """
        state = self.data
        if state is None or not self.connected or not state.is_on or state.volume_fixed or state.volume is None:
            return
        limit = max(1, min(self.max_volume, self.volume_max))
        if state.volume > limit:
            try:
                await self.client.set_volume(limit)
            except HegelError as err:
                _LOGGER.debug("Lowering the volume to the new maximum failed: %s", err)

    def remember_current(self) -> None:
        """Save the volume of the current input now (used when "remember volume" is switched on)."""
        if self.data is not None:
            self._remember(self.data)

    def _remember(self, state: HegelState) -> None:
        """Save the volume under the current input; only when "remember volume" is on."""
        if not self.remember_volume or not state.is_on or state.volume is None or state.source_index is None:
            return
        if all(source.index != state.source_index for source in self.sources):
            return  # an input this amplifier does not list: nothing to come back to
        if self.last_volumes.get(state.source_index) != state.volume:
            self.last_volumes[state.source_index] = state.volume
            self._volume_store.async_delay_save(self._volumes_to_save, VOLUMES_SAVE_DELAY)

    def _volumes_to_save(self) -> dict[str, Any]:
        return {"volumes": {str(k): v for k, v in self.last_volumes.items()}, "fixed": sorted(self.fixed_inputs)}

    def note_fixed_volume(self, index: int | None, fixed: bool | None) -> None:
        """Learn whether an input has fixed volume; only call this when index and fixed belong together."""
        if index is None or fixed is None or fixed == (index in self.fixed_inputs):
            return
        if fixed:
            self.fixed_inputs.add(index)
        else:
            self.fixed_inputs.discard(index)
        self._volume_store.async_delay_save(self._volumes_to_save, VOLUMES_SAVE_DELAY)
        self.async_update_listeners()  # the start volume entity of this input follows

    def volume_for_input(self, index: int) -> int | None:
        """The volume to set when switching to this input, within the maximum volume; None = leave it.

        A start volume you set for the input wins over the remembered one.
        """
        target = self.start_volumes.get(index) or (self.last_volumes.get(index) if self.remember_volume else None)
        if not target:
            return None
        return max(0, min(target, self.max_volume, self.volume_max))

    def position_seeked(self, position_ms: int) -> None:
        """Show the new position at once and read it back a moment later.

        Right after a seek the amplifier still reports the old position while it
        buffers. Reading it at once makes the progress bar spring back and forth.
        """
        if self.data is not None:
            self.data.set_play_time(position_ms)
            self.async_set_updated_data(self.data)
        self._cancel_seek_check()
        self._seek_check = async_call_later(self.hass, SEEK_CHECK_DELAY, self._async_seek_check)

    async def _async_seek_check(self, _now: datetime) -> None:
        self._seek_check = None
        await self.async_update_position()

    def _cancel_seek_check(self) -> None:
        if self._seek_check is not None:
            self._seek_check()
            self._seek_check = None

    async def async_update_position(self) -> None:
        """Read the playback position once (it is not pushed; also used right after a seek)."""
        try:
            value = await self.client.play_time()
        except HegelError as err:
            _LOGGER.debug("Play time not available: %s", err)
            return
        _LOGGER.debug("Play time read: %r ms (%r)", value, self.data.player.title if self.data else None)
        if self.data is not None:
            self.data.set_play_time(value)
            self.async_set_updated_data(self.data)

    # -------------------------------------------------------------- commands

    def source_name(self, index: int | None) -> str | None:
        """The amplifier's own name of the input with this index (None if unknown)."""
        return next((s.name for s in self.sources if s.index == index), None)

    # Inputs as shown to the user (options: own names, hidden inputs). Logic such
    # as "is this the network input" keeps using source_name().

    def source_label(self, index: int | None) -> str | None:
        """Name shown for an input: the user's own name if set, else the amplifier's."""
        names = self.config_entry.options.get(CONF_SOURCE_NAMES) or {}
        return names.get(str(index)) or self.source_name(index)

    @property
    def visible_sources(self) -> list[HegelSource]:
        """Inputs that are not hidden in the options, in the amplifier's order."""
        hidden = set(self.config_entry.options.get(CONF_HIDDEN_SOURCES) or [])
        return [s for s in self.sources if str(s.index) not in hidden]

    def source_name_for(self, label: str) -> str | None:
        """Amplifier name for a shown name; the amplifier's own name is accepted too
        (so scripts that use "Network" keep working after a rename)."""
        for source in self.sources:
            if self.source_label(source.index) == label:
                return source.name
        return label if any(s.name == label for s in self.sources) else None

    async def async_wait_for(self, check: Callable[[HegelState], bool], timeout: float) -> bool:
        """Wait until ``check(state)`` is true or the timeout passes."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.data is not None and check(self.data):
                return True
            await asyncio.sleep(0.25)
        return self.data is not None and check(self.data)

    async def async_select_source(self, name: str) -> None:
        """Switch input reliably.

        Seen on the H150: right after power-on the amplifier resumes its last
        network stream and jumps back to Network within a second. So: wait until
        it is on, pause a running stream when leaving Network, set the input and
        check it stuck (retry a few times).
        """
        source = next((s for s in self.sources if s.name == name), None)
        if source is None:
            raise HegelError(f"Unknown input {name}")
        if not (self.data and self.data.is_on):
            await self.client.power_on()
            await self.async_wait_for(lambda s: s.is_on, POWER_ON_WAIT)
        for _attempt in range(SOURCE_ATTEMPTS):
            state = self.data
            if (
                state is not None
                and source.name != NETWORK_SOURCE_NAME
                and self.source_name(state.source_index) == NETWORK_SOURCE_NAME
                and state.player.state in ("playing", "buffering", "transitioning")
            ):
                try:
                    await self.client.control("pause")
                except HegelError as err:
                    _LOGGER.debug("Pause before switching failed: %s", err)
                await asyncio.sleep(0.5)
            await self.client.set_source(source.index)
            await asyncio.sleep(SOURCE_VERIFY_WAIT)
            if not self.connected and self.data is not None:
                # No push right now: read the input ourselves.
                with contextlib.suppress(HegelError, TypeError, ValueError, OverflowError):
                    self.data.source_index = int(await self.client.get_value(PATH_SOURCE))
            if self.data is not None and self.data.source_index == source.index:
                await self._apply_input_volume(source.index)
                return
        _LOGGER.warning("Hegel did not keep input %s after %s attempts", name, SOURCE_ATTEMPTS)

    async def _apply_input_volume(self, index: int) -> None:
        """Set the start or remembered volume of the input just switched to (only if you set one)."""
        state = self.data
        if state is not None:
            self.note_fixed_volume(index, state.volume_fixed)  # settled by now: the switch was verified
        target = self.volume_for_input(index)
        if target is None or state is None or state.volume_fixed or state.volume == target:
            return
        try:
            await self.client.set_volume(target)
        except HegelError as err:
            _LOGGER.debug("Setting the volume of input %s failed: %s", index, err)
