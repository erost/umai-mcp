"""The `find_locations` tool: look up one place by name, or browse the location tree."""

import re
from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field

from umai_mcp.app import AppContext
from umai_mcp.metrics import counted
from umai_mcp.tabelog.errors import InvalidQueryError, TabelogError
from umai_mcp.tabelog.models import Location, LocationKind, Prefecture
from umai_mcp.tabelog.paths import LEVELS, location_from_codes
from umai_mcp.tools.errors import failure, one_of

DESCRIPTION = """\
Find tabelog.com locations in a Japanese prefecture: browse its areas, sub-areas and
stations, or look one place up by name (a station, sub-area, city, ward or town).

Give `name` to look a place up by its exact Japanese name, e.g. 恵比寿駅 or 中野区.
Translate romaji first (Ebisu station -> 恵比寿駅); a station's name ends in 駅. The
name must match exactly one place; `kind` (with `name`) keeps only that kind of
place. Or give `parent` (an area or sub-area code) to list what is directly under
it, or neither to list the prefecture's areas. Each location has its kind, code,
Japanese name and the codes of the levels above it, ready for `search_restaurants`.

When the error is `location_ambiguous` or `location_not_found`, don't pick a place
yourself: ask the user which place they mean, listing the `alternatives`. Then send
the chosen alternative back with both its `name` (as given) and its `kind`.

Errors are a JSON object with an `error` code: `location_not_found` and
`location_ambiguous` (with `alternatives`), `invalid_query` (with the `fields` at
fault), `tabelog_unreachable`, `tabelog_unavailable` or `tabelog_blocked`.

A list or a name the server hasn't seen yet takes a few seconds; later ones are
instant.\
"""

PARENT = re.compile(r"A\d{4}|A\d{6}|R\d{1,6}")
"""A code whose children can be listed: an area, a sub-area or a station (none)."""


class FoundLocations(BaseModel):
    """The locations found: the one a name means, or a level's children in site order."""

    model_config = ConfigDict(frozen=True)

    locations: tuple[Location, ...]


def register(server: MCPServer[AppContext]) -> None:
    """Add `find_locations` to `server`."""

    @server.tool(name="find_locations", description=DESCRIPTION)
    @counted
    async def find_locations(
        ctx: Context[AppContext],
        *,
        prefecture: Annotated[
            str, one_of(Prefecture), Field(description="Prefecture slug, e.g. tokyo")
        ],
        name: Annotated[str | None, Field(description="Japanese place name, e.g. 恵比寿駅")] = None,
        parent: Annotated[
            str | None,
            Field(description="List what is under this code, e.g. A1303 or A130302"),
        ] = None,
        kind: Annotated[
            str | None,
            one_of(LocationKind, optional=True),
            Field(description="Only this kind of place, with name"),
        ] = None,
    ) -> Annotated[CallToolResult, FoundLocations]:
        app = ctx.request_context.lifespan_context
        try:
            where, wanted = _validate(prefecture, name, parent, kind)
            if name is not None:
                codes, resolved = await app.resolver.place(where, name, wanted)
                path_codes = tuple(c for c in codes.model_dump(include=set(LEVELS)).values() if c)
                deepest = path_codes[-1] if path_codes else where.value
                location = location_from_codes(where, path_codes, {deepest: resolved.name})
                found = FoundLocations(locations=(app.catalogue.learn(location),))
            else:
                found = FoundLocations(locations=tuple(await app.catalogue.children(where, parent)))
        except TabelogError as error:
            return failure(error, "locations.failed")
        return CallToolResult(
            content=[TextContent(type="text", text=found.model_dump_json(indent=2))],
            structured_content=found.model_dump(mode="json"),
        )


def _validate(
    prefecture: str, name: str | None, parent: str | None, kind: str | None
) -> tuple[Prefecture, LocationKind | None]:
    """Check the arguments together; raise `InvalidQueryError` naming those at fault."""
    description = f"prefecture={prefecture!r} name={name!r} parent={parent!r} kind={kind!r}"
    unsupported = tuple(
        field
        for field, valid in (
            ("prefecture", prefecture in Prefecture),
            ("kind", kind is None or kind in LocationKind),
            ("parent", parent is None or PARENT.fullmatch(parent) is not None),
            ("name", name is None or bool(name.strip())),
        )
        if not valid
    )
    if unsupported:
        raise InvalidQueryError(description, "not a supported value", unsupported)
    if name is not None and parent is not None:
        raise InvalidQueryError(
            description, "give a name or a parent, not both", ("name", "parent")
        )
    if kind is not None and name is None:
        raise InvalidQueryError(
            description, "a kind narrows a name: give a name with it", ("kind",)
        )
    return Prefecture(prefecture), LocationKind(kind) if kind is not None else None
