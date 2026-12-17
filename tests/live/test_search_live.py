"""Opt-in live searches against tabelog.com (`mise run test -m live`).

Checks that the search paths and the list-page parser still match the site.
Searches by place alone, and the fallback of the others to the place's own page,
need no solver. The list-page tests are challenged, so they run only with
`UMAI_MCP_SOLVER_MODE=solve` and `UMAI_MCP_SOLVER_URL`. Never part of CI.
"""

import os

import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.models import Genre, SearchResults, SearchStatus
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
        catalogue = LocationCatalogue(client, store, max_age=1, fetch_budget=0)
        outcome = await run_search(client, catalogue, parse_location(EBISU_STATION), genre)
    store.close()

    assert transport.paths == [EBISU_TOP_PAGE]  # one request, never a challenged list
    assert outcome.status is status
    assert outcome.criteria.applied.genre is None
    assert outcome.path == EBISU_TOP_PAGE
    assert outcome.location.code == "R1528"
    assert outcome.total > 0
    assert len(outcome.restaurants) == 20
    assert all(restaurant.id and restaurant.name for restaurant in outcome.restaurants)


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
