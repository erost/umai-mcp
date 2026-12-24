"""Parse a restaurant list page (`…/rstLst/…`) into `SearchResults`.

Pure: the only input is the fetched `Page` (design D4 of `add-restaurant-search`).
"""

import re

from selectolax.lexbor import LexborHTMLParser, LexborNode

from umai_mcp.tabelog.errors import NotFoundError, ParseError
from umai_mcp.tabelog.models import Page, RestaurantSummary, SearchResults
from umai_mcp.tabelog.parsers.breadcrumb import BREADCRUMB, BREADCRUMB_CURRENT, read_breadcrumb
from umai_mcp.tabelog.text import normalize_text

# Selectors, kept together so a site redesign is a one-place fix.
PAGE_COUNT = ".c-page-count"
ITEMS = ".js-rstlist-info .list-rst[data-rst-id]"
NAME = ".list-rst__rst-name-target"
RATING = ".list-rst__rating-val"
REVIEW_COUNT = ".list-rst__rvw-count-num"
SAVE_COUNT = ".list-rst__save-count-num"
BUDGET = ".c-rating-v3"
DINNER = ".c-rating-v3__time--dinner"
LUNCH = ".c-rating-v3__time--lunch"
BUDGET_VALUE = ".c-rating-v3__val"
AREA_GENRE = ".list-rst__area-genre"
CLOSED_DAYS = ".list-rst__holiday-text"
RANK = ".list-rst__rank-no"
AWARD = ".list-rst__award-badge"
SELECTORS = (
    PAGE_COUNT,
    ITEMS,
    NAME,
    RATING,
    REVIEW_COUNT,
    SAVE_COUNT,
    BUDGET,
    DINNER,
    LUNCH,
    BUDGET_VALUE,
    AREA_GENRE,
    CLOSED_DAYS,
    RANK,
    AWARD,
    BREADCRUMB,
    BREADCRUMB_CURRENT,
)
"""Every selector above: `scripts/synthesize_fixture.py` keeps only what they match."""

PAGE_SIZE = 20
"""Restaurants per list page: what every captured page showed, with no size option on the site."""

NOT_FOUND_TITLE = "お探しのページが見つかりません"
TOTAL = re.compile(r"全\s*([\d,]+)\s*件")
SHOWN = re.compile(r"([\d,]+)\s*~\s*([\d,]+)\s*件を表示")
"""The range a page shows, `1~5 件を表示`: which of the matches it lists."""
MISSING = frozenset({"", "-"})


def parse_restaurant_list(page: Page) -> SearchResults:
    """Read the total and the listed restaurants.

    Raises `NotFoundError` for the site's "page not found" page and `ParseError`
    for anything that isn't a restaurant list.
    """
    tree = LexborHTMLParser(page.html)
    title = tree.css_first("title")
    if title is not None and normalize_text(title.text()).startswith(NOT_FOUND_TITLE):
        raise NotFoundError(page.path, "no such location on tabelog.com")
    total = _total(tree, page.path)
    location = read_breadcrumb(tree, page.path)
    if total == 0:
        # A page with no matches lists restaurants it suggests instead: ignore them.
        return SearchResults(path=page.path, total=0, restaurants=(), location=location)
    items = tree.css(ITEMS)
    if not items:
        raise ParseError(page.path, f"tabelog.com reports {total} restaurants but lists none")
    shown = _shown(tree)
    if shown is not None:
        # Other restaurants can follow the matches in the same container (`list-page-beyond-range`).
        items = items[:shown]
    restaurants = tuple(_restaurant(item, page.path) for item in items)
    return SearchResults(path=page.path, total=total, restaurants=restaurants, location=location)


def _total(tree: LexborHTMLParser, path: str) -> int:
    count = tree.css_first(PAGE_COUNT)
    match = TOTAL.search(_text(count) or "") if count is not None else None
    if match is None:
        raise ParseError(path, "not a tabelog.com restaurant list (no result count)")
    return int(match.group(1).replace(",", ""))


def _shown(tree: LexborHTMLParser) -> int | None:
    """Return how many restaurants the page's range counts, or `None` when it shows none.

    `41~53 件を表示` counts 13. A range that can't be read, or that runs backwards, is none.
    """
    count = tree.css_first(PAGE_COUNT)
    match = SHOWN.search(_text(count) or "") if count is not None else None
    if match is None:
        return None
    first, last = (int(group.replace(",", "")) for group in match.groups())
    return last - first + 1 if 1 <= first <= last else None


def _restaurant(item: LexborNode, path: str) -> RestaurantSummary:
    name_link = item.css_first(NAME)
    name = _text(name_link)
    url = name_link.attributes.get("href") if name_link is not None else None
    if name is None or not url or not url.startswith("https://tabelog.com/"):
        raise ParseError(path, "a listed restaurant has no name or link")
    location, genres = _area_genre(_text(item.css_first(AREA_GENRE)))
    return RestaurantSummary(
        id=item.attributes.get("data-rst-id") or "",
        name=name,
        url=url,
        rating=_number(_text(item.css_first(RATING)), float),
        review_count=_number(_text(item.css_first(REVIEW_COUNT)), int),
        save_count=_number(_text(item.css_first(SAVE_COUNT)), int),
        dinner_budget=_budget(item, DINNER),
        lunch_budget=_budget(item, LUNCH),
        location=location,
        genres=genres,
        closed_days=_text(item.css_first(CLOSED_DAYS)),
        rank=_number(_text(item.css_first(RANK)), int),
        awards=tuple(
            text
            for badge in item.css(AWARD)
            if (text := _text(badge.css_first("i") or badge)) is not None
        ),
    )


def _text(node: LexborNode | None) -> str | None:
    """Normalised text of `node`, or `None` when it's missing or shows as `-`."""
    if node is None:
        return None
    text = normalize_text(node.text())
    return None if text in MISSING else text


def _number[N: (int, float)](text: str | None, kind: type[N]) -> N | None:
    if text is None:
        return None
    try:
        return kind(text.replace(",", ""))
    except ValueError:
        return None


def _budget(item: LexborNode, time_selector: str) -> str | None:
    for budget in item.css(BUDGET):
        if budget.css_first(time_selector) is not None:
            return _text(budget.css_first(BUDGET_VALUE))
    return None


def _area_genre(text: str | None) -> tuple[str | None, tuple[str, ...]]:
    """Split `東京駅 109m / うどん、カレーうどん` into location and genres."""
    if text is None:
        return None, ()
    location, separator, genres = text.partition("/")
    if not separator:
        location, genres = "", text
    return (
        location.strip() or None,
        tuple(genre.strip() for genre in genres.split("、") if genre.strip()),
    )
