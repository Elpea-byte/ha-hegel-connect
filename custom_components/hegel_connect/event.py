"""Now-playing event: fires when a new track starts."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from . import HegelConfigEntry
from .api import ACTIVE_STATES, NETWORK_SOURCE_NAME
from .coordinator import HegelCoordinator
from .entity import HegelEntity
from .metadata import is_non_track, parse_radio_title

PARALLEL_UPDATES = 0

EVENT_TRACK_CHANGED = "track_changed"
# Seconds to wait for the rest of a new track's details (the first report of a track often lacks the
# audio quality, the album or the length: seen in the H150 recording and with podcasts on an H150).
EVENT_SETTLE = 1.5


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HegelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([HegelNowPlaying(entry.runtime_data)])


def _track_key(player: Any) -> tuple[str | None, ...]:
    """What makes a track: Spotify has no media id, but a track URI (two versions with one title are two).

    Radio titles that differ only in capitals ("Toto - Pamela", "TOTO - PAMELA") are one track.
    """
    title = player.title.casefold() if player.is_radio and player.title else player.title
    return (title, player.artist, player.album, player.service, player.spotify_track_uri or player.media_id)


def _same_track(old: tuple[str | None, ...], new: tuple[str | None, ...]) -> bool:
    """The same track, or the same one with details that were missing before (an album, an artist)."""
    return all(before is None or before == after for before, after in zip(old, new, strict=True))


def _complete(player: Any) -> bool:
    """Everything a new track reports has arrived.

    Spotify never reports a codec; radio has no album and no length. A podcast episode on an H150 reports
    its length only after its title, album and quality, and a NAS track can report its sample rate and bit
    depth (so its quality) before its codec (seen on an H150: an event with Hi-Res but no codec).
    """
    if player.service == "Spotify":
        return True
    if player.is_radio:
        # A station played from a list can come without its name, which is read once (see the coordinator).
        return player.quality is not None and player.station is not None
    return (
        player.quality is not None
        and player.short_codec is not None
        and player.album is not None
        and player.duration is not None
    )


def _is_no_track(player: Any) -> bool:
    """The text the amplifier shows is no song (see metadata.is_non_track).

    A report without an artist or album whose title is the name of what plays (mediaRoles) is a station
    that has not said yet that it is radio: on an H150 a play queue went on from a NAS track to
    *NPO Klassiek* with only that name as the title.
    """
    station = player.station
    if station is None and not player.artist and not player.album:
        station = player.container_title
    return is_non_track(player.title, station=station, slogan=player.slogan, service=player.service)


class HegelNowPlaying(HegelEntity, EventEntity):
    """One ``track_changed`` event per track, with the details the amplifier reports.

    For a listening log, scrobbling through another integration or a notification.
    It fires when the amplifier says "playing" for a track it has not played yet, so
    the quality details are there. Pause and resume do not fire it, and neither does
    the same track playing on (repeat). A track that played before starts a new event
    when something else, or nothing, played in between. A track that is already
    playing when Home Assistant starts or reconnects is not announced.

    Internet radio: a start only shows the station name as the title, and the song
    follows a moment later. The station name is not a track, so the event comes with
    the song title (``Artist - Title`` is split into artist and title; the station is
    in ``station``). A station that never reports a song title gives no events.

    The first report of a new track can come without its audio quality, codec, album or length: the event then
    waits up to EVENT_SETTLE seconds for them and fires once, with what is known by then. Details that arrive after
    the event do not fire it again. Spotify never reports a codec, so it fires at once.

    Disabled until you enable it: each event stores the track in the recorder.
    """

    _attr_translation_key = "now_playing"
    # Every track lands in the Home Assistant database: only when you ask for it.
    _attr_entity_registry_enabled_default = False
    # Stays available while the amplifier is gone: coming back from unavailable would look like a
    # new event to a plain state trigger, every night the power strip switches off.
    _follows_connection = False

    def __init__(self, coordinator: HegelCoordinator) -> None:
        super().__init__(coordinator, "now_playing")
        self._attr_event_types = [EVENT_TRACK_CHANGED]
        # Which track was announced last; None while nothing plays on the network input.
        self._track: tuple[str | None, ...] | None = None
        # The first state read after the entity is added only tells what plays now.
        self._seen_state = False
        # A new track that waits for its details (cancel callback), see EVENT_SETTLE.
        self._pending: Callable[[], None] | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_pending)

    def _cancel_pending(self) -> None:
        if self._pending is not None:
            self._pending()
            self._pending = None

    @callback
    def _handle_coordinator_update(self) -> None:
        self._observe()
        super()._handle_coordinator_update()

    def _observe(self) -> None:
        coordinator = self.coordinator
        if not coordinator.connected:
            # The data is old: keep what was seen, so a reconnect does not announce the same track again,
            # and drop a track that waited for its details (it may never have played).
            self._cancel_pending()
            return
        announce, self._seen_state = self._seen_state, True
        data = coordinator.data
        player = data.player
        if (
            not data.is_on
            or coordinator.source_name(data.source_index) != NETWORK_SOURCE_NAME
            or player.state not in ACTIVE_STATES
        ):
            self._track = None
            self._cancel_pending()
            return
        if player.is_cast_message:
            # A Cast message (text-to-speech) in between: no track, and the one that resumes after it is
            # still the same track, so it does not fire again. Music cast with a title and an artist is a song.
            return
        if player.state != "playing" or not player.title or _is_no_track(player):
            return  # starting up, paused, or a radio station that has not reported a song yet
        track = _track_key(player)
        if self._track is not None and _same_track(self._track, track):
            # The same track, perhaps with more details: no new event (a waiting one fires once complete).
            self._track = track
            if self._pending is not None and _complete(player):
                self._fire()
            return
        self._track = track
        self._cancel_pending()
        if not announce:
            return
        if _complete(player):
            self._fire()
        else:
            self._pending = async_call_later(self.hass, EVENT_SETTLE, self._settled)

    @callback
    def _settled(self, _now: datetime) -> None:
        self._pending = None
        player = self.coordinator.data.player
        # Still that track (a skip in the meantime has its own wait): fire with what is known now.
        if (
            self.coordinator.connected
            and not player.is_cast_message
            and self._track is not None
            and player.state == "playing"
            and player.title
            and not _is_no_track(player)
            and _same_track(self._track, _track_key(player))
        ):
            self._fire()

    def _fire(self) -> None:
        self._cancel_pending()
        self._trigger_event(EVENT_TRACK_CHANGED, self._event_data())
        self.async_write_ha_state()

    def _event_data(self) -> dict[str, Any]:
        coordinator = self.coordinator
        data = coordinator.data
        player = data.player
        title, artist = player.title, player.artist
        if player.is_radio and not artist and title:
            # Radio stations send "Artist - Title" as one text (see metadata.parse_radio_title).
            artist, title = parse_radio_title(title, player.station)
        return {
            "title": title,
            "artist": artist,
            "album": player.album,
            "image_url": player.image_url,
            "service": player.service,
            "spotify_uri": player.spotify_track_uri,
            "spotify_album_uri": player.spotify_album_uri,
            "spotify_artist_uri": player.spotify_artist_uri,
            "spotify_playlist_uri": player.spotify_playlist_uri,
            "station": player.station,
            "source": coordinator.source_label(data.source_index),
            "audio_quality": player.quality,
            "codec": player.short_codec,
            "sample_rate": player.sample_rate,
            "bit_depth": player.bit_depth,
            "bitrate": player.bitrate,
            "is_radio": player.is_radio,
            "duration": player.duration,
            "channels": player.channels,
            "playback_source": player.playback_source,
            "content_type": player.content_type,
        }
