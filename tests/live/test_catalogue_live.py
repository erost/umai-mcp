"""Opt-in live browsing and search against tabelog.com (`mise run test -m live`).

The JSON location lists answer without a challenge, so the browsing tests need
no solver. The search test fetches a list page, which is challenged: it runs
only with `UMAI_MCP_SOLVER_MODE=solve` and `UMAI_MCP_SOLVER_URL` set. Never part
of CI.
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


async def test_tokyo_browsed_from_the_location_lists() -> None:
    settings = Settings.model_validate(ENV)
    store = CatalogueStore.open(None)
    started = time.monotonic()
    async with TabelogClient(settings) as client:
        catalogue = LocationCatalogue.from_settings(client, store, settings)
        areas = await catalogue.children(Prefecture.TOKYO)
        sub_areas = await catalogue.children(Prefecture.TOKYO, "A1311")
        stations = await catalogue.children(Prefecture.TOKYO, "A131101")
    log.info("live.browsed", seconds=time.monotonic() - started)
    store.close()

    assert ("A1311", "上野・浅草・日暮里") in [(a.code, a.name) for a in areas]
    assert {a.kind for a in areas} == {LocationKind.AREA}
    assert "A131101" in [s.code for s in sub_areas]
    [ueno] = [s for s in stations if s.code == "R1157"]
    assert (ueno.kind, ueno.name) == (LocationKind.STATION, "上野駅")
    assert ueno.sub_area is not None
    assert ueno.sub_area.code == "A131101"
    assert ueno.area is not None
    assert ueno.area.code == "A1311"


async def test_a_sub_area_filed_under_a_city_area() -> None:
    """Osaka's city area A2701 (大阪市) lists sub-areas whose codes start with A2702-A2704."""
    store = CatalogueStore.open(None)
    async with TabelogClient(Settings()) as client:
        catalogue = LocationCatalogue.from_settings(client, store, Settings())
        sub_areas = await catalogue.children(Prefecture.OSAKA, "A2701")
        stored = store.get("A270202")
    store.close()

    assert "A270202" in [s.code for s in sub_areas]
    assert stored is not None
    assert stored.parent == "A2701"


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
