"""Opt-in live searches against tabelog.com (`mise run test -m live`).

Checks that the search paths and the list-page parser still match the site.
Searches by place alone, and the fallback of the others to the place's own page,
need no solver. The list-page tests are challenged, so they run only with
`UMAI_MCP_SOLVER_MODE=solve` and `UMAI_MCP_SOLVER_URL`. Never part of CI.
"""

import os
from typing import cast
from urllib.parse import urlencode

import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError
from umai_mcp.tabelog.models import Genre, LocationKind, Prefecture, SearchResults, SearchStatus
from umai_mcp.tabelog.parsers.restaurant_list import PAGE_SIZE
from umai_mcp.tabelog.resolver import (
    REDIRECT_PATH,
    SUGGEST_PATH,
    Ambiguous,
    LocationResolver,
    Resolved,
)
from umai_mcp.tabelog.search import parse_location, parse_query, run_search, search_restaurants

pytestmark = [pytest.mark.live, pytest.mark.anyio]

# Read at import time: the autouse fixture in conftest.py clears UMAI_MCP_* for tests.
ENV = {
    name.removeprefix("UMAI_MCP_").lower(): value
    for name, value in os.environ.items()
    if name.startswith("UMAI_MCP_SOLVER_")
}
SOLVER = ENV.get("solver_mode", "off") != "off"
UDON_IN_NIHONBASHI = {"prefecture": "tokyo", "area": "A1302", "genre": "udon"}
EBISU_STATION = {"prefecture": "tokyo", "area": "A1303", "sub_area": "A130302", "station": "R1528"}
EBISU_TOP_PAGE = "/tokyo/A1303/A130302/R1528/"


class Recording(httpx2.AsyncBaseTransport):
    """The real network, remembering the path of every request but robots.txt."""

    def __init__(self) -> None:
        self.inner = httpx2.AsyncHTTPTransport()
        self.paths: list[str] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path != "/robots.txt":
            self.paths.append(request.url.raw_path.decode())
        return await self.inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self.inner.aclose()


def assert_listed(results: SearchResults) -> None:
    assert results.total > 0
    assert results.restaurants
    for restaurant in results.restaurants:
        assert restaurant.id
        assert restaurant.name
        assert restaurant.url.startswith("https://tabelog.com/")


@pytest.mark.parametrize(
    ("genre", "status"), [(None, SearchStatus.COMPLETE), (Genre.YAKITORI, SearchStatus.PARTIAL)]
)
@pytest.mark.skipif(SOLVER, reason="checks the searches without a solver")
async def test_ebisu_station_without_a_solver(genre: Genre | None, status: SearchStatus) -> None:
    transport = Recording()
    store = CatalogueStore.open(None)
    async with TabelogClient(Settings(), transport=transport) as client:
        catalogue = LocationCatalogue(client, store, max_age=1)
        resolver = LocationResolver(client, store, max_age=1)
        outcome = await run_search(
            client, catalogue, resolver, parse_location(EBISU_STATION), genre=genre
        )
    store.close()

    assert transport.paths == [EBISU_TOP_PAGE]  # one request, never a challenged list
    assert outcome.status is status
    assert outcome.criteria.applied.genre is None
    assert outcome.path == EBISU_TOP_PAGE
    assert outcome.location.code == "R1528"
    assert outcome.total > 0
    assert len(outcome.restaurants) == 20
    assert all(restaurant.id and restaurant.name for restaurant in outcome.restaurants)


@pytest.mark.skipif(SOLVER, reason="checks the searches without a solver")
async def test_suggestions_and_redirect_of_a_station() -> None:
    transport = Recording()
    async with TabelogClient(Settings(), transport=transport) as client:
        data = await client.fetch_json(f"{SUGGEST_PATH}?{urlencode({'area': '神谷町駅'})}")
        path = await client.read_redirect(
            f"{REDIRECT_PATH}?"
            + urlencode({"sa": "神谷町駅", "area_id": "2744", "area_datatype": "RailroadStation"})
        )

    first = cast("dict[str, list[dict[str, object]]]", data)["suggestResult"][0]
    assert {
        "name": "神谷町駅",
        "type": "RailroadStation",
        "typeId": "2744",
    }.items() <= first.items()
    assert path == "/tokyo/A1307/A130704/R2744/"
    assert len(transport.paths) == 2  # the redirect's target was not requested


