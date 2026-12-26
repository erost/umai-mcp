import math
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from structlog.testing import capture_logs

from umai_mcp.config import Settings
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    GenresLoadingError,
    InvalidQueryError,
    ParseError,
)
from umai_mcp.tabelog.genre_store import GenreStore
from umai_mcp.tabelog.genres import BROAD, GenreCatalogue
from umai_mcp.tabelog.models import BudgetBand, PointCategory, PointSearchOutcome, PointSort
from umai_mcp.tabelog.parsers.genre_list import ListedGenre
from umai_mcp.tabelog.point import (
    GRID,
    LATITUDE_UNITS,
    LONGITUDE_UNITS,
    Box,
    map_path,
    metres_between,
    parse_category,
    parse_coordinate,
    parse_distance,
    parse_point_sort,
    run_point_search,
    snapped_box,
)
from umai_mcp.tabelog.restaurants import RestaurantMemory

FIXTURES = Path(__file__).parents[1] / "fixtures" / "xml"
FIXTURE = (FIXTURES / "point_map_standard.xml").read_text()
LATITUDE, LONGITUDE = 35.0, 139.0
"""A point the fixture's restaurants are generated around (not a real place)."""
MAX_PAGE = 60


def marker(number: int, **values: str) -> str:
    attributes = {
        "id": str(13_000_000 + number),
        "rsturl": f"/tokyo/A1314/A131401/{13_000_000 + number}/",
        "rstname": f"Restaurant {number}",
        "rstcat": "ラーメン",
        "rvwcnt": "10",
        "score": "3.5",
        "price_range1": "－",
        "price_range2": "￥1,000～￥1,999",
        "station_name": "テスト1駅",
        "lat": "35.0",
        "lng": "139.0",
    } | values
    return "<marker " + " ".join(f'{name}="{value}"' for name, value in attributes.items()) + " />"


def answer(count: int, *markers: str) -> httpx2.Response:
    body = (
        '<?xml version="1.0" encoding="utf-8" ?>\n<markers>\n'
        f'<srchinfo cnt="{count}" nextpg="" prevpg="" />\n' + "\n".join(markers) + "\n</markers>\n"
    )
    return httpx2.Response(200, text=body, headers={"content-type": "application/xml"})


async def no_sleep(_seconds: float) -> None:
    return None


class Map:
    """A MockTransport handler that serves map answers and records the paths requested."""

    def __init__(self, serve: Callable[[httpx2.Request], httpx2.Response]) -> None:
        self.paths: list[str] = []
        self._serve = serve

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.paths.append(request.url.raw_path.decode())
        return self._serve(request)

    def client(self) -> TabelogClient:
        return TabelogClient(Settings(), transport=httpx2.MockTransport(self), sleep=no_sleep)


def serving(response: httpx2.Response) -> Map:
    return Map(lambda _request: response)


def query_of(path: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(path).query)


async def search(  # noqa: PLR0913 - every argument a caller can give
    handler: Map,
    *,
    latitude: object = LATITUDE,
    longitude: object = LONGITUDE,
    distance: object = 500,
    sort: object = "standard",
    page: int = 1,
    category: object = None,
    budget_min: BudgetBand | None = None,
    budget_max: BudgetBand | None = None,
    memory: RestaurantMemory | None = None,
) -> PointSearchOutcome:
    async with handler.client() as client:
        return await run_point_search(
            client,
            latitude=latitude,
            longitude=longitude,
            distance=distance,
            sort=sort,
            page=page,
            category=category,
            budget_min=budget_min,
            budget_max=budget_max,
            max_page=MAX_PAGE,
            memory=memory,
        )


# --- the box ---------------------------------------------------------------------


def multiple_of_grid(value: str) -> bool:
    units = float(value) / GRID
    return abs(units - round(units)) < 1e-6


