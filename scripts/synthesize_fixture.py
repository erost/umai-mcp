"""Turn a captured tabelog.com page into a synthetic test fixture.

    uv run python scripts/synthesize_fixture.py NAME [--items N] [--total N] [--seed N]
        [--name FORMAT]

Reads `tests/fixtures/raw/NAME.html`, a real page saved by `capture_fixture.py`
(gitignored, never committed), and writes `tests/fixtures/html/NAME.html` with
only what the page's parser reads:

- the `<title>`, the elements the parser's selectors match and their ancestors;
  everything else (images, links, ads, scripts, other text) is dropped, and so
  are all attributes except `lang`, `class`, `href` and `data-rst-id`;
- identifying values are replaced: restaurant names become `Restaurant 1`,
  `Restaurant 2`, ...; ids and links are renumbered; locations become
  `Station N`; ratings, review and save counts are random, seeded so the
  output is reproducible;
- categorical values (genres, budgets, closed days, ranks, award badges) are
  kept, so the parser's handling of them stays tested;
- location names in the breadcrumb become generated names (`エリア1・エリア1東`,
  `地区1・地区1北`, `テスト1駅`, `市町1`), the same name for the same code
  everywhere on the page. Location codes (`A1311`, `R1157`, `C13114`) are kept:
  they are the site's structure, like genre slugs, and tests fetch fixtures by
  the paths built from them. Prefecture names (`東京都`) are public and kept.
  Links that are not locations (facilities, landmarks) become `施設N`;
- the `<title>` becomes a generic one, except on "page not found" pages.

A raw `NAME.xml` is a map answer (`/xml/rstmap?…`): `tests/fixtures/xml/NAME.xml` keeps
its total, genres, price bands and area codes, and generates everything else: names, ids,
station names and coordinates (around a generated point, `MAP_CENTRE`).

`--items` keeps only the first N restaurants (promoted entries stay),
`--total` overrides the page's result count, `--seed` changes the random
values and `--name` the name format (`{n}` is the restaurant's position).
"""

import argparse
import html
import random
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from umai_mcp.tabelog.models import LocationKind, Prefecture
from umai_mcp.tabelog.parsers import (
    breadcrumb,
    genre_list,
    point_map,
    restaurant_list,
    restaurant_page,
)
from umai_mcp.tabelog.paths import kind_of, parse_location_href
from umai_mcp.tabelog.text import normalize_text

ROOT = Path(__file__).parents[1]
RAW = ROOT / "tests" / "fixtures" / "raw"
FIXTURES = ROOT / "tests" / "fixtures" / "html"
MAP_FIXTURES = ROOT / "tests" / "fixtures" / "xml"

KEPT_ATTRIBUTES = ("lang", "class", "data-rst-id")
OWN_LOCATION_LINKS = (
    ('link[rel="canonical"]', "href"),
    ("ol.c-breadcrumbs--knifeset a", "href"),
    (".navi-rstlst__tab a", "href"),
)
"""Links that point at the page's own location, best first."""
GENERIC_TITLE = "テストページ | 食べログ"
LOCATION_NAMES = {
    LocationKind.AREA: "エリア{n}・エリア{n}東",
    LocationKind.SUB_AREA: "地区{n}・地区{n}北",
    LocationKind.STATION: "テスト{n}駅",
    LocationKind.CITY: "市町{n}",
}
"""Generated names; towns share the cities' (their codes have the same shape)."""
VOID_TAGS = frozenset({"area", "br", "col", "hr", "img", "input", "link", "meta", "source", "wbr"})
MISSING = frozenset({"", "-"})
CLOSED_DAYS = re.compile(r"[月火水木金土日祝・、年末始不定休なし無]+")
PAGE_VALUES = {
    "address": "東京都テスト区1-2-3 テストビル",
    "phone": "03-0000-0000",
    "access": "テスト1駅から徒歩5分\nテスト1駅から500m",
    "website": "https://example.com/restaurant-1",
}
"""Identifying values of a restaurant page, replaced by these."""
LISTED = ".js-rstlist-info .list-rst"
"""Every listed entry, including promoted ones that have no `data-rst-id`."""
ITEM_PARTS = tuple(
    s
    for s in restaurant_list.SELECTORS
    if s not in {restaurant_list.PAGE_COUNT, restaurant_list.ITEMS}
)
MAP_CENTRE = (35.0, 139.0)
"""Where a map fixture's restaurants are put: a generated point, not a real place."""
MAP_SPREAD = (0.004, 0.005)
"""How far, in degrees of latitude and longitude, from `MAP_CENTRE` they are put."""
MAP_FIRST_ID = 13_000_000
RESTAURANT_ID = re.compile(r"/\d{6,}/.*$")
SHOWN_RANGE = re.compile(r"(\d+)\s*[~～]\s*(\d+)")
TOTAL = re.compile(r"全\s*[\d,]+\s*件")


