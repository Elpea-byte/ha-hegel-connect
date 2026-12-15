"""Searching internet radio and podcasts on the amplifier (#27)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.hegel_connect.api import HegelClient, HegelConnectionError, HegelError

from .conftest import FakeHegel

ENTITY = "media_player.hegel_h150"
HOST = "https://0000000000.airable.io"
# Search in the media browser exists from a newer Home Assistant on; the minimum version just does not offer it.
needs_search = pytest.mark.skipif(
    not hasattr(MediaPlayerEntityFeature, "SEARCH_MEDIA"), reason="this Home Assistant has no media search"
)
SECTIONS = {
    "rows": [
        {"title": "Radio", "path": f"airable:{HOST}/airable/radios"},
        {"title": "Podcasts", "path": f"airable:{HOST}/airable/feeds"},
    ]
}


RADIOS_ONLY = {"rows": [{"path": f"airable:{HOST}/airable/radios"}]}
# An amplifier that points to a form instead of giving the results directly: the client then uses the form.
NO_LIST: dict[str, Any] = {"rowsRedirect": "airable:form9", "rows": []}


def _station(title: str, number: int) -> dict[str, Any]:
    return {
        "title": title,
        "type": "container",
        "containerPlayable": True,
        "audioType": "audioBroadcast",
        "path": f"airable:{HOST}/id/airable/radio/{number}",
        "id": f"airable://airable/radio/{number}",
        "icon": f"http://static.airable.io/{number}.png",
    }


def _feed(title: str, number: int) -> dict[str, Any]:
    return {
        "title": title,
        "type": "container",
        "path": f"airable:{HOST}/id/airable/feed/{number}",
        "id": f"airable://airable/feed/{number}",
        "icon": f"http://static.airable.io/f{number}.png",
    }


def _podcast(title: str, number: int) -> dict[str, Any]:
    """A podcast as a search answers it on an H150 (feed folder, Airable's podcast service)."""
    return {
        **_feed(title, number),
        "containerType": "none",
        "mediaData": {"metaData": {"serviceID": "airablePodcasts"}},
    }


async def _setup(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def _search(hass: HomeAssistant, query: str, **extra: Any) -> list[dict[str, Any]]:
    response = await hass.services.async_call(
        "media_player",
        "search_media",
        {"entity_id": ENTITY, "search_query": query, **extra},
        blocking=True,
        return_response=True,
    )
    return response[ENTITY].as_dict()["result"]


@needs_search
async def test_search_is_offered(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    await _setup(hass, config_entry)
    features = hass.states.get(ENTITY).attributes["supported_features"]
    assert features & MediaPlayerEntityFeature.SEARCH_MEDIA


@needs_search
async def test_the_search_gives_stations(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("Radio 10", 1), _station("Radio 10 - 80s Hits", 2)]}
    await _setup(hass, config_entry)
    result = await _search(hass, "radio 10")
    assert [(item["title"], item["media_class"]) for item in result] == [
        ("Radio 10", "channel"),
        ("Radio 10 - 80s Hits", "channel"),
    ]
    station = result[0]
    assert station["can_play"] and not station["can_expand"]
    assert station["media_content_type"] == "hegel_path"
    assert station["media_content_id"] == f"airable:{HOST}/id/airable/radio/1"
    assert station["thumbnail"] == "http://static.airable.io/1.png"
    assert fake_hegel[-1].searches == [("radio", "radio 10")]


@needs_search
async def test_a_found_station_starts_like_a_favorite(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("Sublime", 5)]}
    await _setup(hass, config_entry)
    found = (await _search(hass, "sublime"))[0]
    await hass.services.async_call(
        "media_player",
        "play_media",
        {
            "entity_id": ENTITY,
            "media_content_type": found["media_content_type"],
            "media_content_id": found["media_content_id"],
        },
        blocking=True,
    )
    assert ("play_path", f"airable:{HOST}/id/airable/radio/5") in fake_hegel[-1].calls


@pytest.mark.parametrize("filter_classes", [["channel"], ["music"], ["podcast", "channel"]])
@needs_search
async def test_a_filter_for_stations_searches_radio(
    hass: HomeAssistant, fake_hegel, config_entry, filter_classes: list[str]
) -> None:
    FakeHegel.search_results = {"radio": [_station("A", 1)]}
    await _setup(hass, config_entry)
    assert len(await _search(hass, "x", media_filter_classes=filter_classes)) == 1


@pytest.mark.parametrize("filter_classes", [["album"], ["artist"], ["track"]])
@needs_search
async def test_a_filter_the_amplifier_cannot_search_finds_nothing(
    hass: HomeAssistant, fake_hegel, config_entry, filter_classes: list[str]
) -> None:
    """Asking to play the album X must not start a radio station called X."""
    FakeHegel.search_results = {"radio": [_station("A", 1)], "podcast": [_podcast("B", 2)]}
    await _setup(hass, config_entry)
    assert await _search(hass, "x", media_filter_classes=filter_classes) == []
    assert fake_hegel[-1].searches == []


@pytest.mark.parametrize("filter_classes", [["podcast"], ["episode"], ["podcast", "episode"]])
@needs_search
async def test_a_podcast_filter_searches_podcasts_only(
    hass: HomeAssistant, fake_hegel, config_entry, filter_classes: list[str]
) -> None:
    FakeHegel.search_results = {"radio": [_station("A", 1)], "podcast": [_podcast("Nieuwsweekend", 7)]}
    await _setup(hass, config_entry)
    result = await _search(hass, "nieuws", media_filter_classes=filter_classes)
    assert [(item["title"], item["media_class"]) for item in result] == [("Nieuwsweekend", "podcast")]
    podcast = result[0]
    assert podcast["can_expand"] and not podcast["can_play"]  # open it to pick an episode
    assert podcast["media_content_id"] == f"airable:{HOST}/id/airable/feed/7"
    assert fake_hegel[-1].searches == [("podcast", "nieuws")]


@needs_search
async def test_radio_and_podcasts_together_put_radio_first(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("NPO Radio 1", 1)], "podcast": [_podcast("NOS Nieuws", 2)]}
    await _setup(hass, config_entry)
    result = await _search(hass, "nos", media_filter_classes=["channel", "podcast"])
    assert [item["media_class"] for item in result] == ["channel", "podcast"]


