"""Parse the map's answer (`/xml/rstmap?…`) into the restaurants of a box.

Pure, like the other parsers: the only input is the fetched `Page`. The answer is XML,
read with selectolax's lexbor like the pages: only the markers' attributes matter.
"""

from selectolax.lexbor import LexborHTMLParser, LexborNode

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import MapAnswer, MapMarker, Page, RestaurantSummary
from umai_mcp.tabelog.text import normalize_text

ROOT = "markers"
INFO = "srchinfo"
MARKER = "marker"
SELECTORS = (ROOT, INFO, MARKER)
"""The elements read: `scripts/synthesize_fixture.py` keeps only these in a fixture."""

BASE_URL = "https://tabelog.com"
MISSING = frozenset({"", "-"})
GENRE_SEPARATOR = "、"


def parse_point_map(page: Page) -> MapAnswer:
    """Read the total and the markers of a map answer.

    Raises `ParseError` for anything that is not the map's XML, so the search fails as
    `tabelog_unavailable` and not as an empty area.
    """
    tree = LexborHTMLParser(page.html)
    info = tree.css_first(INFO)
    if tree.css_first(ROOT) is None or info is None:
        raise ParseError(page.path, "not a tabelog.com map answer (no markers)")
    total = _count(info.attributes.get("cnt"), page.path)
    markers = tuple(_marker(node, page.path) for node in tree.css(MARKER))
    if total == 0 and markers:
        raise ParseError(page.path, "tabelog.com reports no restaurants but lists some")
    return MapAnswer(path=page.path, total=total, markers=markers)


def _count(value: str | None, path: str) -> int:
    if value is None or not value.isdecimal():
        raise ParseError(path, "the map answer has no result count")
    return int(value)


def _marker(node: LexborNode, path: str) -> MapMarker:
    attributes = node.attributes
    name = _text(attributes.get("rstname"))
    page = attributes.get("rsturl")
    identifier = attributes.get("id")
    latitude = _number(attributes.get("lat"), float)
    longitude = _number(attributes.get("lng"), float)
    if not name or not page or not page.startswith("/") or not identifier:
        raise ParseError(path, "a marker has no id, name or page")
    if latitude is None or longitude is None:
        raise ParseError(path, "a marker has no position")
    genres = _text(attributes.get("rstcat"))
    summary = RestaurantSummary(
        id=identifier,
        name=name,
        url=f"{BASE_URL}{page}",
        rating=_number(attributes.get("score"), float) or None,  # 0.0 is an unrated restaurant
        review_count=_number(attributes.get("rvwcnt"), int),
        save_count=None,
        dinner_budget=_text(attributes.get("price_range2")),
        lunch_budget=_text(attributes.get("price_range1")),
        location=_text(attributes.get("station_name")),
        genres=tuple(genres.split(GENRE_SEPARATOR)) if genres else (),
        closed_days=None,
        rank=None,
        awards=(),
    )
    return MapMarker(summary=summary, latitude=latitude, longitude=longitude)


def _text(value: str | None) -> str | None:
    """Normalised text, or `None` when the marker has none or shows `-`."""
    if value is None:
        return None
    text = normalize_text(value)
    return None if text in MISSING else text


def _number[N: (int, float)](value: str | None, kind: type[N]) -> N | None:
    try:
        return kind(value.replace(",", "")) if value is not None else None
    except ValueError:
        return None
