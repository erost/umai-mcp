"""Parse a restaurant page (`/<prefecture>/<area>/<sub-area>/<id>/`) into a `RestaurantPage`.

Pure: the only input is the fetched `Page` (design D6 of `restaurant-details`). The
details are the label and value rows of the page's info tables.
"""

import re

from selectolax.lexbor import LexborHTMLParser, LexborNode

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Page, RestaurantDetails, RestaurantPage
from umai_mcp.tabelog.text import normalize_text

# Selectors, kept together so a site redesign is a one-place fix.
NAME = "h2.display-name"
TABLE_ROWS = "table.rstinfo-table__table tr"
ADDRESS = ".rstinfo-table__address"
TELEPHONE = ".rstinfo-table__tel-num"
HOURS_UPDATED = ".rstinfo-table__business-updated"
BUDGET_ITEM = ".rstinfo-table__budget-item"
DINNER = ".c-rating-v3__time--dinner"
LUNCH = ".c-rating-v3__time--lunch"
BUDGET_VALUE = "em"
SELECTORS = (
    NAME,
    TABLE_ROWS,
    ADDRESS,
    TELEPHONE,
    HOURS_UPDATED,
    BUDGET_ITEM,
    DINNER,
    LUNCH,
    BUDGET_VALUE,
)
"""Every selector above and each row's `th` and `td`: what `synthesize_fixture.py` keeps."""

LABELS = {
    "住所": "address",
    "営業時間": "opening_hours",
    "定休日": "closed_days",
    "予算": "budget",
    "電話番号": "phone",
    "予約・お問い合わせ": "phone",
    "予約可否": "reservations",
    "交通手段": "access",
    "席数": "seats",
    "個室": "private_rooms",
    "禁煙・喫煙": "smoking",
    "支払い方法": "payment_methods",
    "サービス料・チャージ": "service_charge",
    "駐車場": "parking",
    "ホームページ": "website",
    "オープン日": "opened",
}
"""Row labels (without spaces) and the `RestaurantDetails` field each one fills."""

MISSING = frozenset({"", "-"})
CLOSED_DAYS_HEADING = re.compile(r"^■\s*定休日")
SECTION_HEADING = re.compile(r"^■")


def parse_restaurant_page(page: Page) -> RestaurantPage:
    """Read the restaurant's name and details.

    Raises `ParseError` for anything that isn't a restaurant page.
    """
    tree = LexborHTMLParser(page.html)
    name_node = tree.css_first(NAME)
    name = normalize_text(name_node.text()) if name_node is not None else ""
    rows = tree.css(TABLE_ROWS)
    if not name or not rows:
        raise ParseError(page.path, "not a tabelog.com restaurant page (no name or info table)")
    values: dict[str, str] = {}
    row_closed_days: dict[str, str] = {}
    seen: set[str] = set()
    for row in rows:
        cell = row.css_first("td")
        field = field_of(row)
        if field is None or cell is None or field in seen:
            continue
        seen.add(field)
        read = read_cell(field, cell) or {}
        (row_closed_days if field == "closed_days" else values).update(read)
    # A 定休日 row beats the closing days split off the hours cell, whatever the row order.
    return RestaurantPage(name=name, details=RestaurantDetails(**(values | row_closed_days)))


def field_of(row: LexborNode) -> str | None:
    """Return the `RestaurantDetails` field a table row fills, from its label, or `None`."""
    label = row.css_first("th")
    return LABELS.get("".join(normalize_text(label.text()).split())) if label else None


def read_cell(field: str, cell: LexborNode) -> dict[str, str] | None:
    """Return a row's value as `{field: text}` (two fields for the hours), or `None`."""
    match field:
        case "address":
            return _one(field, _lines(cell.css_first(ADDRESS) or cell, separator=""))
        case "phone":
            return _one(field, _lines(cell.css_first(TELEPHONE) or cell, separator=""))
        case "budget":
            return _one(field, _budget(cell))
        case "opening_hours":
            return _hours(cell)
        case _:
            return _one(field, _lines(cell))


def _one(field: str, lines: list[str]) -> dict[str, str] | None:
    text = "\n".join(lines)
    return None if text in MISSING else {field: text}


def _lines(node: LexborNode, *, separator: str = "\n") -> list[str]:
    """Return the node's text, NFKC-normalised, one entry per line (blank lines dropped)."""
    text = node.text(separator=separator)
    return [line for part in text.split("\n") if (line := normalize_text(part))]


def _budget(cell: LexborNode) -> list[str]:
    lines: list[str] = []
    for item in cell.css(BUDGET_ITEM):
        value = item.css_first(BUDGET_VALUE)
        text = normalize_text(value.text()) if value is not None else ""
        if text in MISSING:
            continue
        kind = "Dinner" if item.css_first(DINNER) else "Lunch" if item.css_first(LUNCH) else None
        lines.append(f"{kind}: {text}" if kind else text)
    return lines or _lines(cell)


def _hours(cell: LexborNode) -> dict[str, str] | None:
    """Split the hours cell into opening hours and its `■ 定休日` section."""
    for updated in cell.css(HOURS_UPDATED):
        updated.decompose()
    hours: list[str] = []
    closed: list[str] = []
    in_closed = False
    for line in _lines(cell):
        if CLOSED_DAYS_HEADING.match(line):
            in_closed = True
            continue
        if SECTION_HEADING.match(line):
            in_closed = False
        (closed if in_closed else hours).append(line)
    found = {
        field: text
        for field, lines in (("opening_hours", hours), ("closed_days", closed))
        if (text := "\n".join(lines)) not in MISSING
    }
    return found or None