@needs_search
async def test_without_a_filter_only_radio_is_searched(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """Assist plays the first result: "play Qmusic" must stay a station, not a podcast."""
    FakeHegel.search_results = {"radio": [_station("A", 1)], "podcast": [_podcast("B", 2)]}
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "x")] == ["A"]
    assert fake_hegel[-1].searches == [("radio", "x")]


@needs_search
async def test_a_failing_podcast_search_keeps_the_stations(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("A", 1)], "podcast": HegelError("form gone")}
    await _setup(hass, config_entry)
    result = await _search(hass, "x", media_filter_classes=["channel", "podcast"])
    assert [item["title"] for item in result] == ["A"]


@needs_search
async def test_both_searches_failing_is_an_error(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": HegelError("a"), "podcast": HegelError("b")}
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError):
        await _search(hass, "zzz", media_filter_classes=["channel", "podcast"])


@needs_search
async def test_nothing_found_is_an_empty_list(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": []}
    await _setup(hass, config_entry)
    assert await _search(hass, "zzzz") == []


@needs_search
async def test_a_failing_search_tells_the_user_why(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": HegelError("boom")}
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError, match="boom"):
        await _search(hass, "radio 10")


@needs_search
async def test_a_matching_favorite_comes_first_and_is_not_listed_twice(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    """Assist plays the first result: 'play qmusic' must start the favorite (the fake one is 'Qmusic', id fav-1)."""
    twin = {**_station("Qmusic", 5), "id": "fav-1"}
    FakeHegel.search_results = {"radio": [twin, _station("Qmusic Foute Uur", 6)]}
    await _setup(hass, config_entry)
    result = await _search(hass, "qmusic")
    assert [(item["title"], item["media_content_id"]) for item in result] == [
        ("Qmusic", "airable:fav/qmusic"),
        ("Qmusic Foute Uur", f"airable:{HOST}/id/airable/radio/6"),
    ]


@needs_search
async def test_the_favorite_is_still_found_when_the_search_fails(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": HegelError("boom")}
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "QMUSIC")] == ["Qmusic"]


@needs_search
async def test_the_media_search_and_play_intent_starts_the_favorite(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    """What Assist does for 'play Qmusic on the amplifier': search, then play the first result."""
    from homeassistant.components.media_player import intent as media_player_intent
    from homeassistant.helpers import intent

    FakeHegel.search_results = {"radio": [_station("Qmusic Foute Uur", 6)]}
    await _setup(hass, config_entry)
    await media_player_intent.async_setup_intents(hass)
    await intent.async_handle(
        hass, "test", "HassMediaSearchAndPlay", {"search_query": {"value": "qmusic"}, "name": {"value": ENTITY}}
    )
    assert ("play_path", "airable:fav/qmusic") in fake_hegel[-1].calls


# ------------------------------------------------------------------ the client against recorded-style answers


class _Replies:
    """A session that answers request after request from a list, and remembers what was asked."""

    def __init__(self, bodies: list[Any]) -> None:
        self.bodies = list(bodies)
        self.asked: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any):
        self.asked.append((method, url.rsplit("/", 1)[-1], kwargs.get("params") or kwargs.get("json") or {}))
        body = json.dumps(self.bodies.pop(0)).encode()

        class _Response:
            status = 200
            charset = "utf-8"

            def __init__(self) -> None:
                self.content = self

            async def iter_chunked(self, size: int):
                yield body

        class _Context:
            async def __aenter__(self_inner):
                return _Response()

            async def __aexit__(self_inner, *exc):
                return False

        return _Context()


def _filters() -> list[dict[str, Any]]:
    return [
        {
            "title": name,
            "type": "container",
            "path": f"airable:{HOST}/x/{i}",
            "id": f"airable://airable/radios/filter/filter.{i}",
        }
        for i, name in enumerate(["By Location", "By Language", "By Genre"])
    ]


async def test_the_client_follows_the_form_like_the_web_client() -> None:
    results_path = f"airable:{HOST}/airable/radios/search\\?q\\=Radio%2010"
    session = _Replies(
        [
            {
                "rows": [
                    {"title": "Radio", "path": f"airable:{HOST}/airable/radios"},
                    {"title": "Podcasts", "path": f"airable:{HOST}/airable/feeds"},
                ]
            },
            NO_LIST,
            {"rowsRedirect": "airable:form7", "rows": []},
            True,
            {"xclass": "NsdkActionReply", "result": {"path": results_path}},
            {"rowsCount": 349, "rows": [*_filters(), _station("Radio 10", 1), _station("Radio 10 - 60s", 2)]},
        ]
    )
    client = HegelClient("192.0.2.10", session)  # type: ignore[arg-type]
    rows = await client.search_airable("radio", "  Radio 10 ")
    assert [r["title"] for r in rows] == ["Radio 10", "Radio 10 - 60s"]  # the three filter rows are left out
    assert [(m, e) for m, e, _ in session.asked] == [
        ("GET", "getRows"),
        ("GET", "getRows"),
        ("GET", "getRows"),
        ("POST", "setData"),
        ("POST", "setData"),
        ("GET", "getRows"),
    ]
    # The form is the one the search node redirects to (the number changes), the text is trimmed,
    # and the result path goes back exactly as the amplifier gave it (it contains \\? and \\=).
    assert session.asked[2][2]["path"] == f"airable:{HOST}/airable/radios/search"
    assert session.asked[3][2] == {
        "path": "airable:form7:q",
        "role": "value",
        "value": {"type": "string_", "string_": "Radio 10"},
    }
    assert session.asked[4][2] == {"path": "airable:form7:submit", "role": "activate", "value": {}}
    assert session.asked[5][2]["path"] == results_path
    assert session.asked[5][2]["from"] == "0" and session.asked[5][2]["to"] == "19"


async def test_the_results_are_read_directly_without_a_form() -> None:
    """The path is the one the form of an H150 answers with; no form is made, and nothing is written."""
    session = _Replies([RADIOS_ONLY, {"rowsCount": 349, "rows": [*_filters(), _station("Radio 10", 1)]}])
    client = HegelClient("192.0.2.10", session)  # type: ignore[arg-type]
    assert [r["title"] for r in await client.search_airable("radio", " Radio 10 ")] == ["Radio 10"]
    assert [(method, endpoint) for method, endpoint, _ in session.asked] == [("GET", "getRows"), ("GET", "getRows")]
    assert session.asked[1][2] == {
        "path": f"airable:{HOST}/airable/radios/search\\?q\\=Radio%2010",
        "roles": "@all",
        "from": "0",
        "to": "19",
    }


@pytest.mark.parametrize("rows", [[], _filters()])
async def test_nothing_found_does_not_try_the_form(rows: list[Any]) -> None:
    """An empty list is an answer (an H150 still gives the three filter rows when nothing is found)."""
    session = _Replies([RADIOS_ONLY, {"rowsCount": len(rows), "rows": rows}])
    assert await HegelClient("192.0.2.10", session).search_airable("radio", "zzzzqq") == []  # type: ignore[arg-type]
    assert len(session.asked) == 2


async def test_the_text_of_a_direct_search_is_escaped() -> None:
    session = _Replies([RADIOS_ONLY, {"rows": _filters()}])
    await HegelClient("192.0.2.10", session).search_airable("radio", "AC/DC & 1=2?\\")  # type: ignore[arg-type]
    assert session.asked[1][2]["path"].endswith("/search\\?q\\=AC%2FDC%20%26%201%3D2%3F%5C")


async def test_an_error_on_the_direct_list_uses_the_form() -> None:
    client = HegelClient("192.0.2.10", None)  # type: ignore[arg-type]

    async def get_rows(path: str, start: int = 0, count: int = 50) -> dict[str, Any]:
        if path == "airable:":
            return RADIOS_ONLY
        if "/search\\?q" in path:
            raise HegelError("getRows 500")
        return {"rows": [_station("one", 1)]} if path == "results" else {"rowsRedirect": "airable:form1"}

    async def submit(form: str, query: str) -> str:
        return "results"

    client.get_rows = get_rows  # type: ignore[method-assign,assignment]
    client._submit_search = submit  # type: ignore[method-assign]
    assert [r["title"] for r in await client.search_airable("radio", "one")] == ["one"]


async def test_a_gone_amplifier_is_asked_for_the_results_once() -> None:
    client = HegelClient("192.0.2.10", None)  # type: ignore[arg-type]
    asked: list[str] = []

    async def get_rows(path: str, start: int = 0, count: int = 50) -> dict[str, Any]:
        asked.append(path)
        if path == "airable:":
            return RADIOS_ONLY
        raise HegelConnectionError("no answer")

    client.get_rows = get_rows  # type: ignore[method-assign,assignment]
    with pytest.raises(HegelConnectionError):
        await client.search_airable("radio", "one")
    assert len(asked) == 2


async def test_the_client_can_search_podcasts_too() -> None:
    """The client searches podcasts the same way as radio (only the kind differs)."""
    session = _Replies(
        [
            {
                "rows": [
                    {"title": "Radio", "path": f"airable:{HOST}/airable/radios"},
                    {"title": "Podcasts", "path": f"airable:{HOST}/airable/feeds"},
                ]
            },
            NO_LIST,
            {"rowsRedirect": "airable:form2", "rows": []},
            True,
            {"result": {"path": f"airable:{HOST}/airable/feeds/search\\?q\\=nieuws"}},
            {"rows": [*_filters(), _feed("Nieuwsweekend", 3)]},
        ]
    )
    client = HegelClient("192.0.2.10", session)  # type: ignore[arg-type]
    assert [r["title"] for r in await client.search_airable("podcast", "nieuws")] == ["Nieuwsweekend"]
    assert session.asked[2][2]["path"] == f"airable:{HOST}/airable/feeds/search"


async def test_an_empty_search_asks_nothing() -> None:
    session = _Replies([])
    assert await HegelClient("192.0.2.10", session).search_airable("radio", "   ") == []  # type: ignore[arg-type]
    assert session.asked == []


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ([{"rows": []}], "No radios section found"),
        ([RADIOS_ONLY, NO_LIST, {"rows": []}], "no search form"),
        (
            [
                RADIOS_ONLY,
                NO_LIST,
                {"rowsRedirect": "airable:form1"},
                True,
                {"result": {}},
            ],
            "no result list",
        ),
    ],
)
async def test_a_search_that_cannot_run_says_why(answers: list[Any], message: str) -> None:
    client = HegelClient("192.0.2.10", _Replies(answers))  # type: ignore[arg-type]
    with pytest.raises(HegelError, match=message):
        await client.search_airable("radio", "x")


