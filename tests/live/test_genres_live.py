"""Opt-in live checks of the genre lists (`mise run test -m live`).

Reads one list at each level (3 requests, no solver) and checks what the map search does with
a genre's codes. The names and codes are discovered, never written here: they are tabelog.com's
data. Never part of CI.
"""

import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.genres import BROAD, LIST_PATHS
from umai_mcp.tabelog.models import PointCategory, PointSort
from umai_mcp.tabelog.parsers.genre_list import ListedGenre, parse_genre_list
from umai_mcp.tabelog.parsers.point_map import parse_point_map
from umai_mcp.tabelog.point import map_path, snapped_box

pytestmark = [pytest.mark.live, pytest.mark.anyio]

TOKYO_TOWER = (35.6586, 139.7454)


async def read(client: TabelogClient, key: str, depth: int) -> tuple[ListedGenre, ...]:
    page = await client.fetch_map(LIST_PATHS[depth].format(key=key))
    return parse_genre_list(page)


async def total_of(client: TabelogClient, codes: tuple[str, ...]) -> int:
    path = map_path(
        snapped_box(*TOKYO_TOWER, 500),
        sort=PointSort.STANDARD,
        page=1,
        category=None,
        budget_min=None,
        budget_max=None,
        genre_codes=codes,
    )
    return parse_point_map(await client.fetch_map(path)).total


async def test_a_list_at_each_level_is_read_without_a_solver() -> None:
    restaurant = PointCategory.RESTAURANT.code
    async with TabelogClient(Settings()) as client:
        first = await read(client, restaurant, 0)
        second = await read(client, first[0].code, 1)
        third = await read(client, second[0].code, 2)

    assert restaurant in BROAD
    assert len(first) > 3
    assert second
    assert all(item.name and item.code for item in (*first, *second, *third))


async def test_a_genre_narrows_a_real_box_and_an_unknown_code_does_not() -> None:
    restaurant = PointCategory.RESTAURANT.code
    async with TabelogClient(Settings()) as client:
        first = await read(client, restaurant, 0)
        broad = await total_of(client, (restaurant,))
        narrowed = await total_of(client, (restaurant, first[0].code))
        unfiltered = await total_of(client, ())
        ignored = await total_of(client, (restaurant, first[0].code, "ZZ0000XX"))

    assert 0 < narrowed < broad
    assert narrowed < unfiltered
    # The site ignores a code it does not know: that is why only stored codes are sent.
    assert ignored in {unfiltered, broad, narrowed}
