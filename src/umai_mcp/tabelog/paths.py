"""tabelog.com location paths: links, breadcrumbs and redirects read back into codes.

Pure: no I/O. One pattern covers both trees, area (`A####/A######/R…/`) and city
(`C…/C…/`), so links, breadcrumbs and redirects all read paths the same way.
"""

import re
from urllib.parse import urlsplit

from pydantic import ValidationError

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Location, LocationInput, LocationKind, Place, Prefecture

LOCATION_PATH = re.compile(
    r"/(?P<prefecture>[a-z]+)/"
    r"(?:(?P<area>A\d{4})/(?:(?P<sub_area>A\d{6})/(?:(?P<station>R\d{1,6})/)?)?"
    r"|(?P<city>C\d{1,6})/(?:(?P<town>C\d{1,6})/)?)?"
    r"(?P<list>rstLst/.*)?"
)
"""A location's top page path, in either tree, maybe followed by `rstLst/…`."""
LEVELS = ("area", "sub_area", "station", "city", "town")
"""The pattern's code groups, top-down within each tree."""


def parse_location_href(
    href: str, *, cities: bool = False
) -> tuple[Prefecture, tuple[str, ...]] | None:
    """Return the prefecture and top-down codes a tabelog.com location link points to.

    Accepts absolute and relative links, with or without `rstLst/…` and a query.
    Anything else (restaurants, facilities, other sites) gives `None`, and so do
    city and town links unless `cities` is set.
    """
    parts = urlsplit(href)
    if parts.netloc not in {"", "tabelog.com"}:
        return None
    match = LOCATION_PATH.fullmatch(parts.path)
    if match is None or (match["city"] is not None and not cities):
        return None
    try:
        prefecture = Prefecture(match["prefecture"])
    except ValueError:
        return None
    return prefecture, tuple(match[level] for level in LEVELS if match[level] is not None)


def parse_location_path(prefecture: Prefecture, path: str) -> LocationInput:
    """Read a location's top page path, as a redirect gives it, back into codes.

    Accepts `/<prefecture>/` followed by area-tree or city-tree codes, nothing else
    (no `rstLst/`, no query). Raises `ParseError` for any other path, and for a
    path in another prefecture.
    """
    match = LOCATION_PATH.fullmatch(path)
    if match is None or match["list"] is not None or match["prefecture"] != prefecture.value:
        raise ParseError(path, f"not a location path in {prefecture}")
    codes = {level: match[level] for level in LEVELS if match[level] is not None}
    try:
        return LocationInput.model_validate({"prefecture": prefecture, **codes})
    except ValidationError as error:
        reason = error.errors()[0]["msg"].removeprefix("Value error, ")
        raise ParseError(path, f"not a location path ({reason})") from error


def kind_of(code: str) -> LocationKind:
    """Return the kind of an area-tree code, from its shape (`A####`, `A######`, `R…`)."""
    if code.startswith("R"):
        return LocationKind.STATION
    return LocationKind.AREA if len(code) == len("A0000") else LocationKind.SUB_AREA


def location_from_codes(
    prefecture: Prefecture, codes: tuple[str, ...], names: dict[str, str]
) -> Location:
    """Build a `Location` from top-down codes, naming each level from `names`."""
    if codes and codes[0].startswith("C"):
        # The city tree: a city, then maybe a town; same shape, told apart by position.
        levels = dict(zip(("city", "town"), codes, strict=False))
    else:
        levels = {kind_of(code).value: code for code in codes}
    places = {level: Place(code=code, name=names.get(code)) for level, code in levels.items()}
    return Location(prefecture=prefecture, **places)
