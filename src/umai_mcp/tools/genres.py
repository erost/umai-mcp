"""The `list_genres` tool: the genre names `search_around_point` takes."""

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent

from umai_mcp.app import AppContext
from umai_mcp.metrics import counted
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.models import GenreList
from umai_mcp.tools.errors import failure

DESCRIPTION = """\
List the genres that `search_around_point` takes as its `genre`, Japanese names each with
the genre above it. Call it only to find the exact Japanese name of a genre for
`search_around_point`; once per conversation is enough, and it sends no request to the
site. It is not for `search_restaurants`, which takes its own genre slugs.

Each entry is a `name` and its `parent`: the genre it is under, or for the first level
the broad category (`restaurant`, `ramen`, `cafe_sweets`, `bar`, `ryokan`, `other`). A
name can be under more than one parent: it is listed for each, and a search with
it fails as `genre_ambiguous`. Pick the most specific name that fits what the user asked.

The genres are learnt in the background after the server starts, so the list can be
incomplete: `complete` says so, and `progress` says how far it has got. Names missing from
an incomplete list may only not be known yet. When nothing is known yet the error is
`genres_loading`: say so and try again in a few minutes. Other errors are
`tabelog_unreachable`, `tabelog_unavailable` and `tabelog_blocked`.\
"""


def register(server: MCPServer[AppContext]) -> None:
    """Add `list_genres` to `server`."""

    @server.tool(name="list_genres", description=DESCRIPTION)
    @counted
    async def list_genres(ctx: Context[AppContext]) -> CallToolResult:
        app = ctx.request_context.lifespan_context
        try:
            genres = app.genres.list_genres()
        except TabelogError as error:
            return failure(error, "list_genres.failed")
        return _result(genres)


def _result(genres: GenreList) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=genres.model_dump_json(indent=2))],
        structured_content=genres.model_dump(mode="json"),
    )
