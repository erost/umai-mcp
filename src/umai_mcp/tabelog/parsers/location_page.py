"""Parse a location page (prefecture, area or sub-area top page) into `LocationPage`.

Pure: the only input is the fetched `Page` (`add-location-catalogue` design D4).
Codes always come from link targets, never from text.
"""

import re
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict
from selectolax.lexbor import LexborHTMLParser

from umai_mcp.tabelog.errors import NotFoundError, ParseError
from umai_mcp.tabelog.models import Location, LocationKind, Page, Place, Prefecture
from umai_mcp.tabelog.text import normalize_text

# Selectors, kept together so a site redesign is a one-place fix.
BREADCRUMB = "ol.c-breadcrumbs--mappin li.c-breadcrumbs__item"
"""Links from 全国 down to the parent, then `.is-current` with this location's name."""
BREADCRUMB_CURRENT = "ol.c-breadcrumbs--mappin li.is-current"
PICKER = "#js-leftnavi-area-balloon"
"""The 「エリアから探す」 picker: areas, sub-areas or stations under this location."""
PICKER_LINKS = (
    "#js-leftnavi-area-balloon .list-balloon__list-item a, "
    "#js-leftnavi-area-balloon .list-balloon__sub-list-item a"
)
SELECTORS = (BREADCRUMB, BREADCRUMB_CURRENT, PICKER_LINKS)
"""Every selector above: `scripts/synthesize_fixture.py` keeps only what they match."""

NOT_FOUND_TITLE = "お探しのページが見つかりません"
LOCATION_PATH = re.compile(
    r"^/(?P<prefecture>[a-z]+)/(?P<codes>(?:A\d{4}/)?(?:A\d{6}/)?(?:R\d{1,6}/)?)(?:rstLst/.*)?$"
)
CITY_PATH = re.compile(
    r"^/(?P<prefecture>[a-z]+)/(?P<codes>C\d{1,6}/(?:C\d{1,6}/)?)(?:rstLst/.*)?$"
)
"""A city or town path (`/tokyo/C13114/C36655/`): read in breadcrumbs only, never as a child."""
NEXT_KIND = {
    LocationKind.PREFECTURE: LocationKind.AREA,
    LocationKind.AREA: LocationKind.SUB_AREA,
    LocationKind.SUB_AREA: LocationKind.STATION,
}


class ChildLink(BaseModel):
    """A location linked from its parent's page."""

    model_config = ConfigDict(frozen=True)

    kind: LocationKind
    code: str
    name: str


class LocationPage(BaseModel):
    """What a location page says about its place in the tree."""

    model_config = ConfigDict(frozen=True)

    location: Location
    """This page's location, with the names its breadcrumb gives."""
    children: tuple[ChildLink, ...]
    """Locations one level down, in page order; empty for a station."""


def parse_location_href(
    href: str, *, cities: bool = False
) -> tuple[Prefecture, tuple[str, ...]] | None:
    """Return the prefecture and codes a tabelog.com location link points to.

    Accepts absolute and relative links, with or without `rstLst/…` and a query.
    Anything else (restaurants, facilities, other sites) gives `None`, and so do
    city and town links unless `cities` is set: they are not part of the area
    tree that location pages list.
    """
    parts = urlsplit(href)
    if parts.netloc not in {"", "tabelog.com"}:
        return None
    match = LOCATION_PATH.match(parts.path)
    if match is None and cities:
        match = CITY_PATH.match(parts.path)
    if match is None:
        return None
    try:
        prefecture = Prefecture(match["prefecture"])
    except ValueError:
        return None
    return prefecture, tuple(code for code in match["codes"].split("/") if code)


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


def kind_of(code: str) -> LocationKind:
    """Return the kind of location a code names, from its shape (`A####`, `A######`, `R…`)."""
    if code.startswith("R"):
        return LocationKind.STATION
    return LocationKind.AREA if len(code) == len("A0000") else LocationKind.SUB_AREA


def read_breadcrumb(tree: LexborHTMLParser, page_path: str) -> Location | None:
    """Read the location breadcrumb, naming the page's own location.

    Returns `None` when the page has no location breadcrumb or its path is not a
    location path.
    """
    own = parse_location_href(page_path, cities=True)
    if own is None or tree.css_first(BREADCRUMB_CURRENT) is None:
        return None
    prefecture, codes = own
    names: dict[str, str] = {}
    for item in tree.css(BREADCRUMB):
        link = item.css_first("a")
        if link is None:
            continue
        target = parse_location_href(link.attributes.get("href") or "", cities=True)
        if target is not None and target[0] is prefecture:
            key = target[1][-1] if target[1] else prefecture.value
            names[key] = normalize_text(link.text())
    current = tree.css_first(BREADCRUMB_CURRENT)
    if current is not None:
        names[codes[-1] if codes else prefecture.value] = normalize_text(current.text())
    return location_from_codes(prefecture, codes, names)


def parse_location_page(page: Page) -> LocationPage:
    """Read a location page's own place and the locations it links one level down.

    Raises `NotFoundError` for the site's "page not found" page and `ParseError`
    for a page without a location breadcrumb.
    """
    tree = LexborHTMLParser(page.html)
    title = tree.css_first("title")
    if title is not None and normalize_text(title.text()).startswith(NOT_FOUND_TITLE):
        raise NotFoundError(page.path, "tabelog.com has no such location")
    location = read_breadcrumb(tree, page.path)
    if location is None:
        raise ParseError(page.path, "not a location page (no location breadcrumb)")
    next_kind = NEXT_KIND.get(location.kind)
    own = parse_location_href(page.path)
    children: dict[str, ChildLink] = {}
    if next_kind is not None and own is not None:
        for link in tree.css(PICKER_LINKS):
            target = parse_location_href(link.attributes.get("href") or "")
            if target is None or target[0] is not own[0]:
                continue
            codes = target[1]
            if len(codes) != len(own[1]) + 1 or codes[:-1] != own[1]:
                continue  # not one level below this page (shortcuts, filters)
            code = codes[-1]
            if kind_of(code) is not next_kind:
                continue  # e.g. a station linked straight from an area page
            name = normalize_text(link.text())
            if code not in children and name:
                children[code] = ChildLink(kind=next_kind, code=code, name=name)
    return LocationPage(location=location, children=tuple(children.values()))
