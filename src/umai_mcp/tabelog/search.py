"""Restaurant search: query -> tabelog.com list path -> results.

No network I/O here: pages are fetched through `TabelogClient.fetch_page`
(see the `add-restaurant-search` design, D1, D2 and D6). `run_search` adds the
location catalogue: names, local pair checks and confirmations
(`add-location-catalogue` design D9).
"""

from collections.abc import Mapping
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, ValidationError

from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError, NotFoundError
from umai_mcp.tabelog.models import (
    Genre,
    Location,
    LocationInput,
    RestaurantSummary,
    SearchQuery,
    SearchResults,
    Sort,
)
from umai_mcp.tabelog.parsers.restaurant_list import parse_restaurant_list

SORT_PARAMS: Mapping[Sort, tuple[tuple[str, str], ...]] = {
    Sort.STANDARD: (),
    Sort.RANKING: (("Srt", "D"), ("SrtT", "rt"), ("sort_mode", "1")),
    Sort.REVIEW_COUNT: (("Srt", "D"), ("SrtT", "rvcn")),
    Sort.NEW_OPEN: (("Srt", "D"), ("SrtT", "nod")),
}
"""Query parameters of each sort order, exactly as tabelog.com's own sort links send them."""


class SearchOutcome(BaseModel):
    """A search's results and the location it searched, with codes and names."""

    model_config = ConfigDict(frozen=True)

    path: str
    """The list path that was fetched."""
    location: Location
    """The location searched, named as the catalogue or the page knows it."""
    location_name: str | None = None
    """The name the location was resolved from, NFKC-normalised; `None` for codes."""
    other_matches: tuple[Location, ...] = ()
    """Other locations the name matched, best first, for the caller to pick from."""
    total: int
    """How many restaurants match in all, across every page."""
    restaurants: tuple[RestaurantSummary, ...]
    """The restaurants on the first page, in page order."""


def parse_query(fields: Mapping[str, object]) -> SearchQuery:
    """Validate raw search fields (e.g. tool arguments) into a `SearchQuery`.

    Raises `InvalidQueryError`, naming the query and the first problem, instead
    of pydantic's `ValidationError`, so callers see one error family.
    """
    return _validate(SearchQuery, fields, "search query")


def parse_location(fields: Mapping[str, object]) -> LocationInput:
    """Validate raw location fields into a `LocationInput`, like `parse_query`."""
    return _validate(LocationInput, fields, "location")


def _validate[M: BaseModel](model: type[M], fields: Mapping[str, object], what: str) -> M:
    try:
        return model.model_validate(fields)
    except ValidationError as error:
        description = ", ".join(f"{name}={value!r}" for name, value in fields.items())
        raise InvalidQueryError(description, f"invalid {what} ({_reason(error)})") from error


def _reason(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"])
    if first["type"] == "enum":
        reason = "not a supported value"
    else:
        reason = first["msg"].removeprefix("Value error, ")
    return f"{where}: {reason}" if where else reason


def build_search_path(query: SearchQuery) -> str:
    """Return the list path the site itself links to, e.g. `/tokyo/A1302/rstLst/udon/`."""
    segments = [query.prefecture.value, query.area, query.sub_area, query.station, "rstLst"]
    if query.genre is not None:
        segments.append(query.genre.value)
    path = "/" + "/".join(segment for segment in segments if segment is not None) + "/"
    params = SORT_PARAMS[query.sort]
    return f"{path}?{urlencode(params)}" if params else path


async def search_restaurants(client: TabelogClient, query: SearchQuery) -> SearchResults:
    """Fetch the first page of a search and read its restaurants (design D6).

    One request, no pagination. Access errors from `fetch_page` pass through
    unchanged; the parser adds `NotFoundError` and `ParseError`.
    """
    page = await client.fetch_page(build_search_path(query))
    return parse_restaurant_list(page)


async def run_search(
    client: TabelogClient,
    catalogue: LocationCatalogue,
    where: LocationInput,
    genre: Genre | None = None,
    sort: Sort = Sort.STANDARD,
) -> SearchOutcome:
    """Search restaurants at a location given by codes or by name (design D9).

    A name is resolved with the catalogue first, which may fetch location pages.
    A pair the catalogue knows to be wrong fails without a request. Otherwise one
    list page is fetched: success confirms the location in the catalogue, and a
    "not found" answer removes it.
    """
    other_matches: tuple[Location, ...] = ()
    location_name: str | None = None
    codes = {"area": where.area, "sub_area": where.sub_area, "station": where.station}
    if where.name is not None:
        resolution = await catalogue.resolve(where.prefecture, where.name)
        if not resolution.matches:
            hint = (
                "; the lookup stopped early, try find_locations to browse"
                if resolution.incomplete
                else ""
            )
            description = f"name={resolution.name!r}"
            raise NotFoundError(description, f"no location in {where.prefecture} matches{hint}")
        best, *others = resolution.matches
        other_matches = tuple(others)
        location_name = resolution.name
        codes = {
            "area": best.area.code if best.area else None,
            "sub_area": best.sub_area.code if best.sub_area else None,
            "station": best.station.code if best.station else None,
        }
    query = parse_query({"prefecture": where.prefecture, **codes, "genre": genre, "sort": sort})
    path = build_search_path(query)
    catalogue.check(query, path)
    try:
        results = await search_restaurants(client, query)
    except NotFoundError:
        catalogue.evict(query)
        raise
    catalogue.confirm(query, results)
    deepest = query.location_codes()[-1][1] if query.location_codes() else None
    location = (
        catalogue.locate(query.prefecture, deepest) if deepest is not None else None
    ) or Location(prefecture=query.prefecture)
    return SearchOutcome(
        path=results.path,
        location=location,
        location_name=location_name,
        other_matches=other_matches,
        total=results.total,
        restaurants=results.restaurants,
    )
