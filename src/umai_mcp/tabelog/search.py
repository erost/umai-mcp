"""Restaurant search: query -> tabelog.com page -> results.

No network I/O here: pages are fetched through `TabelogClient.fetch_page`
(see the `add-restaurant-search` design, D1, D2 and D6). A search fetches the
location's top page, or its list page when a genre or sort needs one and a
solver can get past the challenge (`search-without-solver` design D1, D2).
`run_search` adds the location catalogue: names, local pair checks and
confirmations (`add-location-catalogue` design D9).
"""

import math
from collections.abc import Mapping
from typing import Self
from urllib.parse import urlencode

import structlog
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from umai_mcp.config import SEARCH_MAX_PAGE
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    ChallengeCause,
    InvalidQueryError,
    NotFoundError,
)
from umai_mcp.tabelog.models import (
    BudgetBand,
    CriteriaComparison,
    FieldsError,
    Genre,
    Location,
    LocationInput,
    LocationKind,
    Meal,
    Radius,
    RestaurantSummary,
    SearchCriteria,
    SearchQuery,
    SearchResults,
    SearchStatus,
    Sort,
)
from umai_mcp.tabelog.parsers.restaurant_list import PAGE_SIZE, parse_restaurant_list
from umai_mcp.tabelog.resolver import LocationResolver
from umai_mcp.tabelog.restaurants import RestaurantMemory

SORT_PARAMS: Mapping[Sort, tuple[tuple[str, str], ...]] = {
    Sort.STANDARD: (),
    Sort.RANKING: (("Srt", "D"), ("SrtT", "rt"), ("sort_mode", "1")),
    Sort.REVIEW_COUNT: (("Srt", "D"), ("SrtT", "rvcn")),
    Sort.NEW_OPEN: (("Srt", "D"), ("SrtT", "nod")),
}
"""Query parameters of each sort order, exactly as tabelog.com's own sort links send them."""

LUNCH_RANKING = (("Srt", "D"), ("SrtT", "rtl"), ("sort_mode", "1"))
"""The `ranking` sort at lunch: the lunch ranking, as the site's lunch links send it."""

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
    """The location name as requested; `None` for codes."""
    total: int
    """How many restaurants match in all, across every page."""
    restaurants: tuple[RestaurantSummary, ...]
    """The restaurants on the requested page, in page order."""
    page: int
    """The page these restaurants are on."""
    last_page: int
    """The highest page a search with these criteria can ask for."""
    status: SearchStatus
    """`complete` when the results reflect every requested criterion, `partial` otherwise."""
    criteria: CriteriaComparison
    """The genre, sort, radius, meal and budget asked for, and those the results reflect."""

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
        message = f"invalid {what} ({_reason(error)})"
        raise InvalidQueryError(description, message, _faulty(error, fields)) from error


NOT_LOCATION = frozenset(
    {"prefecture", "genre", "sort", "page", "radius", "meal", "budget_min", "budget_max"}
)
"""Fields no rule between location fields blames."""


def _faulty(error: ValidationError, fields: Mapping[str, object]) -> tuple[str, ...]:
    """Name the fields at fault.

    Those an error points at or, for a rule between location fields, every
    location field given below the prefecture.
    """
    faulty: dict[str, None] = {}
    for detail in error.errors():
        cause = detail.get("ctx", {}).get("error")
        if isinstance(cause, FieldsError):
            faulty.update(dict.fromkeys(cause.fields))
        elif detail["loc"]:
            faulty[str(detail["loc"][0])] = None
        else:
            given = (name for name, value in fields.items() if value is not None)
            faulty.update(dict.fromkeys(name for name in given if name not in NOT_LOCATION))
    return tuple(faulty)


