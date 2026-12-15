"""Stations of the own country first (search_airable with a country), on the answers of a real H150.

The recording (2026-12-15): the normal results, the same search within the Netherlands or Belgium, and the
details of the stations that share a name. Nothing was played.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote_plus

import pytest

from custom_components.hegel_connect import api
from custom_components.hegel_connect.api import HegelClient, HegelConnectionError, HegelError
from custom_components.hegel_connect.places import AIRABLE_PLACES

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "h150_radio_search.json").read_text(encoding="utf-8"))
COUNTRIES = {AIRABLE_PLACES[code]: answers for code, answers in RECORDED["country"].items()}


class _Amplifier(HegelClient):
    """Answers the reads of a search from the recording."""

    def __init__(self, country: Any = None) -> None:
        super().__init__("192.0.2.10", None)  # type: ignore[arg-type]
        self.country = country  # what the search within a country does instead: an error, an answer, or a wait
        self.asked: list[str] = []

    async def _submit_search(self, form: str, query: str) -> str:
        await asyncio.sleep(0)
        return f"results/{query}"

    async def get_rows(
        self, path: str, start: int = 0, count: int = 50, timeout: float | None = None
    ) -> dict[str, Any]:
        self.asked.append(path)
        await asyncio.sleep(0)
        if path == "airable:":
            return RECORDED["sections"]
        if path.endswith("/search"):
            return {"rowsRedirect": "airable:form1", "rows": []}
        if path.startswith("results/"):
            return RECORDED["search"].get(path.removeprefix("results/"), {"rows": []})
        assert "/airable/radios/filter\\?o\\=" in path
        if isinstance(self.country, Exception):
            raise self.country
        if isinstance(self.country, float):
            await asyncio.sleep(self.country)
        if isinstance(self.country, dict):
            return self.country
        place, _, query = path.partition("\\?o\\=")[2].partition("&q\\=")
        return COUNTRIES[place].get(unquote_plus(query), {"rows": []})

    async def titles(self, query: str, country: str | None, limit: int = 20) -> list[tuple[str, str | None]]:
        rows = await self.search_airable("radio", query, limit, country=country)
        return [(row["title"], row.get("country")) for row in rows]


def _plain(query: str) -> list[str]:
    return [row["title"] for row in RECORDED["search"][query]["rows"] if "/filter" not in row["id"]]


async def test_the_station_of_the_own_country_comes_first() -> None:
    """Without a country "Radio 2" starts with Radio 21 Hannover, as the amplifier gives it."""
    assert (await _Amplifier().titles("Radio 2", None))[0] == ("Radio 21 Hannover", None)
    found = await _Amplifier().titles("Radio 2", "NL")
    assert found[0] == ("NPO Radio 2", "NL")
    assert ("Radio 21 Hannover", None) in found


@pytest.mark.parametrize("query", ["Sky Radio", "Qmusic"])
async def test_the_main_station_of_the_own_country_stays_first(query: str) -> None:
    assert (await _Amplifier().titles(query, "NL"))[0] == (query, "NL")


async def test_the_same_search_in_belgium_starts_with_the_belgian_station() -> None:
    dutch = await _Amplifier().search_airable("radio", "Qmusic", country="NL")
    belgian = await _Amplifier().search_airable("radio", "Qmusic", country="be")
    assert [dutch[0]["title"], belgian[0]["title"]] == ["Qmusic", "Qmusic"]
    assert dutch[0]["id"] != belgian[0]["id"]
    assert belgian[0]["country"] == "BE"
    assert dutch[0]["id"] in [row["id"] for row in belgian]


async def test_stations_that_hardly_match_do_not_go_first() -> None:
    """Classic FM in the Netherlands gives Beat FM, Coast-FM and Classic Hits 106: not what was asked for."""
    assert await _Amplifier().titles("Classic FM", "NL") == [(title, None) for title in _plain("Classic FM")]


@pytest.mark.parametrize("query", ["Sky Radio", "Qmusic", "Radio 2", "Classic FM"])
async def test_no_station_twice_and_not_more_than_the_limit(query: str) -> None:
    rows = await _Amplifier().search_airable("radio", query, country="NL")
    ids = [row["id"] for row in rows]
    assert len(ids) == len(set(ids)) <= 20
    assert len(await _Amplifier().search_airable("radio", query, 5, country="NL")) == 5


@pytest.mark.parametrize(
    "country",
    [
        HegelError("getRows 500"),
        HegelConnectionError("no answer"),
        {},
        {"rows": 7},
        # What an unknown place number gives: rows without a title.
        {"rows": [{"path": "airable:x", "id": "airable://x"}, None, {"title": "Qmusic"}]},
    ],
)
async def test_a_failing_country_search_changes_nothing(country: Any) -> None:
    assert await _Amplifier(country).titles("Qmusic", "NL") == [(title, None) for title in _plain("Qmusic")]


@pytest.mark.parametrize("country", [None, "", "ZZ"])
async def test_no_or_an_unknown_country_asks_nothing_extra(country: str | None) -> None:
    amplifier = _Amplifier()
    assert await amplifier.titles("Qmusic", country) == [(title, None) for title in _plain("Qmusic")]
    assert not [path for path in amplifier.asked if "/filter" in path]


async def test_a_slow_country_search_is_not_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "COUNTRY_TIMEOUT", 0.01)
    async with asyncio.timeout(2):
        assert await _Amplifier(30.0).titles("Qmusic", "NL") == [(title, None) for title in _plain("Qmusic")]


async def test_a_failed_search_stops_the_country_search_too() -> None:
    class _Broken(_Amplifier):
        async def _submit_search(self, form: str, query: str) -> str:
            raise HegelError("boom")

    before = asyncio.all_tasks()
    with pytest.raises(HegelError, match="boom"):
        await _Broken(30.0).search_airable("radio", "Qmusic", country="NL")
    await asyncio.sleep(0)
    assert asyncio.all_tasks() == before


async def test_podcasts_are_not_searched_by_country() -> None:
    amplifier = _Amplifier()
    assert await amplifier.search_airable("podcast", "nieuws", country="NL") == []
    assert not [path for path in amplifier.asked if "/filter" in path]


async def test_the_text_is_written_safely_into_the_path() -> None:
    amplifier = _Amplifier({})
    await amplifier.search_airable("radio", "R&B = \\ Café", country="NL")
    place = AIRABLE_PLACES["NL"]
    asked = [path for path in amplifier.asked if "/filter" in path]
    assert len(asked) == 1
    assert asked[0].endswith(f"/filter\\?o\\={place}&q\\=R%26B+%3D+%5C+Caf%C3%A9")


@pytest.mark.parametrize(
    ("query", "title", "first"),
    [
        ("cafe", "Café del Mar", True),  # accents and capitals do not matter
        ("q-music", "Qmusic", True),  # nor does punctuation
        ("radio 2", "NPO Radio 2", True),
        ("radio 2", "Radio 202", False),  # whole words only
        ("classic fm", "Classic Hits 106 - laut.fm", False),  # next to each other
        ("!!", "Radio 2", False),
    ],
)
async def test_what_counts_as_a_match(query: str, title: str, first: bool) -> None:
    own = {"title": title, "path": "airable:own", "id": "own"}
    other = {"title": "Other", "path": "airable:other", "id": "other"}
    rows = api._own_country_first([other], [own], query, "NL")
    assert [row["title"] for row in rows] == ([title, "Other"] if first else ["Other"])


def test_the_places() -> None:
    assert AIRABLE_PLACES["NL"] in [row["path"].partition("\\?o\\=")[2].partition("&")[0] for row in _filter_rows("NL")]
    assert len(set(AIRABLE_PLACES.values())) == len(AIRABLE_PLACES)
    assert all(len(code) == 2 and code.isupper() and place.isdecimal() for code, place in AIRABLE_PLACES.items())


def _filter_rows(country: str) -> list[dict[str, Any]]:
    return [row for row in RECORDED["country"][country]["Qmusic"]["rows"] if "/filter" in row["id"]]
