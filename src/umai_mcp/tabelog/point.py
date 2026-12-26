"""Restaurant search around a point: coordinates -> the site's map answer -> results.

No network I/O here: the map's answer is fetched through `TabelogClient.fetch_map`
(`search-around-point` design D1, D6). The point is private (D3): tabelog.com is sent
only the box around it, snapped outward to a coarse grid, and the exact coordinates are
used here to measure distances and are never logged, cached, stored or put in an error.
"""

import math
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError
from umai_mcp.tabelog.genres import GenreCatalogue
from umai_mcp.tabelog.models import (
    BudgetBand,
    MapAnswer,
    NearbyRestaurant,
    PointCategory,
    PointSearchOutcome,
    PointSort,
)
from umai_mcp.tabelog.parsers.point_map import parse_point_map
from umai_mcp.tabelog.parsers.restaurant_list import PAGE_SIZE
from umai_mcp.tabelog.restaurants import RestaurantMemory
from umai_mcp.tabelog.search import check_budget_range

MAP_PATH = "/xml/rstmap"
GRID = 0.0025
"""The grid, in degrees, the box sent to the site is snapped to: about 275 m by 225 m in Tokyo."""
LATITUDE_UNITS = round(90 / GRID)
LONGITUDE_UNITS = round(180 / GRID)
"""The valid range in grid units: a box beyond it makes the site list every restaurant."""
METRES_PER_DEGREE = 111_320
MIN_DISTANCE = 100
MAX_DISTANCE = 5000
DEFAULT_DISTANCE = 500
SORT_PARAMS = {PointSort.STANDARD: "trend", PointSort.RANKING: "rt"}
"""The `SrtT` of each sort: the map form's own values (checked 2026-12-25)."""
WHAT = "point search"
"""What an error says it is about: never the values, which are coordinates."""
REFRESH_NOTE = (
    "The genre list is older than its maximum age and is refreshed in the background: "
    "if this genre was retired, the results may not be filtered by it."
)
"""What the answer says when the genre came from a stale list (`genre-filters` design D4)."""


class Box(BaseModel):
    """A box in grid units, each minimum below its maximum, inside the valid range."""

    model_config = ConfigDict(frozen=True)

    min_lat: int
    max_lat: int
    min_lon: int
    max_lon: int

    @model_validator(mode="after")
    def _can_be_sent(self) -> Self:
        # The site answers an inverted or out-of-range box with every restaurant it has.
        inside = (
            -LATITUDE_UNITS <= self.min_lat < self.max_lat <= LATITUDE_UNITS
            and -LONGITUDE_UNITS <= self.min_lon < self.max_lon <= LONGITUDE_UNITS
        )
        if not inside:
            msg = "the box is inverted or outside the coordinate range"
            raise ValueError(msg)
        return self

    def query(self) -> str:
        """Return the box as the map's query string: only multiples of the grid."""
        return (
            f"maxLat={_degrees(self.max_lat)}&minLat={_degrees(self.min_lat)}"
            f"&maxLon={_degrees(self.max_lon)}&minLon={_degrees(self.min_lon)}"
        )


def _degrees(units: int) -> str:
    return f"{units * GRID:.4f}"


def snapped_box(latitude: float, longitude: float, distance: int) -> Box:
    """Return the circle's bounding box, widened outward to the grid and clamped (D3).

    The longitude half-width is the distance over the cosine of the latitude; where it
    reaches 180 degrees, near a pole, the circle spans every longitude.
    """
    half_lat = distance / METRES_PER_DEGREE
    cosine = math.cos(math.radians(latitude))
    half_lon = distance / (METRES_PER_DEGREE * cosine) if cosine > 0 else math.inf
    if half_lon >= LONGITUDE_UNITS * GRID:
        min_lon, max_lon = -LONGITUDE_UNITS, LONGITUDE_UNITS
    else:
        min_lon = max(-LONGITUDE_UNITS, math.floor((longitude - half_lon) / GRID))
        max_lon = min(LONGITUDE_UNITS, math.ceil((longitude + half_lon) / GRID))
    return Box(
        min_lat=max(-LATITUDE_UNITS, math.floor((latitude - half_lat) / GRID)),
        max_lat=min(LATITUDE_UNITS, math.ceil((latitude + half_lat) / GRID)),
        min_lon=min_lon,
        max_lon=max_lon,
    )


def metres_between(latitude: float, longitude: float, other_lat: float, other_lon: float) -> int:
    """Return the metres between two points, equirectangular: exact enough under 10 km (D4)."""
    north = (other_lat - latitude) * METRES_PER_DEGREE
    east = (other_lon - longitude) * METRES_PER_DEGREE * math.cos(math.radians(latitude))
    return round(math.hypot(north, east))


def parse_coordinate(value: object, field: str, limit: int) -> float:
    """Return a finite number within ±`limit`, or raise `InvalidQueryError` naming `field`.

    The error holds the field and never the value: it would be a coordinate.
    """
    if isinstance(value, int | float) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:  # an integer too large for a float is not a coordinate
            number = math.nan
        if math.isfinite(number) and -limit <= number <= limit:
            return number
    msg = f"{field} must be a number from -{limit} to {limit}"
    raise InvalidQueryError(WHAT, msg, fields=(field,))


