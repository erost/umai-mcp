"""The `search_restaurants` tool: restaurants at a location, by name or by codes."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from umai_mcp.app import AppContext
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.models import Genre, LocationKind, Prefecture, Sort
from umai_mcp.tabelog.search import SearchOutcome, parse_location, parse_query, run_search
from umai_mcp.tools.errors import failure, one_of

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
                memory=app.restaurants,
            )
        except TabelogError as error:
            return failure(error, "search.failed", ARGUMENTS)
        return CallToolResult(
            content=[TextContent(type="text", text=outcome.model_dump_json(indent=2))],
            structured_content=outcome.model_dump(mode="json"),
        )
