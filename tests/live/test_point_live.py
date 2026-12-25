"""Opt-in live searches around a point (`mise run test -m live`).

Checks that the map's endpoint, the box we send and the parser still match the site. None of
these needs a solver. Never part of CI.
"""

import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError
from umai_mcp.tabelog.models import BudgetBand, PointSearchOutcome
from umai_mcp.tabelog.point import run_point_search

pytestmark = [pytest.mark.live, pytest.mark.anyio]

TOKYO_TOWER = (35.6586, 139.7454)
SEA = (35.595, 139.895)  # Tokyo Bay: inside Japan, no restaurants
PARIS = (48.8566, 2.3522)  # outside Japan
MAX_PAGE = 60


async def search(  # noqa: PLR0913 - every criterion a test can give
    client: TabelogClient,
    point: tuple[float, float],
    *,
    distance: int = 500,
    sort: str = "standard",
    page: int = 1,
    category: str | None = None,
    budget_max: BudgetBand | None = None,
) -> PointSearchOutcome:
    return await run_point_search(
        client,
        latitude=point[0],
        longitude=point[1],
        distance=distance,
        sort=sort,
        page=page,
        category=category,
        budget_max=budget_max,
        max_page=MAX_PAGE,
    )


async def test_a_landmark_lists_restaurants_nearby_without_a_solver() -> None:
    async with TabelogClient(Settings()) as client:
        outcome = await search(client, TOKYO_TOWER)

    assert outcome.total > 20
    assert len(outcome.restaurants) == 20
    assert min(r.distance_m for r in outcome.restaurants) < 600
    assert all(r.url.startswith("https://tabelog.com/") for r in outcome.restaurants)
    assert all(r.id.isdigit() for r in outcome.restaurants)


async def test_ranking_budget_and_category_narrow_the_area() -> None:
    async with TabelogClient(Settings()) as client:
        plain = await search(client, TOKYO_TOWER)
        ramen = await search(client, TOKYO_TOWER, category="ramen")
        cheap = await search(client, TOKYO_TOWER, budget_max=BudgetBand.Y2000)
        ranked = await search(client, TOKYO_TOWER, sort="ranking")

    assert 0 < ramen.total < plain.total
    assert 0 < cheap.total < plain.total
    assert [r.id for r in ranked.restaurants] != [r.id for r in plain.restaurants]
    assert all(r.genres for r in ramen.restaurants)


async def test_the_second_page_differs_from_the_first() -> None:
    async with TabelogClient(Settings()) as client:
        first = await search(client, TOKYO_TOWER)
        second = await search(client, TOKYO_TOWER, page=2)

    assert {r.id for r in first.restaurants}.isdisjoint(r.id for r in second.restaurants)


@pytest.mark.parametrize("point", [SEA, PARIS])
async def test_an_empty_area_is_an_empty_result(point: tuple[float, float]) -> None:
    async with TabelogClient(Settings()) as client:
        outcome = await search(client, point)

    assert (outcome.total, outcome.restaurants) == (0, ())


async def test_a_page_past_the_end_is_an_invalid_page() -> None:
    async with TabelogClient(Settings()) as client:
        with pytest.raises(InvalidQueryError) as caught:
            await search(client, TOKYO_TOWER, page=MAX_PAGE, distance=100)

    assert caught.value.fields == ("page",)


@pytest.mark.parametrize("point", [(90.0, 180.0), (-90.0, -180.0), (0.0, 180.0), (35.0, 179.99)])
async def test_a_point_at_the_edge_of_the_range_is_not_every_restaurant(
    point: tuple[float, float],
) -> None:
    # An inverted or out-of-range box lists every restaurant; a clamped one lists none.
    async with TabelogClient(Settings()) as client:
        outcome = await search(client, point, distance=5000)

    assert outcome.total == 0