@pytest.mark.parametrize(
    ("latitude", "longitude", "distance"),
    [
        (35.6586, 139.7454, 500),
        (35.6586, 139.7454, 100),
        (35.0, 139.0, 5000),
        (-33.87, 151.21, 800),
    ],
)
def test_the_box_is_on_the_grid_and_holds_the_circle(
    latitude: float, longitude: float, distance: int
) -> None:
    box = snapped_box(latitude, longitude, distance)
    query = {name: value[0] for name, value in query_of(f"/?{box.query()}").items()}

    assert all(multiple_of_grid(value) for value in query.values())
    half_lat = distance / 111_320
    half_lon = half_lat / math.cos(math.radians(latitude))
    assert float(query["minLat"]) <= latitude - half_lat
    assert float(query["maxLat"]) >= latitude + half_lat
    assert float(query["minLon"]) <= longitude - half_lon
    assert float(query["maxLon"]) >= longitude + half_lon
    # Widened outward by less than a grid cell on each side.
    assert float(query["minLat"]) > latitude - half_lat - GRID
    assert float(query["maxLon"]) < longitude + half_lon + GRID


def test_the_given_coordinates_do_not_appear_in_the_box() -> None:
    path = map_path(
        snapped_box(35.6586, 139.7454, 500),
        sort=PointSort.STANDARD,
        page=1,
        category=None,
        budget_min=None,
        budget_max=None,
    )

    assert "35.6586" not in path
    assert "139.7454" not in path
    assert path.startswith(
        "/xml/rstmap?maxLat=35.6650&minLat=35.6525&maxLon=139.7525&minLon=139.7375"
    )


@pytest.mark.parametrize(
    ("latitude", "longitude", "distance"),
    [
        (90.0, 0.0, 100),
        (-90.0, 0.0, 5000),
        (0.0, 180.0, 100),
        (0.0, -180.0, 5000),
        (1.0, 179.99, 5000),
        (89.999, 10.0, 5000),
        (90.0, 180.0, 5000),
    ],
)
def test_the_box_is_clamped_to_the_coordinate_range(
    latitude: float, longitude: float, distance: int
) -> None:
    box = snapped_box(latitude, longitude, distance)

    assert -LATITUDE_UNITS <= box.min_lat < box.max_lat <= LATITUDE_UNITS
    assert -LONGITUDE_UNITS <= box.min_lon < box.max_lon <= LONGITUDE_UNITS


def test_the_clamped_edge_is_the_edge_itself() -> None:
    box = snapped_box(90.0, 179.99, 5000)

    assert (box.max_lat, box.max_lon) == (LATITUDE_UNITS, LONGITUDE_UNITS)
    assert "maxLat=90.0000" in box.query()
    assert "maxLon=180.0000" in box.query()


def test_near_a_pole_the_box_spans_every_longitude() -> None:
    box = snapped_box(89.9999, 10.0, 5000)

    assert (box.min_lon, box.max_lon) == (-LONGITUDE_UNITS, LONGITUDE_UNITS)


@pytest.mark.parametrize(
    "units",
    [
        (5, 5, 0, 1),
        (6, 5, 0, 1),
        (0, 1, 3, 2),
        (-LATITUDE_UNITS - 1, 0, 0, 1),
        (0, LATITUDE_UNITS + 1, 0, 1),
        (0, 1, -LONGITUDE_UNITS - 1, 0),
        (0, 1, 0, LONGITUDE_UNITS + 1),
    ],
)
def test_a_box_that_the_site_would_misread_cannot_be_built(
    units: tuple[int, int, int, int],
) -> None:
    # An inverted or out-of-range box makes the site list every restaurant.
    with pytest.raises(ValueError, match="inverted or outside"):
        Box(min_lat=units[0], max_lat=units[1], min_lon=units[2], max_lon=units[3])


# --- distances -------------------------------------------------------------------


def test_metres_between_two_points() -> None:
    assert metres_between(35.0, 139.0, 35.0, 139.0) == 0
    assert metres_between(35.0, 139.0, 35.0045, 139.0) == 501  # 0.0045 degrees north
    east = metres_between(35.0, 139.0, 35.0, 139.0055)
    assert 495 <= east <= 505


# --- validation ------------------------------------------------------------------


