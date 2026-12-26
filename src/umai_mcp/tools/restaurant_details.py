"""The `get_restaurant_details` tool: one restaurant's page details, by id or URL."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from umai_mcp.app import AppContext
from umai_mcp.metrics import counted
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.restaurants import RestaurantReply, get_restaurant, parse_restaurant
from umai_mcp.tools.errors import failure

DESCRIPTION = """\
Details of one restaurant, by id or URL from a search result.

`status: "complete"` includes the restaurant page's details (address, opening hours,
closing days, budget, phone, reservations, access, and more when the page shows
them). `status: "partial"` has only the search summary: the full details could not
be retrieved.

Errors are a JSON object with an `error` code: `restaurant_not_found`,
`invalid_query` (with the `fields` at fault), `tabelog_unreachable`,
`tabelog_unavailable` or `tabelog_blocked` (the restaurant was not in a recent
search, and its page could not be retrieved).

A page takes about 3 s; a restaurant read before is instant.\
"""

ARGUMENTS = {"restaurant": "restaurant"}
"""Query fields whose tool argument has another name (none differ)."""


def register(server: MCPServer[AppContext]) -> None:
    """Add `get_restaurant_details` to `server`."""

    @server.tool(name="get_restaurant_details", description=DESCRIPTION)
    @counted
    async def get_restaurant_details(
        ctx: Context[AppContext],
        *,
        restaurant: Annotated[
            str,
            Field(
                description="Restaurant id (e.g. 13000001) or its tabelog.com URL, "
                "as `search_restaurants` returns them"
            ),
        ],
    ) -> Annotated[CallToolResult, RestaurantReply]:
        app = ctx.request_context.lifespan_context
        try:
            reply = await get_restaurant(app.client, app.restaurants, parse_restaurant(restaurant))
        except TabelogError as error:
            return failure(error, "restaurant_details.failed", ARGUMENTS)
        return CallToolResult(
            content=[TextContent(type="text", text=reply.model_dump_json(indent=2))],
            structured_content=reply.model_dump(mode="json"),
        )