@dataclass(frozen=True)
class Options:
    """What to change beyond the defaults."""

    items: int | None = None
    total: int | None = None
    seed: int = 0
    name: str = "Restaurant {n}"


@dataclass
class Edits:
    """What to keep and what to replace, by node (`LexborNode.mem_id`)."""

    keep: list[LexborNode] = field(default_factory=list[LexborNode])
    text: dict[int, str] = field(default_factory=dict[int, str])
    """Replacement for all of an element's content."""
    attributes: dict[int, dict[str, str]] = field(default_factory=dict[int, dict[str, str]])


def synthesize(raw: str, options: Options) -> str:
    """Return the synthetic fixture for a captured restaurant list page."""
    tree = LexborHTMLParser(raw)
    edits = Edits()
    for title in tree.css("title"):
        edits.keep.append(title)
        if not normalize_text(title.text()).startswith(restaurant_list.NOT_FOUND_TITLE):
            edits.text[title.mem_id] = GENERIC_TITLE
    if tree.css_first(restaurant_page.NAME) is not None:
        _restaurant_page(tree, options, edits)
    else:
        _restaurant_list(tree, options, edits)
        _locations(tree, edits)
    return _render(tree, edits)


def synthesize_map(raw: str, options: Options) -> str:
    """Return the synthetic fixture for a captured map answer (`/xml/rstmap?…`).

    Only what `point_map` reads is kept. Names, ids and station names are generated,
    coordinates are generated around `MAP_CENTRE`, ratings and review counts are random
    (seeded); genres, price bands and the area codes in each page path are kept.
    """
    tree = LexborHTMLParser(raw)
    info = tree.css_first(point_map.INFO)
    cnt = info.attributes.get("cnt", "0") if info is not None else "0"
    markers = tree.css(point_map.MARKER)[: options.items]
    rng = random.Random(options.seed)  # noqa: S311 - fixture values, not security
    count = options.total if options.total is not None else cnt
    lines = [
        '<?xml version="1.0" encoding="utf-8" ?>',
        f"<{point_map.ROOT}>",
        f'<{point_map.INFO} cnt="{count}" nextpg="" prevpg="" />',
    ]
    for n, marker in enumerate(markers, start=1):
        source = marker.attributes
        unrated = float(source.get("score") or 0) == 0
        values = {
            "id": str(MAP_FIRST_ID + n),
            "rsturl": RESTAURANT_ID.sub(f"/{MAP_FIRST_ID + n}/", source.get("rsturl") or ""),
            "rstname": options.name.format(n=n),
            "rstcat": source.get("rstcat") or "",
            "rvwcnt": "0" if unrated else str(rng.randint(1, 3000)),
            "score": "0.0" if unrated else f"{rng.uniform(3.0, 4.0):.2f}",
            "price_range1": source.get("price_range1") or "",
            "price_range2": source.get("price_range2") or "",
            "station_name": f"テスト{n}駅",
            "lat": f"{MAP_CENTRE[0] + rng.uniform(-1, 1) * MAP_SPREAD[0]:.6f}",
            "lng": f"{MAP_CENTRE[1] + rng.uniform(-1, 1) * MAP_SPREAD[1]:.6f}",
        }
        attributes = "".join(f' {name}="{html.escape(value)}"' for name, value in values.items())
        lines.append(f"<{point_map.MARKER}{attributes} />")
    lines.append(f"</{point_map.ROOT}>")
    return "\n".join(lines) + "\n"


