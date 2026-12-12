"""The HTTP client (api.py) method by method, without an amplifier.

Each request goes to a small table of answers in the shape an H150 gives (the routing below plays the
amplifier); every request is recorded, so the tests also check what the client sends. The transport
itself (_request: timeouts, HTTP errors, chunks, size limit, JSON) is in test_api.py.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from custom_components.hegel_connect import api
from custom_components.hegel_connect.api import (
    PATH_AIRABLE_ROOT,
    PATH_CONTROL,
    PATH_DEVICE_NAME,
    PATH_FIRMWARE,
    PATH_GO_ONLINE,
    PATH_GO_STANDBY,
    PATH_MEMBER,
    PATH_MUTE,
    PATH_PLAY_MODE,
    PATH_PLAY_TIME,
    PATH_PLAYER,
    PATH_POWER,
    PATH_PRODUCT_NAME,
    PATH_SOURCE,
    PATH_SOURCES,
    PATH_SPOTIFY_RESUME,
    PATH_VOLUME,
    PATH_VOLUME_TYPE,
    HegelClient,
    HegelConnectionError,
    HegelError,
    async_has_ip_control,
)

RADIOS = "airable:https://0000000000.airable.io/airable/radios"
Answer = Any  # a value, or an exception to raise


class _Amp(HegelClient):
    """HegelClient whose requests are answered from a table: {(endpoint, path): answer}."""

    def __init__(self, answers: dict[tuple[str, str], Answer]) -> None:
        super().__init__("192.0.2.10", None)  # type: ignore[arg-type]
        self.answers = answers
        self.sent: list[tuple[str, str, Any]] = []

    async def _request(self, method: str, endpoint: str, *, params=None, payload=None, timeout=None) -> Any:
        path = (params or {}).get("path") or (payload or {}).get("path") or ""
        self.sent.append((method, endpoint, payload if payload is not None else params))
        answer = self.answers.get((endpoint, path), self.answers.get((endpoint, "*")))
        if isinstance(answer, Exception):
            raise answer
        return answer

    def activated(self) -> list[tuple[str, Any]]:
        return [(p["path"], p["value"]) for m, e, p in self.sent if e == "setData" and p.get("role") == "activate"]

    def written(self) -> list[tuple[str, Any]]:
        return [(p["path"], p["value"]) for m, e, p in self.sent if e == "setData" and p.get("role") == "value"]


def _value(value: Any) -> dict[str, Any]:
    return {"value": value}


def _i32(number: int) -> dict[str, Any]:
    return {"type": "i32_", "i32_": number}


# ------------------------------------------------------------------ device info and static reads


async def test_product_name() -> None:
    amp = _Amp({("getData", PATH_PRODUCT_NAME): _value({"type": "string_", "string_": " H150 "})})
    assert await amp.product_name() == "H150"


@pytest.mark.parametrize("answer", [_value({"type": "string_", "string_": "  "}), _value(None), _value(7)])
async def test_no_product_name_is_an_error(answer: Any) -> None:
    with pytest.raises(HegelError, match="No product name"):
        await _Amp({("getData", PATH_PRODUCT_NAME): answer}).product_name()


async def test_device_name() -> None:
    assert await _Amp({("getData", PATH_DEVICE_NAME): _value("Woonkamer")}).device_name() == "Woonkamer"
    assert await _Amp({("getData", PATH_DEVICE_NAME): _value("")}).device_name() is None
    assert await _Amp({("getData", PATH_DEVICE_NAME): HegelError("404")}).device_name() is None


@pytest.mark.parametrize(
    "member",
    [
        {"id": "hegelh150-0000"},
        {"systemMember": {"id": "hegelh150-0000"}},
    ],
)
async def test_unique_id_from_the_system_member(member: dict) -> None:
    assert await _Amp({("getData", PATH_MEMBER): _value(member)}).unique_id() == "hegelh150-0000"


async def test_unique_id_falls_back_to_the_player_data() -> None:
    player = {"playId": {"systemMemberId": "hegelh150-1111"}}
    amp = _Amp({("getData", PATH_MEMBER): HegelError("404"), ("getData", PATH_PLAYER): _value(player)})
    assert await amp.unique_id() == "hegelh150-1111"
    amp = _Amp({("getData", PATH_MEMBER): _value({"id": ""}), ("getData", PATH_PLAYER): _value({})})
    assert await amp.unique_id() is None
    amp = _Amp({("getData", PATH_MEMBER): _value(None), ("getData", PATH_PLAYER): HegelError("500")})
    assert await amp.unique_id() is None


async def test_unique_id_passes_on_a_lost_connection() -> None:
    with pytest.raises(HegelConnectionError):
        await _Amp({("getData", PATH_MEMBER): HegelConnectionError("no answer")}).unique_id()


async def test_firmware() -> None:
    assert await _Amp({("getData", PATH_FIRMWARE): _value("1205.1011")}).firmware() == "1205.1011"
    assert await _Amp({("getData", PATH_FIRMWARE): _value("")}).firmware() is None
    assert await _Amp({("getData", PATH_FIRMWARE): HegelError("404")}).firmware() is None


async def test_sources_from_dict_and_list_rows() -> None:
    rows = [
        {"title": "XLR", "value": _i32(1)},
        ["RCA", _i32(2)],
        {"title": "No index", "value": {"type": "string_", "string_": "x"}},
        ["Short"],
        "nonsense",
        {"title": 5, "value": _i32(3)},
        {"title": "Bool", "value": {"type": "bool_", "bool_": True}},  # True is no input number
    ]
    amp = _Amp({("getRows", PATH_SOURCES): {"rows": rows}})
    assert [(s.index, s.name) for s in await amp.sources()] == [(1, "XLR"), (2, "RCA")]


async def test_volume_max() -> None:
    assert await _Amp({("getData", PATH_VOLUME): {"edit": {"max": 60}}}).volume_max() == 60
    assert await _Amp({("getData", PATH_VOLUME): {"edit": {}}}).volume_max() == 100
    assert await _Amp({("getData", PATH_VOLUME): {"edit": {"max": "lots"}}}).volume_max() == 100
    assert await _Amp({("getData", PATH_VOLUME): HegelError("500")}).volume_max() == 100


# ------------------------------------------------------------------ the full read


def _state_answers(power: str, **extra: Any) -> dict[tuple[str, str], Answer]:
    answers: dict[tuple[str, str], Answer] = {
        ("getData", PATH_POWER): _value({"type": "powerTarget", "powerTarget": {"target": power}}),
        ("getData", PATH_VOLUME): _value(_i32(12)),
        ("getData", PATH_MUTE): _value({"type": "bool_", "bool_": False}),
        ("getData", PATH_SOURCE): _value(_i32(1)),
        ("getData", PATH_VOLUME_TYPE): _value(_i32(0)),
        ("getData", PATH_PLAYER): _value({"state": "playing", "status": {"duration": 200000}}),
        ("getData", PATH_PLAY_TIME): _value({"type": "i64_", "i64_": 30000}),
        ("getData", PATH_PLAY_MODE): _value({"type": "playerPlayMode", "playerPlayMode": "shuffle"}),
    }
    answers.update(extra)
    return answers


async def test_fetch_state_when_on() -> None:
    state = await _Amp(_state_answers("online")).fetch_state()
    assert (state.is_on, state.volume, state.muted, state.source_index, state.volume_fixed) == (
        True,
        12,
        False,
        1,
        False,
    )
    assert state.player.state == "playing"
    assert state.position == 30
    assert state.play_mode == "shuffle"


async def test_fetch_state_in_standby_does_not_read_the_player() -> None:
    amp = _Amp(_state_answers("networkStandby"))
    state = await amp.fetch_state()
    assert not state.is_on
    assert not [s for s in amp.sent if s[2].get("path") in (PATH_PLAYER, PATH_PLAY_MODE)]


async def test_fetch_state_goes_on_when_an_optional_path_fails() -> None:
    answers = _state_answers("online")
    answers[("getData", PATH_MUTE)] = HegelError("404")
    answers[("getData", PATH_VOLUME_TYPE)] = _value({"type": "i32_", "i32_": "x"})  # broken value
    answers[("getData", PATH_PLAYER)] = HegelError("500")
    answers[("getData", PATH_PLAY_MODE)] = HegelError("500")
    state = await _Amp(answers).fetch_state()
    assert state.volume == 12
    assert state.muted is None
    assert state.player.state is None
    assert state.play_mode is None


@pytest.mark.parametrize("path", [PATH_MUTE, PATH_PLAYER, PATH_PLAY_MODE])
async def test_fetch_state_passes_on_a_lost_connection(path: str) -> None:
    answers = _state_answers("online")
    answers[("getData", path)] = HegelConnectionError("no answer")
    with pytest.raises(HegelConnectionError):
        await _Amp(answers).fetch_state()


# ------------------------------------------------------------------ commands


async def test_simple_commands_send_what_the_web_client_sends() -> None:
    amp = _Amp({})
    await amp.power_on()
    await amp.power_off()
    await amp.control("pause")
    await amp.seek(-500)  # never before the start
    await amp.seek(61500)
    await amp.set_play_mode("repeatAll")
    await amp.resume_spotify()
    assert amp.activated() == [
        (PATH_GO_ONLINE, {}),
        (PATH_GO_STANDBY, {}),
        (PATH_CONTROL, {"control": "pause"}),
        (PATH_CONTROL, {"control": "seekTime", "time": 0}),
        (PATH_CONTROL, {"control": "seekTime", "time": 61500}),
        (PATH_CONTROL, {"control": "changePlayMode", "playMode": "repeatAll"}),
        (PATH_SPOTIFY_RESUME, {}),
    ]
    await amp.set_volume(23)
    await amp.set_mute(True)
    await amp.set_source(4)
    assert amp.written() == [
        (PATH_VOLUME, _i32(23)),
        (PATH_MUTE, {"type": "bool_", "bool_": True}),
        (PATH_SOURCE, _i32(4)),
    ]


async def test_play_time() -> None:
    assert await _Amp({("getData", PATH_PLAY_TIME): _value({"type": "i64_", "i64_": 5})}).play_time() == 5


async def test_play_path_plays_a_track_directly() -> None:
    track = {"type": "audio", "path": "upnp:/track", "title": "One"}
    amp = _Amp({("getData", "upnp:/track"): track})
    await amp.play_path("upnp:/track")
    [(path, value)] = amp.activated()
    assert path == PATH_CONTROL
    assert value["trackRoles"] == track
    assert value["mediaRoles"] == track
    assert value["type"] is None


async def test_play_path_plays_a_folder_from_its_first_item() -> None:
    album = {"type": "container", "containerPlayable": True, "path": "upnp:/album", "title": "Album"}
    first = {"type": "audio", "path": "upnp:/album/1", "title": "One"}
    amp = _Amp({("getData", "upnp:/album"): album, ("getRows", "upnp:/album"): {"rows": [first]}})
    await amp.play_path("upnp:/album")
    [(_, value)] = amp.activated()
    assert (value["mediaRoles"], value["trackRoles"], value["type"], value["index"]) == (
        album,
        first,
        "itemInContainer",
        0,
    )


async def test_play_path_without_a_readable_item_still_tries_the_folder() -> None:
    first = {"type": "audio", "path": "x/1", "title": "One"}
    amp = _Amp(
        {
            ("getData", "x"): HegelError("404"),
            ("getRows", "x"): {"rows": [first], "roles": {"containerPlayable": True, "title": "X"}},
        }
    )
    await amp.play_path("x")
    [(_, value)] = amp.activated()
    assert value["trackRoles"] == first  # the roles have no folder type: the item plays on its own


async def test_play_path_passes_on_a_lost_connection() -> None:
    amp = _Amp({("getData", "x"): {"type": "container"}, ("getRows", "x"): HegelConnectionError("no answer")})
    with pytest.raises(HegelConnectionError):
        await amp.play_path("x")


async def test_play_path_does_not_wait_twice_for_a_gone_amplifier() -> None:
    amp = _Amp({("getData", "x"): HegelConnectionError("no answer")})
    with pytest.raises(HegelConnectionError):
        await amp.play_path("x")
    assert [e for m, e, p in amp.sent] == ["getData"]  # the folder is not read after the first timeout


async def test_play_in_container_reads_the_parent_when_the_rows_do_not_say_playable() -> None:
    parent = {"type": "container", "containerPlayable": True, "title": "Playlist"}
    item = {"type": "audio", "path": "pl/3", "title": "Three"}
    amp = _Amp({("getRows", "pl"): {"rows": [item], "roles": {"title": "Playlist"}}, ("getData", "pl"): parent})
    await amp.play_in_container("pl", 3)
    [(_, value)] = amp.activated()
    assert (value["mediaRoles"], value["index"]) == (parent, 3)


async def test_play_in_container_with_an_unreadable_parent_plays_the_item_alone() -> None:
    item = {"type": "audio", "path": "pl/0", "title": "Zero"}
    amp = _Amp({("getRows", "pl"): {"rows": [item]}, ("getData", "pl"): HegelError("404")})
    await amp.play_in_container("pl", 0)
    [(_, value)] = amp.activated()
    assert value["mediaRoles"] == item
    assert value["type"] is None


async def test_play_in_container_with_a_given_parent_does_not_read_it() -> None:
    item = {"type": "audio", "path": "pl/0", "title": "Zero"}
    parent = {"type": "container", "containerPlayable": True}
    amp = _Amp({("getRows", "pl"): {"rows": [item]}})
    await amp.play_in_container("pl", 0, parent)
    assert [s for s in amp.sent if s[1] == "getData"] == []


async def test_play_in_container_without_rows_is_an_error() -> None:
    with pytest.raises(HegelError, match="Nothing playable"):
        await _Amp({("getRows", "pl"): {"rows": ["x"]}}).play_in_container("pl", 0)


async def test_a_radio_station_is_played_on_its_own_even_in_a_playable_folder() -> None:
    station = {"type": "container", "audioType": "audioBroadcast", "path": "airable:r/1", "title": "Qmusic"}
    folder = {"type": "container", "containerPlayable": True}
    amp = _Amp({("getRows", "airable:r"): {"rows": [station]}})
    await amp.play_in_container("airable:r", 0, folder)
    [(_, value)] = amp.activated()
    assert value["mediaRoles"] == station
    assert value["type"] is None


# ------------------------------------------------------------------ radio favorites


def _root(*paths: str) -> dict[str, Any]:
    return {"rows": [{"path": path, "title": path} for path in paths] + ["nonsense"]}


async def test_favorites_are_read_from_the_radio_section() -> None:
    rows = [
        {"title": "Qmusic", "path": f"{RADIOS}/fav/1", "id": "fav-1", "icon": "https://logo/1.png"},
        {"title": "Radio 10", "path": f"{RADIOS}/fav/2", "id": "fav-2", "icon": "skin:iconRadio"},
        {"title": "", "path": f"{RADIOS}/fav/3"},  # no title: left out
        {"title": "No path"},
        "nonsense",
    ]
    amp = _Amp(
        {
            ("getRows", PATH_AIRABLE_ROOT): _root("airable:x/feeds", RADIOS),
            ("getRows", f"{RADIOS}/favorites"): {"rows": rows},
        }
    )
    assert await amp.favorites_path() == f"{RADIOS}/favorites"
    assert await amp.favorites() == [
        {"title": "Qmusic", "path": f"{RADIOS}/fav/1", "id": "fav-1", "icon": "https://logo/1.png"},
        {"title": "Radio 10", "path": f"{RADIOS}/fav/2", "id": "fav-2", "icon": None},
    ]


def _favorite(number: int) -> dict[str, Any]:
    return {"title": f"Station {number}", "path": f"{RADIOS}/fav/{number}", "id": f"fav-{number}"}


class _Pages(_Amp):
    """The favorites folder with `total` stations, given 50 at a time like getRows does."""

    def __init__(self, total: int) -> None:
        super().__init__({("getRows", PATH_AIRABLE_ROOT): _root(RADIOS)})
        self.total = total
        self.pages: list[tuple[str, str]] = []

    async def _request(self, method: str, endpoint: str, *, params=None, payload=None, timeout=None) -> Any:
        if endpoint == "getRows" and (params or {}).get("path") == f"{RADIOS}/favorites":
            start, end = int(params["from"]), int(params["to"])
            self.pages.append((params["from"], params["to"]))
            return {"rows": [_favorite(n) for n in range(start, min(end, self.total))]}
        return await super()._request(method, endpoint, params=params, payload=payload, timeout=timeout)


@pytest.mark.parametrize(
    ("total", "pages", "found"),
    [
        (5, [("0", "50")], 5),  # an H150 with five favorites: one read, as before
        (50, [("0", "50"), ("50", "100")], 50),
        (60, [("0", "50"), ("50", "100")], 60),
        (450, [("0", "50"), ("50", "100"), ("100", "150"), ("150", "200")], 200),  # at most 200
    ],
)
async def test_more_than_50_favorites_are_read_in_pages(total: int, pages: list[tuple[str, str]], found: int) -> None:
    amp = _Pages(total)
    favorites = await amp.favorites()
    assert (amp.pages, len(favorites)) == (pages, found)
    assert favorites[-1]["title"] == f"Station {found - 1}"


async def test_no_radio_section_is_an_error() -> None:
    with pytest.raises(HegelError, match="No radio section"):
        await _Amp({("getRows", PATH_AIRABLE_ROOT): _root("airable:x/feeds")}).favorites()


# ------------------------------------------------------------------ push


async def test_subscribe_and_poll() -> None:
    amp = _Amp(
        {
            ("event/modifyQueue", "*"): "{queue-1}",
            ("event/pollQueue", "*"): [{"path": PATH_VOLUME, "itemValue": _i32(3)}, "nonsense"],
        }
    )
    assert await amp.subscribe((PATH_VOLUME,)) == "{queue-1}"
    method, endpoint, payload = amp.sent[0]
    assert (method, endpoint) == ("POST", "event/modifyQueue")
    assert payload["subscribe"] == [{"path": PATH_VOLUME, "type": "itemWithValue"}]
    assert await amp.poll("{queue-1}", 5) == [{"path": PATH_VOLUME, "itemValue": _i32(3)}]
    assert amp.sent[1][2] == {"queueId": "{queue-1}", "timeout": "5"}


@pytest.mark.parametrize("answer", ["", None, {"queueId": "x"}])
async def test_subscribe_with_an_odd_answer_is_an_error(answer: Any) -> None:
    with pytest.raises(HegelError, match="Unexpected modifyQueue"):
        await _Amp({("event/modifyQueue", "*"): answer}).subscribe()


async def test_poll_without_events() -> None:
    assert await _Amp({("event/pollQueue", "*"): None}).poll("{q}") == []


# ------------------------------------------------------------------ older models (IP control on TCP 50001)


class _Writer:
    def __init__(self) -> None:
        self.data = b""
        self.closed = False

    def write(self, data: bytes) -> None:
        self.data += data

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        self.waited = True


def _connection(monkeypatch: pytest.MonkeyPatch, reply: bytes | Exception | None) -> _Writer:
    """The TCP connection to port 50001, as a fake (the tests may not open sockets)."""
    writer = _Writer()
    seen: list[tuple[str, int]] = []

    class _Reader:
        async def readuntil(self, separator: bytes) -> bytes:
            if reply is None:
                await asyncio.sleep(1)  # never answers
            assert isinstance(reply, bytes)
            return reply

    async def open_connection(host: str, port: int, limit: int):
        assert limit == api.IP_CONTROL_READ_LIMIT  # an answer is a few bytes: no 64 KiB buffer
        seen.append((host, port))
        if isinstance(reply, Exception):
            raise reply
        return _Reader(), writer

    monkeypatch.setattr(api.asyncio, "open_connection", open_connection)
    writer.seen = seen  # type: ignore[attr-defined]
    return writer


@pytest.mark.parametrize(("reply", "expected"), [(b"-p.0\r", True), (b"-e.1\r", True), (b"HTTP/1.1\r", False)])
async def test_ip_control_answers(monkeypatch: pytest.MonkeyPatch, reply: bytes, expected: bool) -> None:
    writer = _connection(monkeypatch, reply)
    assert await async_has_ip_control("192.0.2.20", timeout=0.3) is expected
    assert writer.data == b"-p.?\r"  # only the power query, read-only
    assert writer.seen == [("192.0.2.20", api.IP_CONTROL_PORT)]  # type: ignore[attr-defined]
    assert writer.closed
    assert writer.waited


async def test_ip_control_without_an_answer_is_false(monkeypatch: pytest.MonkeyPatch) -> None:
    writer = _connection(monkeypatch, None)
    assert await async_has_ip_control("192.0.2.20", timeout=0.05) is False
    assert writer.closed


async def test_ip_control_on_a_closed_port_is_false(monkeypatch: pytest.MonkeyPatch) -> None:
    _connection(monkeypatch, ConnectionRefusedError())
    assert await async_has_ip_control("192.0.2.20", timeout=0.3) is False
