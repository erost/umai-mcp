"""Opt-in live name resolution and search against tabelog.com (`mise run test -m live`).

Location pages load without a challenge, so the resolution test needs no solver.
The search test fetches a list page, which is challenged: it runs only with
`UMAI_MCP_SOLVER_MODE=solve` and `UMAI_MCP_SOLVER_URL` set. Never part of CI.
"""

import os
import time

import pytest
import structlog

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.models import Genre, LocationKind, Prefecture
from umai_mcp.tabelog.resolver import LocationResolver
from umai_mcp.tabelog.search import parse_location, run_search

pytestmark = [pytest.mark.live, pytest.mark.anyio]

# Read at import time: the autouse fixture in conftest.py clears UMAI_MCP_* for tests.
ENV = {
    name.removeprefix("UMAI_MCP_").lower(): value
    for name, value in os.environ.items()
    if name.startswith("UMAI_MCP_SOLVER_")
}
log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


async def test_ueno_station_resolves_from_an_empty_catalogue() -> None:
    settings = Settings.model_validate(ENV)
    store = CatalogueStore.open(None)
    started = time.monotonic()
    async with TabelogClient(settings) as client:
        catalogue = LocationCatalogue.from_settings(client, store, settings)
        resolution = await catalogue.resolve(Prefecture.TOKYO, "上野駅")
    log.info("live.resolved", fetched=resolution.fetched, seconds=time.monotonic() - started)
    store.close()

    best = resolution.matches[0]
    assert (best.kind, best.code, best.name) == (LocationKind.STATION, "R1157", "上野駅")
    assert best.sub_area is not None
    assert best.sub_area.code == "A131101"
    assert best.area is not None
    assert best.area.code == "A1311"
    assert resolution.fetched <= settings.catalogue_fetch_budget


@pytest.mark.skipif(ENV.get("solver_mode", "off") == "off", reason="list pages need a solver")
async def test_yakitori_around_ueno_station() -> None:
    settings = Settings.model_validate(ENV)
    store = CatalogueStore.open(None)
    started = time.monotonic()
    async with TabelogClient(settings) as client:
        catalogue = LocationCatalogue.from_settings(client, store, settings)
        outcome = await run_search(
            client,
            catalogue,
            LocationResolver.from_settings(client, store, settings),
            parse_location({"prefecture": "tokyo", "name": "上野駅"}),
            genre=Genre.YAKITORI,
        )
    log.info("live.searched", total=outcome.total, seconds=time.monotonic() - started)
    store.close()

    assert outcome.path == "/tokyo/A1311/A131101/R1157/rstLst/yakitori/"
    assert outcome.status == "complete"
    assert outcome.total > 0
    assert outcome.restaurants
    assert outcome.location.name == "上野駅"