def _reason(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"])
    if first["type"] == "enum":
        reason = "not a supported value"
    else:
        reason = first["msg"].removeprefix("Value error, ")
    return f"{where}: {reason}" if where else reason


def parse_page(value: object, max_page: int) -> int:
    """Return a page number from 1 up to `max_page`, or raise `InvalidQueryError` naming `page`."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= max_page:
        return value
    msg = f"page must be a whole number from 1 to {max_page}"
    raise InvalidQueryError(repr(value), msg, fields=("page",))


def parse_radius(value: object) -> Radius | None:
    """Return the radius for metres (`None` for none), or raise `InvalidQueryError`.

    800 is a valid distance: it is the site's default, so a query holds no radius for it.
    """
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value in set(Radius):
        return Radius(value)
    allowed = ", ".join(str(m) for m in sorted(Radius))
    msg = f"radius must be one of {allowed} metres"
    raise InvalidQueryError(repr(value), msg, fields=("radius",))


def parse_budget(value: object, field: str) -> BudgetBand | None:
    """Return the band for an amount in yen (`None` for none), or raise `InvalidQueryError`.

    Only the site's own bands are accepted, and never rounded to (`search-meal-budget` D4).
    """
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value in set(BudgetBand):
        return BudgetBand(value)
    allowed = ", ".join(str(int(band)) for band in BudgetBand)
    msg = f"{field} must be one of {allowed} yen"
    raise InvalidQueryError(repr(value), msg, fields=(field,))


def check_budget_range(low: BudgetBand | None, high: BudgetBand | None) -> None:
    """Raise `InvalidQueryError` naming both budgets when the lower is above the upper.

    `run_search` calls it before it resolves a name, so a bad range costs no request.
    """
    if low is not None and high is not None and low > high:
        msg = "budget_min is above budget_max"
        given = f"{low.value}..{high.value}"
        raise InvalidQueryError(given, msg, fields=("budget_min", "budget_max"))


def check_radius_kind(radius: Radius | None, kind: LocationKind | None) -> None:
    """Raise `InvalidQueryError` naming `radius` when a name's `kind` says it is no station.

    A radius is around a station. 800 m is the default and means no radius, so it fits any
    place. With no `kind`, whether a name is a station is known only once it is resolved
    (`SearchQuery` checks it then, before any restaurant page); `kind` settles it earlier.
    """
    if radius is None or radius is Radius.M800 or kind is None or kind is LocationKind.STATION:
        return
    given = f"radius={radius.value}, kind={kind.value}"
    msg = "a radius is around a station"
    raise InvalidQueryError(given, msg, fields=("radius",))


def top_page_path(query: SearchQuery) -> str:
    """Return the location's top page, e.g. `/tokyo/A1303/`: never a query string."""
    return "/" + "/".join((query.prefecture.value, *query.path_codes())) + "/"


def list_page_path(query: SearchQuery) -> str:
    """Return the list path the site itself links to.

    E.g. `/tokyo/A1302/rstLst/udon/`, or `/tokyo/A1302/rstLst/lunch/udon/2/?Srt=D…` at lunch
    with a page and a sort: the `lunch/` segment comes first, then the genre and the page, then
    the query string: the sort parameters, the budget, then the radius.
    """
    lunch = query.meal is Meal.LUNCH
    path = top_page_path(query) + "rstLst/"
    if lunch:
        path += "lunch/"
    if query.genre is not None:
        path += f"{query.genre.value}/"
    if query.page > 1:
        path += f"{query.page}/"
    params = LUNCH_RANKING if lunch and query.sort is Sort.RANKING else SORT_PARAMS[query.sort]
    if lunch or query.budget_min is not None or query.budget_max is not None:
        params = (*params, *_budget_params(query, lunch=lunch))
    if query.radius is not None and query.radius.code is not None:
        params = (*params, ("LstRange", query.radius.code))
    return f"{path}?{urlencode(params)}" if params else path


def _budget_params(query: SearchQuery, *, lunch: bool) -> tuple[tuple[str, str], ...]:
    """Return the budget parameters: `0` is no limit, which a lunch search without a budget sends.

    The site's `lunch/` page for a place with no genre is itself limited to ¥2,000 (design D2).
    """
    lower = query.budget_min.number if query.budget_min is not None else 0
    upper = query.budget_max.number if query.budget_max is not None else 0
    return (("LstCos", str(lower)), ("LstCosT", str(upper)), ("RdoCosTp", "1" if lunch else "2"))


def needs_list_page(query: SearchQuery) -> bool:
    """Whether the query has something the top page can't apply: genre, sort, meal..."""
    return (
        query.genre is not None
        or query.sort is not Sort.STANDARD
        or query.radius is not None
        or query.meal is not None
        or query.budget_min is not None
        or query.budget_max is not None
        or query.page > 1
    )


def requested_criteria(query: SearchQuery) -> SearchCriteria:
    """Return the genre, sort, radius, meal and budget the query asks for."""
    return SearchCriteria(
        genre=query.genre,
        sort=query.sort,
        radius=query.radius,
        meal=query.meal,
        budget_min=query.budget_min,
        budget_max=query.budget_max,
    )


def last_page(total: int, max_page: int) -> int:
    """Return the highest page that holds restaurants, at least 1 and at most `max_page`."""
    return max(1, min(math.ceil(total / PAGE_SIZE), max_page))


async def search_restaurants(client: TabelogClient, query: SearchQuery) -> SearchPage:
    """Fetch one page of a search and read its restaurants (design D1, D2).

    Page 1 with no genre, radius and the standard sort: the top page. Otherwise
    the list page when a solver is configured, falling back to the top page only
    when the list page stays challenged; with no solver, the top page directly.
    Page 2 and later have no fallback (`search-pagination-radius` D4): a challenged
    list page fails, and a page that is missing or lists nothing is an invalid
    `page`. At most two requests. Other access errors pass through unchanged; the
    parser adds `NotFoundError` and `ParseError`.
    """
    if query.page > 1:
        return await _next_page(client, query)
    if not needs_list_page(query):
        return await _top_page(client, query)
    if not client.can_solve:
        return await _degraded(client, query, "solver_off")
    try:
        page = await client.fetch_page(list_page_path(query))
    except ChallengeBlockedError as error:
        return await _degraded(client, query, error.cause)
    return SearchPage(results=parse_restaurant_list(page), applied=requested_criteria(query))


async def _next_page(client: TabelogClient, query: SearchQuery) -> SearchPage:
    """Fetch page 2 or later of the list; with no solver the challenge fails it as blocked."""
    missing = InvalidQueryError(list_page_path(query), "no such page of results", fields=("page",))
    try:
        results = parse_restaurant_list(await client.fetch_page(list_page_path(query)))
    except NotFoundError as error:
        raise missing from error
    if results.total == 0:
        raise missing
    return SearchPage(results=results, applied=requested_criteria(query))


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
        radius=query.radius.value if query.radius is not None else None,
        meal=query.meal.value if query.meal is not None else None,
        budget_min=query.budget_min.value if query.budget_min is not None else None,
        budget_max=query.budget_max.value if query.budget_max is not None else None,
    )
    return await _top_page(client, query)