@pytest.mark.parametrize(
    "value", [200, -90.5, math.nan, math.inf, "35.6", None, True, [35.0], 10**400, -(10**400)]
)
def test_a_latitude_that_is_not_one_is_rejected_without_its_value(value: object) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_coordinate(value, "latitude", 90)

    assert caught.value.fields == ("latitude",)
    assert str(value) not in str(caught.value) or str(value) in {"None", "True"}


@pytest.mark.parametrize("value", [-90, 0, 35.6586, 90, 12])
def test_coordinates_within_range_are_numbers(value: float) -> None:
    assert parse_coordinate(value, "latitude", 90) == float(value)


@pytest.mark.parametrize("value", [50, 99, 5001, 500.5, "500", None, True, math.nan])
def test_a_distance_outside_100_to_5000_is_rejected(value: object) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_distance(value)

    assert caught.value.fields == ("distance",)


@pytest.mark.parametrize(("value", "expected"), [(100, 100), (500.0, 500), (5000, 5000)])
def test_a_whole_distance_is_accepted(value: float, expected: int) -> None:
    assert parse_distance(value) == expected


def test_sort_and_category_names() -> None:
    assert parse_point_sort("ranking") is PointSort.RANKING
    assert parse_category(None) is None
    assert parse_category("ramen") is PointCategory.RAMEN
    for bad in ("review_count", "new_open", "", None, 1):
        with pytest.raises(InvalidQueryError) as caught:
            parse_point_sort(bad)
        assert caught.value.fields == ("sort",)
    for bad_category in ("udon", "", 1):
        with pytest.raises(InvalidQueryError) as caught:
            parse_category(bad_category)
        assert caught.value.fields == ("category",)


@pytest.mark.anyio
async def test_invalid_arguments_send_no_request() -> None:
    cases: list[tuple[Callable[[Map], Awaitable[PointSearchOutcome]], tuple[str, ...]]] = [
        (lambda h: search(h, latitude=200), ("latitude",)),
        (lambda h: search(h, longitude=-181), ("longitude",)),
        (lambda h: search(h, distance=50), ("distance",)),
        (lambda h: search(h, sort="new_open"), ("sort",)),
        (lambda h: search(h, category="udon"), ("category",)),
        (
            lambda h: search(h, budget_min=BudgetBand.Y5000, budget_max=BudgetBand.Y3000),
            ("budget_min", "budget_max"),
        ),
    ]
    for run, fields in cases:
        handler = serving(answer(0))
        with pytest.raises(InvalidQueryError) as caught:
            await run(handler)
        assert caught.value.fields == fields
        assert handler.paths == []


# --- the request -----------------------------------------------------------------


@pytest.mark.anyio
async def test_a_search_sends_one_request_for_the_snapped_area() -> None:
    handler = serving(answer(265, marker(1)))

    await search(handler)

    [path] = handler.paths
    query = query_of(path)
    assert path.startswith("/xml/rstmap?")
    assert query["lst"] == ["20"]
    assert query["pg"] == ["1"]
    assert query["SrtT"] == ["trend"]
    assert {"cat0", "LstCos", "LstCosT", "RdoCosTp"}.isdisjoint(query)
    assert all(
        multiple_of_grid(query[name][0]) for name in ("minLat", "maxLat", "minLon", "maxLon")
    )
    assert "35.0&" not in path.replace("35.0000", "")  # the grid value itself, not the point


@pytest.mark.anyio
async def test_ranking_page_category_and_budget_are_sent() -> None:
    handler = serving(answer(60, marker(1)))

    await search(
        handler,
        sort="ranking",
        page=2,
        category="ramen",
        budget_min=BudgetBand.Y3000,
        budget_max=BudgetBand.Y4000,
    )

    query = query_of(handler.paths[0])
    assert query["SrtT"] == ["rt"]
    assert query["pg"] == ["2"]
    assert query["cat0"] == ["MC"]
    assert (query["LstCos"], query["LstCosT"], query["RdoCosTp"]) == (["3"], ["4"], ["2"])