def _search_answers(form: str, query: str) -> list[Any]:
    return [
        True,
        {"result": {"path": rf"airable:{HOST}/airable/radios/search\?q\={query}"}},
        {"rows": [_station(query, 1)]},
    ]


async def test_the_search_form_is_used_again() -> None:
    """Every new form stays in the amplifier until it loses power: the second search reuses the first."""
    session = _Replies(
        [
            RADIOS_ONLY,
            NO_LIST,
            {"rowsRedirect": "airable:form3", "rows": []},
            *_search_answers("form3", "one"),
            RADIOS_ONLY,
            NO_LIST,
            *_search_answers("form3", "two"),
        ]
    )
    client = HegelClient("192.0.2.10", session)  # type: ignore[arg-type]
    assert [r["title"] for r in await client.search_airable("radio", "one")] == ["one"]
    assert [r["title"] for r in await client.search_airable("radio", "two")] == ["two"]
    forms = [p["path"] for m, e, p in session.asked if e == "setData" and p.get("role") == "value"]
    assert forms == ["airable:form3:q", "airable:form3:q"]
    assert [p["path"] for m, e, p in session.asked if e == "getRows" and str(p.get("path")).endswith("/search")] == [
        f"airable:{HOST}/airable/radios/search"
    ]  # the form was asked for once


