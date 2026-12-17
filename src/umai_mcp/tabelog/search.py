"""Restaurant search: query -> tabelog.com page -> results.

No network I/O here: pages are fetched through `TabelogClient.fetch_page`
(see the `add-restaurant-search` design, D1, D2 and D6). A search fetches the
location's top page, or its list page when a genre or sort needs one and a
solver can get past the challenge (`search-without-solver` design D1, D2).
`run_search` adds the location catalogue: names, local pair checks and
confirmations (`add-location-catalogue` design D9).
"""

from collections.abc import Mapping
from typing import Self
from urllib.parse import urlencode

import structlog
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    ChallengeCause,
    InvalidQueryError,
    NotFoundError,
)
from umai_mcp.tabelog.models import (
    CriteriaComparison,
    Genre,
    Location,
    LocationInput,
    RestaurantSummary,
    SearchCriteria,
    SearchQuery,
    SearchResults,
    SearchStatus,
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

TOP_PAGE_CRITERIA = SearchCriteria()
"""What a location's top page reflects: no genre, the default order."""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


class SearchOutcome(BaseModel):
    """A search's results and the location it searched, with codes and names."""

    model_config = ConfigDict(frozen=True)

    path: str
    """The page that was fetched: the list page, or the location's top page."""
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
    status: SearchStatus
    """`complete` when the results reflect every requested criterion, `partial` otherwise."""
    criteria: CriteriaComparison
    """The genre and sort asked for, and those the results reflect."""

    @model_validator(mode="after")
    def _status_follows_the_criteria(self) -> Self:
        # A plain field, not a computed one, so the tool's output schema lists it.
        if self.status is not self.criteria.status:
            msg = f"status {self.status} contradicts the criteria ({self.criteria.status})"
            raise ValueError(msg)
        return self


class SearchPage(BaseModel):
    """The results of the page a search fetched, and the criteria that page reflects."""

    model_config = ConfigDict(frozen=True)

    results: SearchResults
    applied: SearchCriteria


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


def top_page_path(query: SearchQuery) -> str:
    """Return the location's top page, e.g. `/tokyo/A1303/`: never a query string."""
    segments = [query.prefecture.value, query.area, query.sub_area, query.station]
    return "/" + "/".join(segment for segment in segments if segment is not None) + "/"


def list_page_path(query: SearchQuery) -> str:
    """Return the list path the site itself links to, e.g. `/tokyo/A1302/rstLst/udon/`."""
    path = top_page_path(query) + "rstLst/"
    if query.genre is not None:
        path += f"{query.genre.value}/"
    params = SORT_PARAMS[query.sort]
    return f"{path}?{urlencode(params)}" if params else path


def needs_list_page(query: SearchQuery) -> bool:
    """Whether the query has a genre or a sort the top page can't apply."""
    return query.genre is not None or query.sort is not Sort.STANDARD


def requested_criteria(query: SearchQuery) -> SearchCriteria:
    """Return the genre and sort the query asks for."""
    return SearchCriteria(genre=query.genre, sort=query.sort)


async def search_restaurants(client: TabelogClient, query: SearchQuery) -> SearchPage:
    """Fetch the first page of a search and read its restaurants (design D1, D2).

    No genre and the standard sort: the top page. Otherwise the list page when a
    solver is configured, falling back to the top page only when the list page
    stays challenged; with no solver, the top page directly. At most two
    requests, no pagination. Other access errors pass through unchanged; the
    parser adds `NotFoundError` and `ParseError`.
    """
    if not needs_list_page(query):
        return await _top_page(client, query)
    if not client.can_solve:
        return await _degraded(client, query, "solver_off")
    try:
        page = await client.fetch_page(list_page_path(query))
    except ChallengeBlockedError as error:
        return await _degraded(client, query, error.cause)
    return SearchPage(results=parse_restaurant_list(page), applied=requested_criteria(query))


async def _top_page(client: TabelogClient, query: SearchQuery) -> SearchPage:
    page = await client.fetch_page(top_page_path(query))
    return SearchPage(results=parse_restaurant_list(page), applied=TOP_PAGE_CRITERIA)


async def _degraded(client: TabelogClient, query: SearchQuery, cause: ChallengeCause) -> SearchPage:
    """Serve the top page instead of the list page, and log why (design D6)."""
    log.warning(
        "search.degraded",
        path=top_page_path(query),
        cause=cause,
        genre=query.genre.value if query.genre is not None else None,
        sort=query.sort.value,
    )
    return await _top_page(client, query)


async def run_search(
    client: TabelogClient,
    catalogue: LocationCatalogue,
    where: LocationInput,
    genre: Genre | None = None,
    sort: Sort = Sort.STANDARD,
) -> SearchOutcome:
    """Search restaurants at a location given by codes or by name (design D9).

    A name is resolved with the catalogue first, which may fetch location pages.
    A pair the catalogue knows to be wrong fails without a request. Otherwise the
    search page is fetched (`search_restaurants`): success confirms the location
    in the catalogue, whichever page it came from, and a "not found" answer
    removes it.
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
            message = f"no location in {where.prefecture} matches {resolution.name}{hint}"
            raise NotFoundError(description, message)
        best, *others = resolution.matches
        other_matches = tuple(others)
        location_name = resolution.name
        codes = {
            "area": best.area.code if best.area else None,
            "sub_area": best.sub_area.code if best.sub_area else None,
            "station": best.station.code if best.station else None,
        }
    query = parse_query({"prefecture": where.prefecture, **codes, "genre": genre, "sort": sort})
    catalogue.check(query, top_page_path(query))
    try:
        searched = await search_restaurants(client, query)
    except NotFoundError:
        catalogue.evict(query)
        raise
    results = searched.results
    catalogue.confirm(query, results)
    criteria = CriteriaComparison(requested=requested_criteria(query), applied=searched.applied)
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
        status=criteria.status,
        criteria=criteria,
    )