@pytest.mark.anyio
async def test_only_one_budget_sends_no_limit_for_the_other() -> None:
    handler = serving(answer(1, marker(1)))

    await search(handler, budget_max=BudgetBand.Y5000)

    assert query_of(handler.paths[0])["LstCos"] == ["0"]
    assert query_of(handler.paths[0])["LstCosT"] == ["5"]


@pytest.mark.parametrize(
    ("category", "code"),
    [
        ("restaurant", "RC"),
        ("ramen", "MC"),
        ("cafe_sweets", "SC"),
        ("bar", "BC"),
        ("ryokan", "YC"),
        ("other", "ZZ"),
    ],
)
@pytest.mark.anyio
async def test_every_category_has_its_code(category: str, code: str) -> None:
    handler = serving(answer(1, marker(1)))

    await search(handler, category=category)

    assert query_of(handler.paths[0])["cat0"] == [code]


# --- the results -----------------------------------------------------------------


@pytest.mark.anyio
async def test_restaurants_have_their_distance_from_the_point() -> None:
    handler = serving(
        answer(
            265,
            marker(1, lat="35.0", lng="139.0"),
            marker(2, lat="35.0045", lng="139.0"),
            marker(3, lat="35.0", lng="139.0055"),
        )
    )

    outcome = await search(handler)

    assert outcome.total == 265
    distances = [restaurant.distance_m for restaurant in outcome.restaurants]
    assert distances[0] == 0
    assert distances[1] == 501
    assert 495 <= distances[2] <= 505
    assert (outcome.page, outcome.last_page) == (1, 14)


@pytest.mark.anyio
async def test_a_restaurant_beyond_the_distance_is_listed_with_how_far() -> None:
    handler = serving(answer(1, marker(1, lat="35.0058", lng="139.0")))  # about 645 m north

    outcome = await search(handler, distance=500)

    [restaurant] = outcome.restaurants
    assert 640 <= restaurant.distance_m <= 650


@pytest.mark.anyio
async def test_the_fixture_is_searched() -> None:
    handler = serving(httpx2.Response(200, text=FIXTURE))

    outcome = await search(handler)

    assert outcome.total == 265
    assert len(outcome.restaurants) == 6
    assert all(0 <= r.distance_m <= 700 for r in outcome.restaurants)


@pytest.mark.anyio
async def test_an_empty_area_is_an_empty_result() -> None:
    handler = serving(answer(0))

    outcome = await search(handler, latitude=48.8566, longitude=2.3522)  # outside Japan

    assert (outcome.total, outcome.restaurants) == (0, ())
    assert outcome.last_page == 1
    assert len(handler.paths) == 1


@pytest.mark.anyio
async def test_last_page_is_capped() -> None:
    handler = serving(answer(100_000, marker(1)))

    outcome = await search(handler)

    assert outcome.last_page == MAX_PAGE


# --- empty pages -----------------------------------------------------------------


def page_one_has_restaurants(request: httpx2.Request) -> httpx2.Response:
    return answer(265, marker(1)) if query_of(str(request.url))["pg"] == ["1"] else answer(0)


@pytest.mark.anyio
async def test_a_page_past_the_end_is_checked_against_page_1_of_the_same_search() -> None:
    handler = Map(page_one_has_restaurants)

    with pytest.raises(InvalidQueryError) as caught:
        await search(handler, page=30, category="ramen", sort="ranking")

    assert caught.value.fields == ("page",)
    assert [query_of(path)["pg"] for path in handler.paths] == [["30"], ["1"]]
    first, second = (query_of(path) for path in handler.paths)
    assert {k: v for k, v in first.items() if k != "pg"} == {
        k: v for k, v in second.items() if k != "pg"
    }  # the same box, sort and category


@pytest.mark.anyio
async def test_page_2_of_a_search_with_no_matches_is_an_empty_result() -> None:
    handler = serving(answer(0))

    outcome = await search(handler, page=2, category="ramen")

    assert (outcome.total, outcome.restaurants, outcome.page) == (0, (), 2)
    assert len(handler.paths) == 2
    assert query_of(handler.paths[1])["cat0"] == ["MC"]