async def test_a_form_that_is_gone_is_replaced() -> None:
    """After a power cut the old form no longer exists: the search asks for a new one."""

    class _Gone(_Replies):
        writes = 0

        def request(self, method: str, url: str, **kwargs: Any):
            if "airable:form3:q" in json.dumps(kwargs.get("json") or {}):
                self.writes += 1
                if self.writes > 1:  # the first search works, the form is gone for the second
                    raise HegelError("setData 500")
            return super().request(method, url, **kwargs)

    session = _Gone(
        [
            RADIOS_ONLY,
            NO_LIST,
            {"rowsRedirect": "airable:form3", "rows": []},
            *_search_answers("form3", "one"),
            RADIOS_ONLY,
            NO_LIST,
            {"rowsRedirect": "airable:form1", "rows": []},
            *_search_answers("form1", "two"),
        ]
    )
    client = HegelClient("192.0.2.10", session)  # type: ignore[arg-type]
    await client.search_airable("radio", "one")
    assert [r["title"] for r in await client.search_airable("radio", "two")] == ["two"]
    assert client._search_forms[f"airable:{HOST}/airable/radios"] == "airable:form1"


def test_the_search_node_is_not_shown_in_the_browser() -> None:
    from custom_components.hegel_connect.media_player import _child

    search = {"title": "Search", "type": "container", "path": f"airable:{HOST}/airable/radios/search"}
    assert _child(search, "airable:", 0, {}) is None
    assert _child(_station("Qmusic", 1), "airable:", 0, {}) is not None


