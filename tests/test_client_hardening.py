"""Odd values and edge cases from the review of hegel-connect-client 0.1.0 (an H150 never sent these).

A bool is no number here (in Python True is also an int), a number as text is no number, and a podcast
is never radio. Each test fails without its fix.
"""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
import pytest

from custom_components.hegel_connect.api import (
    PATH_PLAYER,
    PATH_SOURCE,
    PATH_VOLUME,
    PATH_VOLUME_TYPE,
    HegelClient,
    HegelState,
    PlayerData,
    fix_mojibake,
    remember_title,
)


def _resource(**resource: Any) -> PlayerData:
    return PlayerData({"trackRoles": {"title": "Song", "mediaData": {"activeResource": resource}}})


# ------------------------------------------------------------------ PlayerData


def test_a_sample_rate_as_text_does_not_break_the_quality() -> None:
    player = _resource(shortCodec="FLAC", bitsPerSample=16, sampleFrequency="96000")
    assert player.quality == "cd"  # the text is ignored, the bit depth decides
    assert player.sample_rate is None


@pytest.mark.parametrize("value", [True, False, "48000", None, 0, -1])
def test_a_bool_or_text_is_no_stream_number(value: Any) -> None:
    player = _resource(sampleFrequency=value, bitsPerSample=value, bitRate=value)
    assert (player.sample_rate, player.bit_depth, player.bitrate) == (None, None, None)


def test_real_stream_numbers_stay() -> None:
    player = _resource(sampleFrequency=44100, bitsPerSample=24.0, bitRate=128000)
    assert (player.sample_rate, player.bit_depth, player.bitrate) == (44.1, 24, 128)


def test_a_known_station_name_is_repaired_like_the_title() -> None:
    broken = "Radio JoÃ©ga"  # "Radio Joéga" read the wrong way round
    nameless = {"trackRoles": {"title": "Song", "mediaData": {"metaData": {"radioStation": True}}}}
    assert PlayerData(nameless, known_station=broken).station == fix_mojibake(broken) == "Radio Joéga"


def test_a_podcast_is_never_radio() -> None:
    episode = PlayerData(
        {
            "trackRoles": {
                "title": "Ep",
                "mediaData": {"metaData": {"radioStation": True, "serviceID": "airablePodcasts"}},
            }
        }
    )
    assert (episode.is_podcast, episode.is_radio, episode.content_type, episode.station) == (
        True,
        False,
        "podcast",
        None,
    )


# ------------------------------------------------------------------ HegelState


def test_a_bool_is_no_play_time() -> None:
    state = HegelState(player=PlayerData({"status": {"duration": 200000}}))
    state.set_play_time(True)
    assert (state.position, state.position_at) == (None, None)
    state.set_play_time(5000)
    assert state.position == 5


@pytest.mark.parametrize("path", [PATH_VOLUME, PATH_SOURCE, PATH_VOLUME_TYPE])
def test_a_bool_push_for_a_number_is_ignored(path: str) -> None:
    state = HegelState(volume=12, source_index=3, volume_fixed=False)
    assert state.apply_event(path, {"type": "bool_", "bool_": True}) is False
    assert (state.volume, state.source_index, state.volume_fixed) == (12, 3, False)
    assert state.apply_event(path, {"type": "i32_", "i32_": 1}) is True


def test_remember_title_keeps_station_names_too() -> None:
    state = HegelState()
    remember_title(state.station_titles, ["airable:x/radio/1"], "NPO Klassiek")
    state.apply_event(
        PATH_PLAYER,
        {
            "trackRoles": {
                "title": "Song",
                "path": "airable:x/radio/1",
                "mediaData": {"metaData": {"radioStation": True}},
            }
        },
    )
    assert state.player.station == "NPO Klassiek"


# ------------------------------------------------------------------ HegelClient


class _Session:
    """Records the timeout of each request and answers with an empty body."""

    def __init__(self) -> None:
        self.timeouts: list[Any] = []

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        self.timeouts.append(kwargs.get("timeout"))

        class _Response:
            status = 200
            charset = "utf-8"

            def __init__(self) -> None:
                self.content = self

            async def iter_chunked(self, size: int):
                yield b""

        class _Context:
            async def __aenter__(self_inner) -> _Response:
                return _Response()

            async def __aexit__(self_inner, *exc: Any) -> bool:
                return False

        return _Context()


async def test_a_given_timeout_is_used_even_when_it_is_zero() -> None:
    session = _Session()
    client = HegelClient("192.0.2.10", session, request_timeout=7)  # type: ignore[arg-type]
    await client._request("GET", "getData")
    await client._request("GET", "getData")
    await client._request("GET", "getData", timeout=0)
    await client._request("GET", "getData", timeout=30)
    default, again, zero, thirty = session.timeouts
    assert default is again
    assert default.total == 7
    assert (zero.total, thirty.total) == (0, 30)
    assert isinstance(thirty, aiohttp.ClientTimeout)


def test_the_client_shows_its_host() -> None:
    assert repr(HegelClient("192.0.2.10", None)) == "HegelClient('192.0.2.10')"  # type: ignore[arg-type]


async def test_cancelling_a_poll_is_not_turned_into_an_error() -> None:
    class _Hanging:
        def request(self, *args: Any, **kwargs: Any) -> Any:
            class _Context:
                async def __aenter__(self_inner) -> None:
                    await asyncio.sleep(10)

                async def __aexit__(self_inner, *exc: Any) -> bool:
                    return False

            return _Context()

    client = HegelClient("192.0.2.10", _Hanging())  # type: ignore[arg-type]
    task = asyncio.create_task(client.poll("{queue-1}"))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
