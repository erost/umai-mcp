"""The `search_around_point` tool: restaurants around coordinates."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field, WithJsonSchema

from umai_mcp.app import AppContext
from umai_mcp.metrics import counted
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.models import PointCategory, PointSearchOutcome, PointSort
from umai_mcp.tabelog.point import (
    DEFAULT_DISTANCE,
    MAX_DISTANCE,
    MIN_DISTANCE,
    run_point_search,
)
from umai_mcp.tabelog.search import parse_budget, parse_page
from umai_mcp.tools.errors import failure, one_of
from umai_mcp.tools.search import BUDGET, PAGE

DESCRIPTION = """\
Search restaurants on tabelog.com around any coordinates in Japan: the user's own
position, a landmark, an address or a shop. It returns the total of the area, one page of
restaurants (up to 20) and `last_page`; each restaurant has `distance_m`, the metres from
the point.

Get the coordinates first; never guess a position. For "near me" or "around here", use
your host's location tool if it has one; otherwise ask the user where they are. For
"near" a place the user names (a tower, a temple, an address, a shop), use the
coordinates you know for it, or look them up if you can, or ask the user. When the
coordinates are only approximate, widen `distance` to cover the error.

A name on tabelog.com's place tree (a station, an area, a city or a town) is better
searched with `search_restaurants`, which also has lunch (`meal`), a station `radius` and
the `review_count` and `new_open` sorts: this tool has none of them, and its `distance`
runs from 100 to 5000 metres. When the user gives
such a name only as "near" them and both searches fit, ask whether to search the place
tree or the coordinates; a landmark, an address or a shop needs no question. A search
moved here from `search_restaurants` is a box around the point: tell the user it is not a
circle, may include restaurants beyond `distance` and is not nearest first.

This tool takes `category` (a broad kind of place), `genre` and the dinner budget.
`genre` is a Japanese genre name exactly as `list_genres` gives it, not one of the genre
slugs of `search_restaurants`, and a value is never converted between the two: call
`list_genres` first when you do not know the name, once per conversation is enough. A
genre sets its category, so a different `category` is an error. `sort` is `standard` or
`ranking`.

A place can be in several categories and genres (a restaurant that is also a bar), so the
totals of sibling categories or genres do not add up to their parent's. Only the first
1,200 results of a query can be read, whatever the total says: to see the rest, narrow
the search (a smaller `distance`, a `genre`, a budget).

The area searched is larger than the circle, so some restaurants lie beyond `distance`:
`distance_m` says how far each is, and `total` counts the whole area. At 500 m the area is
about 1.4 by 1.1 km. The restaurants are in the site's own order (a mix of popularity and
recency, or `ranking`), not nearest first. In a dense area, such as central Tokyo or a big
station, the total runs to hundreds or thousands: start with `distance` 100, the smallest,
and if too few restaurants come back, offer the user a wider distance. A point with no
restaurants, such as one outside Japan, gives a total of 0. Results come 20 at a time,
`page` 1 first; ask for the next page, in another call, only when the user wants more.

Errors are a JSON object with an `error` code: `invalid_query` (with the `fields` at
fault, e.g. a `page` that does not exist), `genre_not_found` (use a name from
`list_genres`), `genre_ambiguous` (with the `alternatives`: the same name under more than
one parent), `genres_loading` (the genre list is still being learnt: say so and try again
in a few minutes), `tabelog_unreachable`, `tabelog_unavailable` or `tabelog_blocked`. A
`note` in an answer is for the user.

A search takes about 3 s.\
"""

LATITUDE = WithJsonSchema({"type": "number", "minimum": -90, "maximum": 90})
LONGITUDE = WithJsonSchema({"type": "number", "minimum": -180, "maximum": 180})
GENRE = WithJsonSchema({"anyOf": [{"type": "string"}, {"type": "null"}]})
"""The genre is typed `object` like the other free arguments, so a value that is not text is an
`invalid_query` naming `genre` and not the SDK's own message."""
DISTANCE = WithJsonSchema(
    {
        "type": "integer",
        "minimum": MIN_DISTANCE,
        "maximum": MAX_DISTANCE,
        "default": DEFAULT_DISTANCE,
    }
)
"""The coordinates and the distance, published with their ranges. The parameters are typed
`object` and checked by the tool, so the SDK doesn't coerce `"35.6"` to a number and a bad
value is an `invalid_query` code that names the argument and never holds the value."""


def register(server: MCPServer[AppContext]) -> None:
    """Add `search_around_point` to `server`."""

    @server.tool(name="search_around_point", description=DESCRIPTION)
    @counted
    async def search_around_point(  # noqa: PLR0913 - flat, documented tool arguments
        ctx: Context[AppContext],
        *,
        latitude: Annotated[object, LATITUDE, Field(description="Degrees north, e.g. 35.6586")],
        longitude: Annotated[object, LONGITUDE, Field(description="Degrees east, e.g. 139.7454")],
        distance: Annotated[
            object, DISTANCE, Field(description="Metres around the point (100 to 5000)")
        ] = DEFAULT_DISTANCE,
        category: Annotated[
            str | None,
            one_of(PointCategory, optional=True),
            Field(description="Only this broad kind of place"),
        ] = None,
        genre: Annotated[
            object,
            GENRE,
            Field(description="Only this genre: a Japanese name exactly as list_genres gives it"),
        ] = None,
        sort: Annotated[str, one_of(PointSort), Field(description="Result order")] = (
            PointSort.STANDARD.value
        ),
        page: Annotated[
            object, PAGE, Field(description="Page of results, 20 per page; 1 is the first")
        ] = 1,
        budget_min: Annotated[
            object, BUDGET, Field(description="Lowest dinner budget in yen: a listed amount")
        ] = None,
        budget_max: Annotated[
            object, BUDGET, Field(description="Highest dinner budget in yen: a listed amount")
        ] = None,
    ) -> Annotated[CallToolResult, PointSearchOutcome]:
        app = ctx.request_context.lifespan_context
        try:
            outcome = await run_point_search(
                app.client,
                latitude=latitude,
                longitude=longitude,
                distance=distance,
                sort=sort,
                page=parse_page(page, app.max_page),
                category=category,
                genre=genre,
                budget_min=parse_budget(budget_min, "budget_min"),
                budget_max=parse_budget(budget_max, "budget_max"),
                max_page=app.max_page,
                memory=app.restaurants,
                genres=app.genres,
            )
        except TabelogError as error:
            return failure(error, "point_search.failed")
        return CallToolResult(
            content=[TextContent(type="text", text=outcome.model_dump_json(indent=2))],
            structured_content=outcome.model_dump(mode="json"),
        )