# ------------------------------------------------------------------ stations with the same name (0.8)


def _details(slogan: str, *rates: int) -> dict[str, Any]:
    """getData of a station as an H150 answers it (slogan and resources, other keys left out)."""
    return {
        "type": "container",
        "mediaData": {
            "metaData": {"radioStation": True, "slogan": slogan},
            "resources": [{"mimeType": "audio/mpeg", "bitRate": rate} for rate in rates],
        },
    }


def _raw(number: int, details: dict[str, Any]) -> None:
    FakeHegel.raw[f"airable:{HOST}/id/airable/radio/{number}"] = details


@needs_search
async def test_stations_with_the_same_name_get_their_slogan(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """Seen on an H150: three "Classic FM" with different slogans (one empty)."""
    FakeHegel.search_results = {
        "radio": [_station("Classic FM", 1), _station("Classic FM", 2), _station("Classic FM", 3), _station("Joe", 4)]
    }
    _raw(1, _details("The World's Greatest Music", 128000, 48000))
    _raw(2, _details("", 256000))
    _raw(3, _details("Toute la musique classique", 128000, 64000))
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "classic")] == [
        "Classic FM (The World's Greatest Music)",
        "Classic FM (256 kbps)",  # no slogan: its bitrate, which no other Classic FM has (seen on an H150)
        "Classic FM (Toute la musique classique)",
        "Joe",
    ]


@needs_search
async def test_the_same_slogan_uses_the_bitrate(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("Radio X", 1), _station("Radio X", 2)]}
    _raw(1, _details("Rock", 128000, 48000))
    _raw(2, _details("Rock", 320000))
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "x")] == ["Radio X (320 kbps)", "Radio X (128 kbps)"]