def synthesize_genre_list(raw: str, options: Options) -> str:
    """Return the synthetic fixture for a captured category list (`/xml/list_category1?…`).

    Only what `genre_list` reads is kept. The genres' names and codes are tabelog.com's data,
    so both are generated (`ジャンル1`, `GENRE1`, ...); the "all" entry, which is the form's
    own label and carries no genre, is kept as it is.
    """
    tree = LexborHTMLParser(raw)
    lines = ['<?xml version="1.0" encoding="utf-8" ?>', f"<{genre_list.ROOT}>"]
    number = 0
    for node in tree.css(genre_list.ITEM)[: options.items]:
        if node.attributes.get("optval") == genre_list.ALL:
            lines.append(f'<{genre_list.ITEM} name="すべて" optval="{genre_list.ALL}" />')
            continue
        number += 1
        lines.append(f'<{genre_list.ITEM} name="ジャンル{number}" optval="GENRE{number}" />')
    lines.append(f"</{genre_list.ROOT}>")
    return "\n".join(lines) + "\n"


def _locations(tree: LexborHTMLParser, edits: Edits) -> None:
    """Keep the breadcrumb, with generated location names."""
    names: dict[str, str] = {}
    counters = dict.fromkeys(LOCATION_NAMES, 0)
    others = 0

    def name_for(code: str) -> str:
        if code not in names:
            kind = LocationKind.CITY if code.startswith("C") else kind_of(code)
            counters[kind] += 1
            names[code] = LOCATION_NAMES[kind].format(n=counters[kind])
        return names[code]

    own = _own_location(tree)
    for current in tree.css(breadcrumb.BREADCRUMB_CURRENT):
        edits.keep.append(current)
        if own is not None and own[1]:
            edits.text[current.mem_id] = name_for(own[1][-1])
        elif own is None:
            edits.text[current.mem_id] = "現在地"
        # A prefecture page keeps its (public) prefecture name.
    for item in tree.css(breadcrumb.BREADCRUMB):
        link = item.css_first("a")
        if link is None:
            continue
        edits.keep.append(link)
        href = link.attributes.get("href") or ""
        target = parse_location_href(href, cities=True)
        if target is None and not urlsplit(href).path.startswith("/rstLst/"):  # 全国 stays
            others += 1
            edits.attributes[link.mem_id] = {
                "href": "https://tabelog.com/tokyo/P000000/premiseLst/"
            }
            edits.text[link.mem_id] = f"施設{others}"
            continue
        edits.attributes[link.mem_id] = {"href": href}
        if target is not None and target[1]:
            edits.text[link.mem_id] = name_for(target[1][-1])


def _restaurant_list(tree: LexborHTMLParser, options: Options, edits: Edits) -> None:
    rng = random.Random(options.seed)  # noqa: S311 - fixture values, not security
    items = tree.css(restaurant_list.ITEMS)
    shown = items if options.items is None else items[: options.items]
    dropped = {item.mem_id for item in items[len(shown) :]}
    for entry in tree.css(LISTED):
        if entry.mem_id in dropped:
            continue
        if entry.attributes.get("data-rst-id") is None:
            edits.keep.append(entry)
            edits.text[entry.mem_id] = ""  # promoted: only its presence matters
    for n, item in enumerate(shown, start=1):
        _restaurant(item, n, rng, options, edits)
    for count in tree.css(restaurant_list.PAGE_COUNT):
        text = normalize_text(count.text())
        if options.total is not None:
            text = TOTAL.sub(f"全 {options.total:,} 件", text)
        if options.items is not None:
            text = SHOWN_RANGE.sub(lambda m: f"{m[1]}~{int(m[1]) + len(shown) - 1}", text, count=1)
        edits.keep.append(count)
        edits.text[count.mem_id] = text


