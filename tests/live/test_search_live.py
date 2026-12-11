"""Opt-in live searches against tabelog.com (`mise run test -m live`).

Checks that the search path and the list-page parser still match the site.
List pages are challenged, so run with `TABELOG_MCP_FLARESOLVERR_MODE=solve` and
`TABELOG_MCP_FLARESOLVERR_URL`. Never part of CI.
"""

import os

import pytest

from tabelog_mcp.config import Settings
from tabelog_mcp.tabelog.client import TabelogClient
from tabelog_mcp.tabelog.models import SearchResults
from tabelog_mcp.tabelog.search import parse_query, search_restaurants

pytestmark = [pytest.mark.live, pytest.mark.anyio]

# Read at import time: the autouse fixture in conftest.py clears TABELOG_MCP_* for tests.
ENV = {
    name.removeprefix("TABELOG_MCP_").lower(): value
    for name, value in os.environ.items()
    if name.startswith("TABELOG_MCP_FLARESOLVERR_")
}
UDON_IN_NIHONBASHI = {"prefecture": "tokyo", "area": "A1302", "genre": "udon"}


def assert_listed(results: SearchResults) -> None:
    assert results.total > 0
    assert results.restaurants
    for restaurant in results.restaurants:
        assert restaurant.id
        assert restaurant.name
        assert restaurant.url.startswith("https://tabelog.com/")


async def test_issue_example_ranking_search() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        results = await search_restaurants(
            client, parse_query({**UDON_IN_NIHONBASHI, "sort": "ranking"})
        )

    assert results.path == "/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1"
    assert_listed(results)
    assert results.restaurants[0].rank == 1


async def test_standard_order_search() -> None:
    async with TabelogClient(Settings.model_validate(ENV)) as client:
        results = await search_restaurants(client, parse_query(UDON_IN_NIHONBASHI))

    assert results.path == "/tokyo/A1302/rstLst/udon/"
    assert_listed(results)
