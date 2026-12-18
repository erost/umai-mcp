"""Read a page's location breadcrumb (全国 › prefecture › … › this location).

Restaurant list pages and location top pages carry the same breadcrumb. Pure:
codes come from link targets, never from text.
"""

from selectolax.lexbor import LexborHTMLParser

from umai_mcp.tabelog.models import Location
from umai_mcp.tabelog.paths import location_from_codes, parse_location_href
from umai_mcp.tabelog.text import normalize_text

BREADCRUMB = "ol.c-breadcrumbs--mappin li.c-breadcrumbs__item"
"""Links from 全国 down to the parent, then `.is-current` with this location's name."""
BREADCRUMB_CURRENT = "ol.c-breadcrumbs--mappin li.is-current"
SELECTORS = (BREADCRUMB, BREADCRUMB_CURRENT)
"""Every selector above: parsers that read the breadcrumb include them in theirs."""


def read_breadcrumb(tree: LexborHTMLParser, page_path: str) -> Location | None:
    """Read the location breadcrumb, naming the page's own location.

    Returns `None` when the page has no location breadcrumb or its path is not a
    location path.
    """
    own = parse_location_href(page_path, cities=True)
    current = tree.css_first(BREADCRUMB_CURRENT)
    if own is None or current is None:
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
    names[codes[-1] if codes else prefecture.value] = normalize_text(current.text())
    return location_from_codes(prefecture, codes, names)
