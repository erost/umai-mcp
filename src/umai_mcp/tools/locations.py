"""The `find_locations` tool: look up a place by name, or browse the location tree."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from umai_mcp.app import AppContext
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.models import Location, LocationKind, Prefecture

DESCRIPTION = """\
Find tabelog.com locations in a Japanese prefecture: areas, sub-areas and stations.

Give `name` to look a place up by its Japanese name, e.g. 恵比寿駅 or 上野. Translate
romaji first (Ebisu station -> 恵比寿駅); names are matched in Japanese only. Or give
`parent` (a location code) to list what is directly under it, or neither to list the
prefecture's areas. Each location has its kind, code, Japanese name and the codes of
its area and sub-area, ready for `search_restaurants`.

Looking up a name the server hasn't seen yet fetches a few tabelog.com pages
(about 3 s each); later lookups in the same area are instant.\
"""


class FoundLocations(BaseModel):
    """The locations found, best match first when looking up a name."""

    model_config = ConfigDict(frozen=True)

    locations: tuple[Location, ...]
    incomplete: bool = False
    """The name lookup stopped at its request budget before searching everywhere."""


def register(server: MCPServer[AppContext]) -> None:
    """Add `find_locations` to `server`."""

    @server.tool(name="find_locations", description=DESCRIPTION)
    async def find_locations(
        ctx: Context[AppContext],
        *,
        prefecture: Annotated[Prefecture, Field(description="Prefecture slug, e.g. tokyo")],
        name: Annotated[str | None, Field(description="Japanese place name, e.g. 恵比寿駅")] = None,
        parent: Annotated[
            str | None,
            Field(description="List what is under this code, e.g. A1303 or A130302"),
        ] = None,
        kind: Annotated[
            LocationKind | None, Field(description="Only this kind of location (with name)")
        ] = None,
    ) -> FoundLocations:
        catalogue = ctx.request_context.lifespan_context.catalogue
        try:
            if name is not None:
                if parent is not None:
                    message = "give a name or a parent, not both"
                    raise ToolError(message)
                resolution = await catalogue.resolve(prefecture, name, kind)
                return FoundLocations(
                    locations=resolution.matches, incomplete=resolution.incomplete
                )
            return FoundLocations(locations=tuple(await catalogue.children(prefecture, parent)))
        except TabelogError as error:
            raise ToolError(str(error)) from error
