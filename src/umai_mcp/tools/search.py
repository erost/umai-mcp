"""The `search_restaurants` tool: restaurants at a location, by name or by codes."""

from enum import StrEnum
from typing import Annotated

import structlog
from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field, WithJsonSchema

from umai_mcp.app import AppContext
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidPathError,
    InvalidQueryError,
    NetworkError,
    NotFoundError,
    ParseError,
    TabelogError,
    UpstreamError,
)
from umai_mcp.tabelog.models import Genre, Prefecture, Sort
from umai_mcp.tabelog.search import SearchOutcome, parse_location, parse_query, run_search

DESCRIPTION = """\
Search restaurants on tabelog.com in a Japanese prefecture, optionally narrowed to a
place and a genre, and return the first page of results (up to 20) with the total.

Give the place either as `location`, a Japanese name (e.g. 恵比寿駅, 上野; translate
romaji first: "yakitori around Ebisu station" is location 恵比寿駅 and genre
yakitori), or as codes from `find_locations` (`area`, `sub_area`, `station`), not
both. When a name matches several places, the best is searched and the others are
listed in `other_matches`; use `find_locations` to pick another.

The reply always has `status` and `criteria`. `status` is `complete` when every
requested criterion was applied. When it is `partial`, `criteria.applied` shows what
the results reflect (e.g. no genre, standard order): tell the user which of
`criteria.requested` could not be applied, and that the restaurants are those of
the place in general.

Errors start with a code: `location_not_found`, `invalid_query`,
`tabelog_unreachable`, `tabelog_unavailable` or `tabelog_blocked`.

A search takes about 3 s, longer when tabelog.com challenges the request, plus a
few seconds the first time a place name is looked up.\
"""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


def one_of(values: type[StrEnum], *, optional: bool = False) -> WithJsonSchema:
    """Publish `values` as the argument's enum, while the tool validates it itself.

    The SDK would answer an argument outside the schema with its own error text;
    validating in the tool gives it an `invalid_query` code instead (D5).
    """
    schema: dict[str, object] = {"type": "string", "enum": [value.value for value in values]}
    return WithJsonSchema({"anyOf": [schema, {"type": "null"}]} if optional else schema)


def failure(error: TabelogError) -> CallToolResult:
    """Return the error result for `error`, and log its technical detail.

    Returned rather than raised: the SDK prefixes a raised `ToolError` with
    `Error executing tool …`, and the text must start with its code (D5).
    """
    text = error_text(error)
    code = text.partition(":")[0]
    log.warning("search.failed", code=code, error=type(error).__name__, detail=str(error))
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


type ErrorTypes = tuple[type[TabelogError], ...]

ERROR_CODES: tuple[tuple[ErrorTypes, str, str | None], ...] = (
    ((NetworkError,), "tabelog_unreachable", "Tabelog can't be reached right now"),
    (
        (UpstreamError, ParseError),
        "tabelog_unavailable",
        "Tabelog isn't answering properly right now",
    ),
    (
        (ChallengeBlockedError,),
        "tabelog_blocked",
        "Tabelog isn't letting searches through right now",
    ),
    ((NotFoundError,), "location_not_found", None),
    ((InvalidQueryError, InvalidPathError), "invalid_query", None),
)
"""Each error's code and fixed message; `None` keeps the error's own message, which
describes the user's input and never the path or a status code (D5)."""


def error_text(error: TabelogError) -> str:
    """Return the tool's error text: a code, then a message with no internal detail (D5)."""
    for types, code, message in ERROR_CODES:
        if isinstance(error, types):
            return f"{code}: {message or error.message}."
    return "tabelog_unavailable: Tabelog isn't answering properly right now."


def register(server: MCPServer[AppContext]) -> None:
    """Add `search_restaurants` to `server`."""

    @server.tool(name="search_restaurants", description=DESCRIPTION)
    async def search_restaurants(  # noqa: PLR0913 - flat, documented tool arguments (D10)
        ctx: Context[AppContext],
        *,
        prefecture: Annotated[
            str, one_of(Prefecture), Field(description="Prefecture slug, e.g. tokyo")
        ],
        location: Annotated[
            str | None, Field(description="Japanese place name, e.g. 恵比寿駅")
        ] = None,
        area: Annotated[str | None, Field(description="Area code, e.g. A1303")] = None,
        sub_area: Annotated[str | None, Field(description="Sub-area code, e.g. A130302")] = None,
        station: Annotated[str | None, Field(description="Station code, e.g. R1157")] = None,
        genre: Annotated[
            str | None,
            one_of(Genre, optional=True),
            Field(description="Cuisine or kind of place"),
        ] = None,
        sort: Annotated[str, one_of(Sort), Field(description="Result order")] = Sort.STANDARD.value,
    ) -> Annotated[CallToolResult, SearchOutcome]:
        app = ctx.request_context.lifespan_context
        try:
            criteria = parse_query({"prefecture": prefecture, "genre": genre, "sort": sort})
            where = parse_location(
                {
                    "prefecture": criteria.prefecture,
                    "name": location,
                    "area": area,
                    "sub_area": sub_area,
                    "station": station,
                }
            )
            outcome = await run_search(
                app.client, app.catalogue, where, criteria.genre, criteria.sort
            )
        except TabelogError as error:
            return failure(error)
        return CallToolResult(
            content=[TextContent(type="text", text=outcome.model_dump_json(indent=2))],
            structured_content=outcome.model_dump(mode="json"),
        )
