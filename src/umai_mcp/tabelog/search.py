"""Restaurant search: query -> tabelog.com list path -> results.

No network I/O here: pages are fetched through `TabelogClient.fetch_page`
(see the `add-restaurant-search` design, D1, D2 and D6).
"""

from collections.abc import Mapping
from urllib.parse import urlencode

from pydantic import ValidationError

from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError
from umai_mcp.tabelog.models import SearchQuery, SearchResults, Sort
from umai_mcp.tabelog.parsers.restaurant_list import parse_restaurant_list

SORT_PARAMS: Mapping[Sort, tuple[tuple[str, str], ...]] = {
    Sort.STANDARD: (),
    Sort.RANKING: (("Srt", "D"), ("SrtT", "rt"), ("sort_mode", "1")),
    Sort.REVIEW_COUNT: (("Srt", "D"), ("SrtT", "rvcn")),
    Sort.NEW_OPEN: (("Srt", "D"), ("SrtT", "nod")),
}
"""Query parameters of each sort order, exactly as tabelog.com's own sort links send them."""


def parse_query(fields: Mapping[str, object]) -> SearchQuery:
    """Validate raw search fields (e.g. tool arguments) into a `SearchQuery`.

    Raises `InvalidQueryError`, naming the query and the first problem, instead
    of pydantic's `ValidationError`, so callers see one error family.
    """
    try:
        return SearchQuery.model_validate(fields)
    except ValidationError as error:
        description = ", ".join(f"{name}={value!r}" for name, value in fields.items())
        raise InvalidQueryError(description, f"invalid search query ({_reason(error)})") from error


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