@pytest.mark.skipif(SOLVER, reason="checks the searches without a solver")
async def test_ward_by_name_without_a_solver() -> None:
    transport = Recording()
    store = CatalogueStore.open(None)
    async with TabelogClient(Settings(), transport=transport) as client:
        catalogue = LocationCatalogue(client, store, max_age=1)
        resolver = LocationResolver(client, store, max_age=86_400)
        outcome = await run_search(
            client, catalogue, resolver, parse_location({"prefecture": "tokyo", "name": "中野区"})
        )
        again = await resolver.resolve(Prefecture.TOKYO, "中野区")
    store.close()

    assert transport.paths[-1] == "/tokyo/C13114/"
    assert len(transport.paths) == 3  # suggestions, redirect, top page; then cached
    assert outcome.status is SearchStatus.COMPLETE
    assert (outcome.location.kind, outcome.location.code, outcome.location.name) == (
        LocationKind.CITY,
        "C13114",
        "中野区",
    )
    assert outcome.total > 0
    assert isinstance(again, Resolved)


@pytest.mark.skipif(SOLVER, reason="checks the searches without a solver")
async def test_qualified_town_and_ambiguous_names() -> None:
    store = CatalogueStore.open(None)
    async with TabelogClient(Settings()) as client:
        resolver = LocationResolver(client, store, max_age=86_400)
        ambiguous = await resolver.resolve(Prefecture.TOKYO, "本町")
        town = await resolver.resolve(Prefecture.TOKYO, "本町（東京都 中野区）")
    store.close()

    assert isinstance(ambiguous, Ambiguous)
    assert "本町(東京都 中野区)" in [a.name for a in ambiguous.alternatives]
    assert isinstance(town, Resolved)
    assert town.path == "/tokyo/C13114/C36655/"


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_issue_example_ranking_search() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        query = parse_query({**UDON_IN_NIHONBASHI, "sort": "ranking"})
        results = (await search_restaurants(client, query)).results

    assert results.path == "/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1"
    assert_listed(results)
    assert results.restaurants[0].rank == 1


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_standard_order_search() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        results = (await search_restaurants(client, parse_query(UDON_IN_NIHONBASHI))).results

    assert results.path == "/tokyo/A1302/rstLst/udon/"
    assert_listed(results)


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_page_2_differs_from_page_1_and_the_last_page_has_a_limit() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        first = (await search_restaurants(client, parse_query(EBISU_STATION))).results
        second_query = parse_query({**EBISU_STATION, "page": 2})
        second = (await search_restaurants(client, second_query)).results
        last = (
            await search_restaurants(client, parse_query({"prefecture": "tokyo", "page": 60}))
        ).results

    assert second.path == f"{EBISU_TOP_PAGE}rstLst/2/"
    assert second.total == first.total
    assert {r.id for r in first.restaurants}.isdisjoint(r.id for r in second.restaurants)
    assert last.restaurants  # page 60 is the last tabelog.com serves


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_a_page_past_the_end_is_an_invalid_page() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        query = parse_query({**EBISU_STATION, "genre": "ramen", "page": 40})
        with pytest.raises(InvalidQueryError) as caught:
            await search_restaurants(client, query)

    assert caught.value.fields == ("page",)


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_a_radius_changes_the_total() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        usual = await search_restaurants(client, parse_query({**EBISU_STATION, "genre": "ramen"}))
        near = await search_restaurants(
            client, parse_query({**EBISU_STATION, "genre": "ramen", "radius": 300})
        )

    assert near.results.path.endswith("rstLst/ramen/?LstRange=SF")
    assert near.applied.radius is not None
    assert 0 < near.results.total < usual.results.total


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_lunch_and_a_budget_change_the_total() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        plain = await search_restaurants(client, parse_query(UDON_IN_NIHONBASHI | {"genre": None}))
        lunch = await search_restaurants(
            client, parse_query(UDON_IN_NIHONBASHI | {"genre": None, "meal": "lunch"})
        )
        cheap = await search_restaurants(
            client,
            parse_query(UDON_IN_NIHONBASHI | {"genre": None, "meal": "lunch", "budget_max": 1000}),
        )

    assert lunch.results.path.endswith("rstLst/lunch/?LstCos=0&LstCosT=0&RdoCosTp=1")
    assert lunch.applied.meal is not None
    assert lunch.results.total != plain.results.total
    # The site's own lunch page is limited to 2,000 yen; a search at lunch is not.
    assert 0 < cheap.results.total < lunch.results.total


@pytest.mark.skipif(not SOLVER, reason="list pages need a solver")
async def test_a_list_with_few_matches_returns_no_more_restaurants_than_its_total() -> None:
    # A page with few matches can list other restaurants after them (`list-page-beyond-range`).
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        query = parse_query({**EBISU_STATION, "genre": "tonkatsu"})
        results = (await search_restaurants(client, query)).results

    assert 0 < results.total < PAGE_SIZE
    assert len(results.restaurants) == results.total