def _restaurant_page(tree: LexborHTMLParser, options: Options, edits: Edits) -> None:
    """Keep the info rows the parser reads, with generated names, address, phone and notes."""
    rng = random.Random(options.seed)  # noqa: S311 - fixture values, not security
    for name in tree.css(restaurant_page.NAME):
        edits.keep.append(name)
        edits.text[name.mem_id] = options.name.format(n=1)
    for row in tree.css(restaurant_page.TABLE_ROWS):
        field, cell, label = restaurant_page.field_of(row), row.css_first("td"), row.css_first("th")
        if field is None or cell is None or label is None:
            continue
        edits.keep.extend((row, label, cell))
        if field == "budget":
            edits.keep.extend(cell.css(restaurant_page.BUDGET_ITEM))  # categorical, as listed
            continue
        _page_row(field, cell, rng, edits)


def _page_row(field: str, cell: LexborNode, rng: random.Random, edits: Edits) -> None:
    """Replace a kept info row's value: identifying values are generated, notes shortened."""
    read = restaurant_page.read_cell(field, cell) or {}
    if field in {"address", "phone"}:
        target = cell.css_first(
            restaurant_page.ADDRESS if field == "address" else restaurant_page.TELEPHONE
        )
        if target is not None:
            edits.keep.append(target)
        node = (target or cell).mem_id
        edits.text[node] = PAGE_VALUES[field]
    elif field == "opening_hours":
        closed = read.get("closed_days", "")
        lines = [*read.get("opening_hours", "").split("\n")]
        if closed:
            kept = closed if CLOSED_DAYS.fullmatch(closed) else "不定休"
            lines += ["■ 定休日", kept]
        edits.text[cell.mem_id] = "\n".join(lines)
    elif field in PAGE_VALUES:
        edits.text[cell.mem_id] = PAGE_VALUES[field]
    elif field == "seats":
        edits.text[cell.mem_id] = f"{rng.randint(4, 80)}席"
    elif field != "payment_methods":  # payment brands are categorical: kept as shown
        first, *notes = read.get(field, "").split("\n")
        edits.text[cell.mem_id] = "\n".join([first, "備考"] if notes else [first])


def _restaurant(
    item: LexborNode, n: int, rng: random.Random, options: Options, edits: Edits
) -> None:
    rst_id = item.attributes.get("data-rst-id") or ""
    new_id = f"{rst_id[:2]}{n:06d}"
    edits.keep.append(item)
    edits.attributes[item.mem_id] = {**_kept_attributes(item), "data-rst-id": new_id}
    for selector in ITEM_PARTS:
        edits.keep.extend(item.css(selector))
    for link in item.css(restaurant_list.NAME):
        href = RESTAURANT_ID.sub(f"/{new_id}/", link.attributes.get("href") or "")
        edits.attributes[link.mem_id] = {**_kept_attributes(link), "href": href}
        edits.text[link.mem_id] = options.name.format(n=n)
    _replace(item, restaurant_list.RATING, edits, lambda: f"{rng.uniform(3.0, 4.5):.2f}")
    _replace(item, restaurant_list.REVIEW_COUNT, edits, lambda: f"{rng.randint(1, 3000):,}")
    _replace(item, restaurant_list.SAVE_COUNT, edits, lambda: f"{rng.randint(1, 30000):,}")
    for area in item.css(restaurant_list.AREA_GENRE):
        location, separator, genres = normalize_text(area.text()).partition("/")
        if separator and location.strip():
            station = f"Station {n} {rng.randint(1, 15) * 100}m"
            edits.text[area.mem_id] = f"{station} / {genres.strip()}"


def _replace(item: LexborNode, selector: str, edits: Edits, value: Callable[[], str]) -> None:
    for node in item.css(selector):
        if normalize_text(node.text()) not in MISSING:
            edits.text[node.mem_id] = value()


def _own_location(tree: LexborHTMLParser) -> tuple[Prefecture, tuple[str, ...]] | None:
    """Return the page's own location, from links that point at it (canonical, view tabs)."""
    for selector, attribute in OWN_LOCATION_LINKS:
        node = tree.css_first(selector)
        if node is not None and (
            target := parse_location_href(node.attributes.get(attribute) or "", cities=True)
        ):
            return target
    return None


def _kept_attributes(node: LexborNode) -> dict[str, str]:
    return {name: value or "" for name, value in node.attributes.items() if name in KEPT_ATTRIBUTES}