def parse_distance(value: object) -> int:
    """Return a distance in metres, a whole number from 100 to 5000, or raise `InvalidQueryError`.

    The error names `distance`, not its value.
    """
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and MIN_DISTANCE <= value <= MAX_DISTANCE
    ):
        return value
    msg = f"distance must be a whole number of metres from {MIN_DISTANCE} to {MAX_DISTANCE}"
    raise InvalidQueryError(WHAT, msg, fields=("distance",))


def parse_point_sort(value: object) -> PointSort:
    """Return the sort, `standard` or `ranking`, or raise `InvalidQueryError` naming `sort`."""
    if isinstance(value, str) and value in set(PointSort):
        return PointSort(value)
    msg = "sort must be standard or ranking"
    raise InvalidQueryError(WHAT, msg, fields=("sort",))


def parse_category(value: object) -> PointCategory | None:
    """Return the category (`None` for none), or raise `InvalidQueryError` naming `category`."""
    if value is None:
        return None
    if isinstance(value, str) and value in set(PointCategory):
        return PointCategory(value)
    msg = "category must be one of " + ", ".join(PointCategory)
    raise InvalidQueryError(WHAT, msg, fields=("category",))


def map_path(  # noqa: PLR0913 - the box and every criterion the map applies
    box: Box,
    *,
    sort: PointSort,
    page: int,
    category: PointCategory | None,
    budget_min: BudgetBand | None,
    budget_max: BudgetBand | None,
    genre_codes: tuple[str, ...] = (),
) -> str:
    """Return the map path for a box and its criteria: the snapped area, never the point.

    A genre is its own level's parameter and those of the levels above it (`cat0` to
    `cat3`); it sets the category, so `category` is not sent beside it.
    """
    parts = [box.query(), f"lst={PAGE_SIZE}", f"pg={page}", f"SrtT={SORT_PARAMS[sort]}"]
    if genre_codes:
        parts.extend(f"cat{level}={code}" for level, code in enumerate(genre_codes))
    elif category is not None:
        parts.append(f"cat0={category.code}")
    if budget_min is not None or budget_max is not None:
        lower = budget_min.number if budget_min is not None else 0
        upper = budget_max.number if budget_max is not None else 0
        parts.append(f"LstCos={lower}&LstCosT={upper}&RdoCosTp=2")
    return f"{MAP_PATH}?{'&'.join(parts)}"


async def run_point_search(  # noqa: PLR0913 - the search's collaborators, then its criteria
    client: TabelogClient,
    *,
    latitude: object,
    longitude: object,
    distance: object = DEFAULT_DISTANCE,
    sort: object = PointSort.STANDARD,
    page: int = 1,
    category: object = None,
    genre: object = None,
    budget_min: BudgetBand | None = None,
    budget_max: BudgetBand | None = None,
    max_page: int,
    memory: RestaurantMemory | None = None,
    genres: GenreCatalogue | None = None,
) -> PointSearchOutcome:
    """Search the restaurants around a point: one map request, or two to check an empty page.

    Raw `latitude`, `longitude`, `distance`, `sort`, `category` and `genre` are validated
    here (`InvalidQueryError` names the field, never its value). A `genre` is resolved in
    `genres` before any request, and sets the category: a `category` that differs from it is
    an invalid query naming `genre`. The restaurants of a successful search are kept in
    `memory`, as plain summaries without their distance, for `get_restaurant_details`.
    """
    lat = parse_coordinate(latitude, "latitude", 90)
    lon = parse_coordinate(longitude, "longitude", 180)
    metres = parse_distance(distance)
    order = parse_point_sort(sort)
    chosen = parse_category(category)
    check_budget_range(budget_min, budget_max)
    box = snapped_box(lat, lon, metres)
    codes: tuple[str, ...] = ()
    note: str | None = None
    if genre is not None:
        if genres is None:  # a caller that offers `genre` must hold the tree
            msg = "a genre search needs the genre catalogue"
            raise TypeError(msg)
        found = genres.resolve(genre)
        if chosen is not None and chosen != found.category:
            msg = f"genre {found.name} is not in category {chosen}"
            raise InvalidQueryError(WHAT, msg, fields=("genre",))
        codes = found.codes
        note = REFRESH_NOTE if found.stale else None

    def path_of(number: int) -> str:
        return map_path(
            box,
            sort=order,
            page=number,
            category=chosen,
            budget_min=budget_min,
            budget_max=budget_max,
            genre_codes=codes,
        )

    answer = await _read(client, path_of(page))
    if page > 1 and not answer.markers:
        # A page past the end answers like an empty area: page 1 of the same search tells which.
        if (await _read(client, path_of(1))).total > 0:
            msg = f"page {page} is past the last page"
            raise InvalidQueryError(WHAT, msg, fields=("page",))
        answer = answer.model_copy(update={"total": 0})
    summaries = tuple(marker.summary for marker in answer.markers)
    if memory is not None:
        memory.remember(summaries)
    restaurants = tuple(
        NearbyRestaurant(
            **marker.summary.model_dump(),
            distance_m=metres_between(lat, lon, marker.latitude, marker.longitude),
        )
        for marker in answer.markers
    )
    return PointSearchOutcome(
        total=answer.total,
        restaurants=restaurants,
        page=page,
        last_page=max(1, min(math.ceil(answer.total / PAGE_SIZE), max_page)),
        note=note,
    )


async def _read(client: TabelogClient, path: str) -> MapAnswer:
    return parse_point_map(await client.fetch_map(path))
