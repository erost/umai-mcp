"""The `search_restaurants` tool: restaurants at a location, by name or by codes."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from umai_mcp.app import AppContext
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.models import Genre, Prefecture, Sort
from umai_mcp.tabelog.search import SearchOutcome, parse_location, run_search

DESCRIPTION = """\
Search restaurants on tabelog.com in a Japanese prefecture, optionally narrowed to a
place and a genre, and return the first page of results (up to 20) with the total.

Give the place either as `location`, a Japanese name (e.g. 恵比寿駅, 上野; translate
romaji first: "yakitori around Ebisu station" is location 恵比寿駅 and genre
yakitori), or as codes from `find_locations` (`area`, `sub_area`, `station`), not
both. When a name matches several places, the best is searched and the others are
listed in `other_matches`; use `find_locations` to pick another.

A search takes about 3 s, longer when tabelog.com challenges the request, plus a
few seconds the first time a place name is looked up.\
"""


def register(server: MCPServer[AppContext]) -> None:
    """Add `search_restaurants` to `server`."""

    @server.tool(name="search_restaurants", description=DESCRIPTION)
    async def search_restaurants(  # noqa: PLR0913 - flat, documented tool arguments (D10)
        ctx: Context[AppContext],
        *,
        prefecture: Annotated[Prefecture, Field(description="Prefecture slug, e.g. tokyo")],
        location: Annotated[
            str | None, Field(description="Japanese place name, e.g. 恵比寿駅")
        ] = None,
        area: Annotated[str | None, Field(description="Area code, e.g. A1303")] = None,
        sub_area: Annotated[str | None, Field(description="Sub-area code, e.g. A130302")] = None,
        station: Annotated[str | None, Field(description="Station code, e.g. R1157")] = None,
        genre: Annotated[Genre | None, Field(description="Cuisine or kind of place")] = None,
        sort: Annotated[Sort, Field(description="Result order")] = Sort.STANDARD,
    ) -> SearchOutcome:
        app = ctx.request_context.lifespan_context
        try:
            where = parse_location(
                {
                    "prefecture": prefecture,
                    "name": location,
                    "area": area,
                    "sub_area": sub_area,
                    "station": station,
                }
            )
            return await run_search(app.client, app.catalogue, where, genre, sort)
        except TabelogError as error:
            raise ToolError(str(error)) from error