# --- memory, errors, logs --------------------------------------------------------


@pytest.mark.anyio
async def test_listed_restaurants_are_remembered_without_their_distance() -> None:
    handler = serving(answer(2, marker(1), marker(2, lat="35.002")))
    memory = RestaurantMemory(60.0)

    await search(handler, memory=memory)

    summary = memory.summary("13000002")
    assert summary is not None
    assert summary.name == "Restaurant 2"
    assert "distance_m" not in summary.model_dump()


@pytest.mark.anyio
async def test_a_failed_search_remembers_nothing() -> None:
    handler = serving(httpx2.Response(200, text="<html>メンテナンス中</html>"))
    memory = RestaurantMemory(60.0)

    with pytest.raises(ParseError):
        await search(handler, memory=memory)

    assert memory.summary("13000001") is None


@pytest.mark.anyio
async def test_a_challenge_is_blocked() -> None:
    handler = serving(
        httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment...")
    )

    with pytest.raises(ChallengeBlockedError):
        await search(handler)


@pytest.mark.anyio
async def test_nothing_logged_or_raised_holds_the_point() -> None:
    latitude, longitude = 35.65862, 139.74543
    handler = serving(answer(1, marker(1)))

    with capture_logs() as logs:
        await search(handler, latitude=latitude, longitude=longitude)
        with pytest.raises(InvalidQueryError) as caught:
            await search(handler, latitude=latitude, longitude=longitude, distance=50)

    everything = repr(logs) + str(caught.value) + repr(handler.paths)
    for given in ("35.65862", "139.74543", "35.6586", "139.7454"):
        assert given not in everything


@pytest.mark.anyio
async def test_the_cache_is_keyed_by_the_snapped_area() -> None:
    # Two points in the same cell share one request: the cache holds the area, not the point.
    handler = serving(answer(1, marker(1)))
    async with handler.client() as client:
        for latitude in (35.00101, 35.00102):
            await run_point_search(
                client, latitude=latitude, longitude=LONGITUDE, max_page=MAX_PAGE
            )

    assert len(handler.paths) == 1


# --- genres ---------------------------------------------------------------------------

GENRE_ITEMS = {
    "RC": [("ジャンル甲", "RC01")],
    "ZZ": [("ジャンル戊", "ZZ01")],
    "RC01": [("ジャンル乙", "RC0101")],
    "RC0101": [("ジャンル丙", "RC010101")],
}


def genre_store(*, age: float = 0.0) -> GenreStore:
    """A store holding invented lists fetched `age` seconds ago."""
    store = GenreStore.open(None)
    for key, items in GENRE_ITEMS.items():
        depth = 0 if key in BROAD else (1 if len(key) == 4 else 2)
        listed = [ListedGenre(name=name, code=code) for name, code in items]
        store.replace_list(key, depth, listed, 1_000_000.0 - age)
    return store


async def genre_search(
    handler: Map, genre: object, *, page: int = 1, category: object = None, age: float = 0.0
) -> PointSearchOutcome:
    store = genre_store(age=age)
    try:
        async with handler.client() as client:
            genres = GenreCatalogue(
                client, store, max_age=1000.0, retry_interval=1800.0, clock=lambda: 1_000_000.0
            )
            return await run_point_search(
                client,
                latitude=LATITUDE,
                longitude=LONGITUDE,
                page=page,
                category=category,
                genre=genre,
                max_page=MAX_PAGE,
                genres=genres,
            )
    finally:
        store.close()


def test_a_genre_is_sent_as_its_levels_codes_from_the_broad_category() -> None:
    box = snapped_box(LATITUDE, LONGITUDE, 500)

    path = map_path(
        box,
        sort=PointSort.STANDARD,
        page=1,
        category=None,
        budget_min=None,
        budget_max=None,
        genre_codes=("RC", "RC01", "RC0101"),
    )

    query = query_of(path)
    assert (query["cat0"], query["cat1"], query["cat2"]) == (["RC"], ["RC01"], ["RC0101"])
    assert "cat3" not in query


