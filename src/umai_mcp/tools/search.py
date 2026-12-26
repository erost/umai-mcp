"""The `search_restaurants` tool: restaurants at a location, by name or by codes."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field, WithJsonSchema

from umai_mcp.app import AppContext
from umai_mcp.metrics import counted
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.models import BudgetBand, Genre, LocationKind, Meal, Prefecture, Radius, Sort
from umai_mcp.tabelog.search import (
    SearchOutcome,
    parse_budget,
    parse_location,
    parse_page,
    parse_query,
    parse_radius,
    run_search,
)
from umai_mcp.tools.errors import failure, one_of

DESCRIPTION = """\
Search restaurants on tabelog.com in a Japanese prefecture, optionally narrowed to a
place and a genre, and return one page of results (up to 20) with the total.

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

Results come 20 at a time, `page` 1 first. Ask for the next `page`, in another call,
only when the user wants more restaurants; the reply's `last_page` says where to stop.
`radius` is the distance around a station in metres (300, 500, 800, 1000, 3000, 5000 or
10000; 800 is the usual one) and applies to station searches only.

`meal` limits the search to lunch. `budget_min` and `budget_max` limit the price, in yen:
the dinner budget, or the lunch budget when `meal` is lunch. They must be one of the
listed amounts, which are tabelog.com's own bands; nothing is rounded. When the user
names an amount between two bands, ask which band they want, or choose a listed one and
say which.

Errors are a JSON object with an `error` code: `location_not_found` and
`location_ambiguous` (with `alternatives`), `invalid_query` (with the `fields` at
fault, e.g. a `page` that does not exist), `tabelog_unreachable`, `tabelog_unavailable`
or `tabelog_blocked` (also when a page after the first could not be retrieved).

`search_around_point` is the other search: it takes coordinates (the user's position, a
landmark, an address, a shop) and searches a box around them, `distance` 100 to 5000 m,
with `distance_m` on each restaurant. It has no lunch, no station `radius` and only the
`standard` and `ranking` sorts, and the box is not a circle and not nearest first. When
the user gives a station, area, city or town only as "near" them and both searches fit,
ask whether to search the place or the coordinates; a landmark, an address or a shop goes
straight to `search_around_point`. Its genres are Japanese names from `list_genres`, not
this tool's `genre` slugs, and a value is never converted between the two.

When `status` is `partial` and you have coordinates, you may offer `search_around_point`
only if every criterion that was lost is a genre, the `standard` or `ranking` sort or a
dinner budget; never for `meal`, `radius`, `review_count` or `new_open`. When
`tabelog_blocked` answers page 1, tell the user the search failed and, with coordinates,
you may offer `search_around_point`. When it answers a later page, say that page could
not be retrieved and offer to try again, without offering `search_around_point`, whose
box and order differ. If you move a search to it, tell the user the results are a box,
not a circle, may include restaurants beyond `distance` and are not nearest first.

A search takes about 3 s, longer when tabelog.com challenges the request, plus a
few seconds the first time a place name is looked up.\
"""

PAGE = WithJsonSchema({"type": "integer", "minimum": 1, "default": 1})
"""Published as an integer from 1. The parameter is typed `object` and checked by the tool, so
the SDK doesn't coerce `true` or `"2"` to a page and a bad value is an `invalid_query` code."""
RADIUS = WithJsonSchema(
    {
        "anyOf": [
            {"type": "integer", "enum": sorted(Radius)},
            {"type": "null"},
        ]
    }
)
"""The radii in metres, published as an enum while the tool checks them itself (800 is the
site's default: accepted, and the same search as no radius)."""

BUDGET = WithJsonSchema(
    {
        "anyOf": [
            {"type": "integer", "enum": [int(band) for band in BudgetBand]},
            {"type": "null"},
        ]
    }
)
"""The budget bands in yen, published as an enum while the tool checks them itself."""

ARGUMENTS = {"name": "location"}
"""Query fields whose tool argument has another name."""


def register(server: MCPServer[AppContext]) -> None:
    """Add `search_restaurants` to `server`."""

    @server.tool(name="search_restaurants", description=DESCRIPTION)
    @counted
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
        page: Annotated[
            object, PAGE, Field(description="Page of results, 20 per page; 1 is the first")
        ] = 1,
        radius: Annotated[
            object, RADIUS, Field(description="Metres around a station, with station")
        ] = None,
        meal: Annotated[
            str | None,
            one_of(Meal, optional=True),
            Field(description="Only restaurants open for this meal"),
        ] = None,
        budget_min: Annotated[
            object, BUDGET, Field(description="Lowest budget in yen: a listed amount")
        ] = None,
        budget_max: Annotated[
            object, BUDGET, Field(description="Highest budget in yen: a listed amount")
        ] = None,
    ) -> Annotated[CallToolResult, SearchOutcome]:
        app = ctx.request_context.lifespan_context
        try:
            criteria = parse_query(
                {"prefecture": prefecture, "genre": genre, "sort": sort, "meal": meal}
            )
            page_number = parse_page(page, app.max_page)
            around = parse_radius(radius)
            lowest = parse_budget(budget_min, "budget_min")
            highest = parse_budget(budget_max, "budget_max")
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
                page=page_number,
                radius=around,
                meal=criteria.meal,
                budget_min=lowest,
                budget_max=highest,
                max_page=app.max_page,
                memory=app.restaurants,
            )
        except TabelogError as error:
            return failure(error, "search.failed", ARGUMENTS)
        return CallToolResult(
            content=[TextContent(type="text", text=outcome.model_dump_json(indent=2))],
            structured_content=outcome.model_dump(mode="json"),
        )