@needs_search
async def test_stations_that_report_the_same_stay_as_they_are(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """Seen on an H150: Qmusic in the Netherlands and in Belgium have the same slogan and bitrates."""
    FakeHegel.search_results = {"radio": [_station("Qmusic", 1), _station("Qmusic", 2)]}
    _raw(1, _details("Q sounds better with you", 128000, 96000))
    _raw(2, _details("Q sounds better with you", 128000, 96000))
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "be")] == ["Qmusic", "Qmusic"]


@needs_search
async def test_unique_names_are_not_read_or_changed(hass: HomeAssistant, fake_hegel, config_entry, monkeypatch) -> None:
    FakeHegel.search_results = {"radio": [_station("Sublime", 1), _station("Joe", 2)]}
    reads: list[str] = []

    async def get_raw(self, path: str, roles: str = "@all") -> dict:
        reads.append(path)
        return {}

    await _setup(hass, config_entry)
    monkeypatch.setattr(FakeHegel, "get_raw", get_raw)
    assert [item["title"] for item in await _search(hass, "xyz")] == ["Sublime", "Joe"]
    assert reads == []


@needs_search
async def test_a_favorite_with_the_same_name_is_told_apart_too(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """Classic FM (one country) as a favorite, another Classic FM in the search: both get their slogan."""
    FakeHegel.search_results = {"radio": [_station("Classic FM", 2)]}
    _raw(2, _details("Toute la musique classique", 128000))
    FakeHegel.raw["airable:fav/classic"] = _details("The World's Greatest Music", 128000)

    async def favorites(self) -> list[dict]:
        return [{"title": "Classic FM", "path": "airable:fav/classic", "id": "fav-classic", "icon": None}]

    from unittest.mock import patch

    with patch.object(FakeHegel, "favorites", favorites):
        await _setup(hass, config_entry)
        titles = [item["title"] for item in await _search(hass, "classic")]
    assert titles == ["Classic FM (The World's Greatest Music)", "Classic FM (Toute la musique classique)"]


@needs_search
async def test_no_answer_while_telling_apart_keeps_the_names_without_more_waits(
    hass: HomeAssistant, fake_hegel, config_entry, monkeypatch
) -> None:
    FakeHegel.search_results = {"radio": [_station("Radio X", 1), _station("Radio X", 2), _station("Radio Y", 3)]}
    reads: list[str] = []

    async def gone(self, path: str, roles: str = "@all") -> dict:
        reads.append(path)
        raise HegelConnectionError("no answer (TimeoutError)")

    await _setup(hass, config_entry)
    monkeypatch.setattr(FakeHegel, "get_raw", gone)
    assert [item["title"] for item in await _search(hass, "zzz")] == ["Radio X", "Radio X", "Radio Y"]
    assert len(reads) == 1  # nothing more after the amplifier stopped answering


@needs_search
async def test_the_bitrate_is_rounded(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("Radio X", 1), _station("Radio X", 2)]}
    _raw(1, _details("", 127999))
    _raw(2, _details("", 256000))
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "zzz")] == ["Radio X (128 kbps)", "Radio X (256 kbps)"]


@needs_search
async def test_a_station_without_a_slogan_gets_its_bitrate_also_when_one_with_a_slogan_has_it(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    FakeHegel.search_results = {"radio": [_station("Name", 1), _station("Name", 2), _station("Name", 3)]}
    _raw(1, _details("Slogan A", 128000))
    _raw(2, _details("", 128000))
    _raw(3, _details("Slogan B", 192000))
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "zzz")] == [
        "Name (Slogan A)",
        "Name (128 kbps)",
        "Name (Slogan B)",
    ]


async def test_the_reused_form_on_a_gone_amplifier_is_not_replaced() -> None:
    """No new search form while the amplifier does not answer: it would not help, and every form stays."""
    client = HegelClient("192.0.2.10", None)  # type: ignore[arg-type]
    calls: list[str] = []

    async def get_rows(path: str, start: int = 0, count: int = 50) -> dict:
        if "/search" in path:
            raise HegelError("no direct results")
        calls.append(f"rows {path}")
        return {"rows": [{"path": "airable:x/radios", "title": "Radio"}]}

    async def submit(form: str, query: str) -> str:
        calls.append(f"submit {form}")
        raise HegelConnectionError("no answer")

    client.get_rows = get_rows  # type: ignore[method-assign]
    client._submit_search = submit  # type: ignore[method-assign]
    client._search_forms["airable:x/radios"] = "airable:form1"
    with pytest.raises(HegelConnectionError):
        await client.search_airable("radio", "qmusic")
    assert calls == ["rows airable:", "submit airable:form1"]
    assert client._search_forms == {"airable:x/radios": "airable:form1"}


