"""The `search_restaurants` tool: restaurants at a location, by name or by codes."""

import json
from enum import StrEnum
from typing import Annotated, Literal

import structlog
from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, Field, WithJsonSchema

from umai_mcp.app import AppContext
from umai_mcp.tabelog.errors import (
    AmbiguousLocationError,
    ChallengeBlockedError,
    InvalidPathError,
    InvalidQueryError,
    NetworkError,
    NotFoundError,
    TabelogError,
)
from umai_mcp.tabelog.models import Alternative, Genre, LocationKind, Prefecture, Sort
from umai_mcp.tabelog.search import SearchOutcome, parse_location, parse_query, run_search

DESCRIPTION = """\
Search restaurants on tabelog.com in a Japanese prefecture, optionally narrowed to a
place and a genre, and return the first page of results (up to 20) with the total.

Give the place either as `location`, a Japanese name, or as codes from
`find_locations` (`area`, `sub_area`, `station`), not both. Translate romaji first:
"yakitori around Ebisu station" is location 恵比寿駅 and genre yakitori; a station's
name ends in 駅. The name must match exactly one place: a station, an area or
sub-area, a city or ward (中野区), or a town. `kind` (with `location`) keeps only
that kind of place.

When the error is `location_ambiguous` or `location_not_found`, don't pick a place
yourself: ask the user which place they mean, listing the `alternatives`, or for
the prefecture. Then send the chosen alternative back with both its `name` (as
given) and its `kind`.

The reply always has `status` and `criteria`. `status` is `complete` when every
requested criterion was applied. When it is `partial`, `criteria.applied` shows what
the results reflect (e.g. no genre, standard order): tell the user which of
`criteria.requested` could not be applied, and that the restaurants are those of
the place in general.

Errors are a JSON object with an `error` code: `location_not_found` and
`location_ambiguous` (with `alternatives`), `invalid_query` (with the `fields` at
fault), `tabelog_unreachable`, `tabelog_unavailable` or `tabelog_blocked`.

A search takes about 3 s, longer when tabelog.com challenges the request, plus a
few seconds the first time a place name is looked up.\
"""

ARGUMENTS = {"name": "location"}
"""Query fields whose tool argument has another name."""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


def one_of(values: type[StrEnum], *, optional: bool = False) -> WithJsonSchema:
    """Publish `values` as the argument's enum, while the tool validates it itself.

    The SDK would answer an argument outside the schema with its own error text;
    validating in the tool gives it an `invalid_query` code instead.
    """
    schema: dict[str, object] = {"type": "string", "enum": [value.value for value in values]}
    return WithJsonSchema({"anyOf": [schema, {"type": "null"}]} if optional else schema)


class AccessFailure(BaseModel):
    """tabelog.com could not be read: nothing to fix in the request."""

    error: Literal["tabelog_unreachable", "tabelog_unavailable", "tabelog_blocked"]


class LocationFailure(BaseModel):
    """The location name means no place, or several: the user has to choose."""

    error: Literal["location_not_found", "location_ambiguous"]
    alternatives: tuple[Alternative, ...]


class QueryFailure(BaseModel):
    """An argument is not valid."""

    error: Literal["invalid_query"]
    fields: tuple[str, ...]
    """The tool arguments at fault."""


type Failure = AccessFailure | LocationFailure | QueryFailure

ACCESS_CODES: tuple[
    tuple[tuple[type[TabelogError], ...], Literal["tabelog_unreachable", "tabelog_blocked"]], ...
] = (
    ((NetworkError,), "tabelog_unreachable"),
    ((ChallengeBlockedError,), "tabelog_blocked"),
)
"""Access errors with their own code; any other is `tabelog_unavailable`."""


def failure_of(error: TabelogError) -> Failure:
    """Return the typed payload for `error` (`exact-location-names` design D7)."""
    if isinstance(error, AmbiguousLocationError):
        return LocationFailure(error="location_ambiguous", alternatives=error.alternatives)
    if isinstance(error, NotFoundError):
        return LocationFailure(error="location_not_found", alternatives=error.alternatives)
    if isinstance(error, InvalidQueryError | InvalidPathError):
        fields = error.fields if isinstance(error, InvalidQueryError) else ()
        return QueryFailure(
            error="invalid_query", fields=tuple(ARGUMENTS.get(f, f) for f in fields)
        )
    for types, code in ACCESS_CODES:
        if isinstance(error, types):
            return AccessFailure(error=code)
    return AccessFailure(error="tabelog_unavailable")  # UpstreamError, ParseError, any other


def error_text(error: TabelogError) -> str:
    """Return the tool's error text: the payload as JSON, with no prose (design D7)."""
    return json.dumps(failure_of(error).model_dump(mode="json"), ensure_ascii=False)


def failure(error: TabelogError) -> CallToolResult:
    """Return the error result for `error`, and log its technical detail.

    Returned rather than raised: the SDK prefixes a raised `ToolError` with
    `Error executing tool …`, and the text must be the JSON payload alone.
    """
    payload = failure_of(error)
    log.warning("search.failed", code=payload.error, error=type(error).__name__, detail=str(error))
    text = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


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
        kind: Annotated[
            str | None,
            one_of(LocationKind, optional=True),
            Field(description="Only this kind of place, with location"),
        ] = None,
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
                    "kind": kind,
                    "area": area,
                    "sub_area": sub_area,
                    "station": station,
                }
            )
            outcome = await run_search(
                app.client,
                app.catalogue,
                app.resolver,
                where,
                genre=criteria.genre,
                sort=criteria.sort,
            )
        except TabelogError as error:
            return failure(error)
        return CallToolResult(
            content=[TextContent(type="text", text=outcome.model_dump_json(indent=2))],
            structured_content=outcome.model_dump(mode="json"),
        )