def _ancestors(node: LexborNode) -> Iterator[LexborNode]:
    parent = node.parent
    while parent is not None:
        yield parent
        parent = parent.parent


def _render(tree: LexborHTMLParser, edits: Edits) -> str:
    kept = {node.mem_id for node in edits.keep}
    shells = {ancestor.mem_id for node in edits.keep for ancestor in _ancestors(node)}
    lines = ["<!DOCTYPE html>"]

    def element(node: LexborNode, depth: int) -> None:
        indent = "  " * depth
        if node.mem_id in kept and node.mem_id not in shells:
            lines.append(indent + _inline(node, edits))  # innermost: keep its content
        elif node.mem_id in kept or node.mem_id in shells:
            lines.append(f"{indent}<{node.tag}{_attributes(node, edits)}>")
            for child in node.iter():
                element(child, depth + 1)
            lines.append(f"{indent}</{node.tag}>")

    if tree.root is not None:
        element(tree.root, 0)
    return "\n".join(lines) + "\n"


def _inline(node: LexborNode, edits: Edits) -> str:
    if node.tag == "-text":
        return html.escape(re.sub(r"\s+", " ", node.text_content or ""), quote=False)
    if node.tag is None or node.tag.startswith("-"):
        return ""  # comments
    start = f"<{node.tag}{_attributes(node, edits)}>"
    if node.tag in VOID_TAGS:
        return start
    if node.mem_id in edits.text:
        content = html.escape(edits.text[node.mem_id], quote=False)
    else:
        content = "".join(_inline(child, edits) for child in node.iter(include_text=True))
    return f"{start}{content.strip()}</{node.tag}>"


def _attributes(node: LexborNode, edits: Edits) -> str:
    attributes = edits.attributes.get(node.mem_id) or _kept_attributes(node)
    return "".join(f' {name}="{html.escape(value)}"' for name, value in attributes.items())


def main() -> None:
    """Parse the command line and write one synthetic fixture from its raw capture."""
    parser = argparse.ArgumentParser(description="Write a synthetic fixture from a raw capture.")
    parser.add_argument(
        "name", help="fixture name: reads tests/fixtures/raw/NAME.html (or NAME.xml, a map answer)"
    )
    add_options(parser)
    args = parser.parse_args()
    target = write_fixture(args.name, options_from(args))
    print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size // 1024} KB)")


def add_options(parser: argparse.ArgumentParser) -> None:
    """Add the synthesis options shared with `capture_fixture.py`."""
    parser.add_argument("--items", type=int, help="keep only the first N restaurants")
    parser.add_argument("--total", type=int, help="result count to show instead of the page's")
    parser.add_argument("--seed", type=int, default=0, help="seed for the random values")
    parser.add_argument(
        "--name",
        dest="name_format",
        default="Restaurant {n}",
        help="name format, {n} is the position",
    )


def options_from(args: argparse.Namespace) -> Options:
    """Build `Options` from parsed arguments."""
    return Options(items=args.items, total=args.total, seed=args.seed, name=args.name_format)


def write_fixture(name: str, options: Options) -> Path:
    """Synthesize a fixture from its raw capture.

    `tests/fixtures/raw/NAME.xml` (a map answer) gives `tests/fixtures/xml/NAME.xml`;
    `tests/fixtures/raw/NAME.html` gives `tests/fixtures/html/NAME.html`.
    """
    if (RAW / f"{name}.xml").exists():
        target = MAP_FIXTURES / f"{name}.xml"
        target.parent.mkdir(exist_ok=True)
        captured = (RAW / f"{name}.xml").read_text(encoding="utf-8")
        is_list = LexborHTMLParser(captured).css_first(genre_list.ROOT) is not None
        text = (
            synthesize_genre_list(captured, options)
            if is_list
            else synthesize_map(captured, options)
        )
        target.write_text(text, encoding="utf-8")
        return target
    raw = (RAW / f"{name}.html").read_text(encoding="utf-8")
    target = FIXTURES / f"{name}.html"
    target.write_text(synthesize(raw, options), encoding="utf-8")
    return target


if __name__ == "__main__":
    main()