async def test_an_unknown_kind_is_refused_instead_of_searching_podcasts() -> None:
    session = _Replies([])
    client = HegelClient("192.0.2.10", session)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="radio' or 'podcast"):
        await client.search_airable("radios", "Qmusic")  # type: ignore[arg-type]
    assert session.asked == []


async def test_two_searches_at_once_each_get_their_own_answer() -> None:
    """The amplifier has one text per form: a second search must wait until the first has its results."""

    class _Amplifier:
        """Answers like an H150 and gives the event loop a turn on every request, as a real network does."""

        def __init__(self) -> None:
            self.text = ""
            self.asked: list[str] = []

        def request(self, method: str, url: str, **kwargs: Any) -> Any:
            body = kwargs.get("json") or {}
            path = str((kwargs.get("params") or {}).get("path") or body.get("path") or "")
            amp = self

            async def answer() -> Any:
                await asyncio.sleep(0)
                amp.asked.append(path)
                if path == "airable:form5:q":
                    amp.text = body["value"]["string_"]
                    return True
                if path == "airable:form5:submit":
                    return {"result": {"path": f"results/{amp.text}"}}
                if path.startswith("results/"):
                    return {"rows": [_station(path.removeprefix("results/"), 1)]}
                if "/search\\?q" in path:
                    return NO_LIST
                if path.endswith("/search"):
                    return {"rowsRedirect": "airable:form5", "rows": []}
                return RADIOS_ONLY

            class _Response:
                status = 200
                charset = "utf-8"

                def __init__(self, data: bytes) -> None:
                    self.content = self
                    self._data = data

                async def iter_chunked(self, size: int):
                    yield self._data

            class _Context:
                async def __aenter__(self_inner) -> _Response:
                    return _Response(json.dumps(await answer()).encode())

                async def __aexit__(self_inner, *exc: Any) -> bool:
                    return False

            return _Context()

    client = HegelClient("192.0.2.10", _Amplifier())  # type: ignore[arg-type]
    one, two = await asyncio.gather(client.search_airable("radio", "one"), client.search_airable("radio", "two"))
    assert ([r["title"] for r in one], [r["title"] for r in two]) == (["one"], ["two"])


# ------------------------------------------------------------------ own country and bitrate (0.9)


@needs_search
@pytest.mark.parametrize("country", ["NL", None])
async def test_the_country_of_home_assistant_is_searched(
    hass: HomeAssistant, fake_hegel, config_entry, country: str | None
) -> None:
    hass.config.country = country
    FakeHegel.search_results = {"radio": [_station("Sublime", 1)]}
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "sublime")] == ["Sublime"]
    assert fake_hegel[-1].search_countries == [country]


@needs_search
async def test_the_country_tells_apart_what_is_the_same_otherwise(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    """Qmusic in the Netherlands and in Belgium: the same slogan and bitrates on an H150."""
    FakeHegel.search_results = {"radio": [{**_station("Qmusic", 1), "country": "NL"}, _station("Qmusic", 2)]}
    _raw(1, _details("Q sounds better with you", 128000, 96000))
    _raw(2, _details("Q sounds better with you", 128000, 96000))
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "zzz")] == ["Qmusic (NL)", "Qmusic"]