def test_a_genre_replaces_the_category_parameter_it_implies() -> None:
    box = snapped_box(LATITUDE, LONGITUDE, 500)

    path = map_path(
        box,
        sort=PointSort.STANDARD,
        page=1,
        category=PointCategory.RESTAURANT,
        budget_min=None,
        budget_max=None,
        genre_codes=("RC", "RC01"),
    )

    assert path.count("cat0=") == 1


@pytest.mark.anyio
async def test_a_genre_search_sends_the_genres_codes_from_the_broad_category_down() -> None:
    handler = serving(answer(3, marker(1)))

    outcome = await genre_search(handler, "ジャンル丙")

    [path] = handler.paths
    query = query_of(path)
    assert query["cat0"] == ["RC"]
    assert query["cat1"] == ["RC01"]
    assert query["cat2"] == ["RC0101"]
    assert query["cat3"] == ["RC010101"]
    assert outcome.total == 3
    assert outcome.note is None


@pytest.mark.anyio
async def test_a_genre_sets_the_category_and_one_that_agrees_is_accepted() -> None:
    handler = serving(answer(1, marker(1)))

    await genre_search(handler, "ジャンル戊", category="other")

    assert query_of(handler.paths[0])["cat0"] == ["ZZ"]
    assert query_of(handler.paths[0])["cat1"] == ["ZZ01"]


@pytest.mark.anyio
async def test_a_category_that_differs_from_the_genres_is_an_invalid_genre() -> None:
    handler = serving(answer(1, marker(1)))

    with pytest.raises(InvalidQueryError) as error:
        await genre_search(handler, "ジャンル丙", category="bar")

    assert error.value.fields == ("genre",)
    assert handler.paths == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("genre", "error"),
    [
        ("存在しない", GenresLoadingError),  # the invented tree is not complete: lists are missing
        (7, InvalidQueryError),
        ("", InvalidQueryError),
    ],
)
async def test_a_genre_that_does_not_resolve_sends_no_request(
    genre: object, error: type[Exception]
) -> None:
    handler = serving(answer(1, marker(1)))

    with pytest.raises(error):
        await genre_search(handler, genre)

    assert handler.paths == []


@pytest.mark.anyio
async def test_a_genre_from_a_stale_list_carries_the_refresh_note() -> None:
    handler = serving(answer(1, marker(1)))

    outcome = await genre_search(handler, "ジャンル乙", age=5000.0)

    assert outcome.note is not None
    assert "refreshed" in outcome.note


@pytest.mark.anyio
async def test_page_2_of_a_genre_search_with_no_matches_is_checked_with_the_genre() -> None:
    def serve(_request: httpx2.Request) -> httpx2.Response:
        return answer(0)  # no sushi: page 2 is empty, and so is page 1 of the same search

    handler = Map(serve)

    outcome = await genre_search(handler, "ジャンル乙", page=2)

    assert outcome.total == 0
    assert outcome.restaurants == ()
    assert len(handler.paths) == 2
    assert all(query_of(path)["cat1"] == ["RC01"] for path in handler.paths)
    assert query_of(handler.paths[1])["pg"] == ["1"]


@pytest.mark.anyio
async def test_a_page_past_the_end_of_a_genre_search_is_an_invalid_page() -> None:
    def serve(request: httpx2.Request) -> httpx2.Response:
        paged = query_of(request.url.raw_path.decode())["pg"] == ["1"]
        return answer(30, marker(1)) if paged else answer(30)

    handler = Map(serve)

    with pytest.raises(InvalidQueryError) as error:
        await genre_search(handler, "ジャンル乙", page=9)

    assert error.value.fields == ("page",)


@pytest.mark.anyio
async def test_a_genre_needs_the_catalogue() -> None:
    async with serving(answer(1, marker(1))).client() as client:
        with pytest.raises(TypeError):
            await run_point_search(
                client,
                latitude=LATITUDE,
                longitude=LONGITUDE,
                genre="ジャンル乙",
                max_page=MAX_PAGE,
            )