async def run_search(  # noqa: PLR0913 - the search's collaborators, then its criteria
    client: TabelogClient,
    catalogue: LocationCatalogue,
    resolver: LocationResolver,
    where: LocationInput,
    *,
    genre: Genre | None = None,
    sort: Sort = Sort.STANDARD,
    page: int = 1,
    radius: Radius | None = None,
    meal: Meal | None = None,
    budget_min: BudgetBand | None = None,
    budget_max: BudgetBand | None = None,
    max_page: int = SEARCH_MAX_PAGE,
    memory: RestaurantMemory | None = None,
) -> SearchOutcome:
    """Search restaurants at a location given by codes or by name.

    A name is resolved exactly with the resolver (`exact-location-names` D2): an
    ambiguous or unknown name fails with its alternatives before any restaurant
    page is fetched. A pair the catalogue knows to be wrong fails without a
    request. Otherwise the search page is fetched (`search_restaurants`): success
    confirms the location in the catalogue, whichever page it came from, and a
    "not found" answer removes it. The restaurants of a successful search are kept in
    `memory`, when given, for `get_restaurant_details`.
    """
    check_budget_range(budget_min, budget_max)
    check_radius_kind(radius, where.kind)
    if where.name is not None:
        where = await _resolve(resolver, where)
    codes = where.model_dump(include={"area", "sub_area", "station", "city", "town"})
    query = parse_query(
        {
            "prefecture": where.prefecture,
            **codes,
            "genre": genre,
            "sort": sort,
            "page": page,
            "radius": radius,
            "meal": meal,
            "budget_min": budget_min,
            "budget_max": budget_max,
        }
    )
    catalogue.check(query, top_page_path(query))
    try:
        searched = await search_restaurants(client, query)
    except NotFoundError:
        catalogue.evict(query)
        raise
    results = searched.results
    catalogue.confirm(query, results)
    if memory is not None:
        memory.remember(results.restaurants)
    criteria = CriteriaComparison(requested=requested_criteria(query), applied=searched.applied)
    return SearchOutcome(
        path=results.path,
        location=_searched_location(catalogue, query, results),
        location_name=where.name,
        total=results.total,
        restaurants=results.restaurants,
        page=query.page,
        last_page=last_page(results.total, max_page),
        status=criteria.status,
        criteria=criteria,
    )


async def _resolve(resolver: LocationResolver, where: LocationInput) -> LocationInput:
    """Return the codes of the one place `where.name` means, or raise with alternatives."""
    name = where.name or ""
    codes, _ = await resolver.place(where.prefecture, name, where.kind)
    return codes.model_copy(update={"name": name, "kind": where.kind})


def _searched_location(
    catalogue: LocationCatalogue, query: SearchQuery, results: SearchResults
) -> Location:
    """Name the searched location from the catalogue, else from the page's breadcrumb."""
    area_tree = query.location_codes()
    if area_tree:
        known = catalogue.locate(query.prefecture, area_tree[-1][1])
        if known is not None:
            return known
    if results.location is not None and results.location.code == (
        query.path_codes()[-1] if query.path_codes() else query.prefecture.value
    ):
        return results.location
    return Location(prefecture=query.prefecture)