@needs_search
async def test_a_favorite_gets_its_country_from_the_search(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """The favorite is left out of the results, but the search knew its country."""
    favorite = {**_station("Qmusic", 5), "id": "fav-1", "country": "NL"}
    FakeHegel.search_results = {"radio": [favorite, _station("Qmusic", 2)]}
    same = _details("Q sounds better with you", 128000)
    FakeHegel.raw["airable:fav/qmusic"] = same
    _raw(2, same)
    await _setup(hass, config_entry)
    assert [item["title"] for item in await _search(hass, "qmusic")] == ["Qmusic (NL)", "Qmusic"]


@needs_search
async def test_the_best_bitrate_of_the_same_station_comes_first(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    FakeHegel.search_results = {"radio": [_station("Radio X", 1), _station("Joe", 2), _station("Radio X", 3)]}
    _raw(1, _details("Rock", 128000, 48000))
    _raw(3, _details("Rock", 320000))
    await _setup(hass, config_entry)
    found = await _search(hass, "zzz")
    assert [item["title"] for item in found] == ["Radio X (320 kbps)", "Joe", "Radio X (128 kbps)"]
    assert found[0]["media_content_id"].endswith("/radio/3")


@needs_search
async def test_a_higher_bitrate_abroad_does_not_pass_the_own_country(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    """Two stations of the own country are ordered by bitrate; the one from elsewhere stays behind them."""
    FakeHegel.search_results = {
        "radio": [
            {**_station("Radio X", 1), "country": "NL"},
            {**_station("Radio X", 2), "country": "NL"},
            _station("Radio X", 3),
        ]
    }
    _raw(1, _details("Hits", 96000))
    _raw(2, _details("Rock", 192000))
    _raw(3, _details("Hits", 320000))
    await _setup(hass, config_entry)
    found = [item["media_content_id"].rsplit("/", 1)[-1] for item in await _search(hass, "zzz")]
    assert found == ["2", "1", "3"]


@needs_search
async def test_the_favorite_stays_first_also_with_a_lower_bitrate(
    hass: HomeAssistant, fake_hegel, config_entry
) -> None:
    FakeHegel.search_results = {"radio": [_station("Qmusic", 2)]}
    FakeHegel.raw["airable:fav/qmusic"] = _details("Q", 64000)
    _raw(2, _details("Q", 320000))
    await _setup(hass, config_entry)
    assert (await _search(hass, "qmusic"))[0]["media_content_id"] == "airable:fav/qmusic"


@needs_search
async def test_slow_details_are_not_waited_for(hass: HomeAssistant, fake_hegel, config_entry, monkeypatch) -> None:
    """The stations that did answer are told apart; the group with the slow one keeps its names and order."""
    from custom_components.hegel_connect import media_player

    FakeHegel.search_results = {
        "radio": [_station("Radio X", 1), _station("Radio X", 2), _station("Radio Y", 3), _station("Radio Y", 4)]
    }
    await _setup(hass, config_entry)

    async def get_raw(self, path: str, roles: str = "@all") -> dict:
        number = int(path.rsplit("/", 1)[-1])
        if number == 2:
            await asyncio.sleep(30)
        return _details(f"Slogan {number}", 128000)

    monkeypatch.setattr(FakeHegel, "get_raw", get_raw)
    monkeypatch.setattr(media_player, "_DETAIL_TIMEOUT", 0.05)
    async with asyncio.timeout(5):
        titles = [item["title"] for item in await _search(hass, "zzz")]
    assert titles == ["Radio X", "Radio X", "Radio Y (Slogan 3)", "Radio Y (Slogan 4)"]


@needs_search
async def test_at_most_four_details_at_once_and_no_station_twice(
    hass: HomeAssistant, fake_hegel, config_entry, monkeypatch
) -> None:
    FakeHegel.search_results = {"radio": [_station("Radio X", number) for number in range(9)]}
    await _setup(hass, config_entry)
    busy, most, reads = 0, 0, []

    async def get_raw(self, path: str, roles: str = "@all") -> dict:
        nonlocal busy, most
        reads.append(path)
        busy += 1
        most = max(most, busy)
        await asyncio.sleep(0)
        busy -= 1
        return _details("", 128000)

    monkeypatch.setattr(FakeHegel, "get_raw", get_raw)
    await _search(hass, "zzz")
    assert most == 4
    assert len(reads) == len(set(reads)) == 9


async def test_the_recorded_classic_fm_keeps_the_order_of_the_amplifier() -> None:
    """The UK station (128 kbps) stays before the one in Bulgaria (256 kbps): another station, not a better one."""
    from pathlib import Path

    from custom_components.hegel_connect.media_player import _best_first

    recorded = json.loads((Path(__file__).parent / "fixtures" / "h150_radio_search.json").read_text(encoding="utf-8"))
    stations = [
        (
            {"title": raw["title"], "path": path},
            {
                "slogan": raw["mediaData"]["metaData"].get("slogan"),
                "bitrate": max(r["bitRate"] for r in raw["mediaData"]["resources"]) // 1000,
                "country": None,
            },
        )
        for path, raw in recorded["stations"].items()
        if raw["title"] == "Classic FM"
    ]
    assert [detail["bitrate"] for _, detail in stations] == [128, 256, 128]
    assert _best_first(stations) == stations
