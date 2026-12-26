"""Parse one of the site's category lists (`/xml/list_category1?…`) into its items.

Pure, like the other parsers: the only input is the fetched `Page`. The answer is XML,
read with selectolax's lexbor: an `<items>` root of `<item name="…" optval="…" />`,
whose entry `optval="0"` is the "all" choice and is not a genre.
"""

import re

from pydantic import BaseModel, ConfigDict
from selectolax.lexbor import LexborHTMLParser

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Page
from umai_mcp.tabelog.text import normalize_text

ROOT = "items"
ITEM = "item"
SELECTORS = (ROOT, ITEM)
"""The elements read: `scripts/synthesize_fixture.py` keeps only these in a fixture."""

CODE = re.compile(r"[A-Za-z0-9]+")
"""What a code looks like: it is put in the next list's path, so nothing else is accepted."""

ALL = "0"
"""The `optval` of the "all" entry that every list starts with."""


class ListedGenre(BaseModel):
    """One item of a category list: its NFKC-normalised name and its code."""

    model_config = ConfigDict(frozen=True)

    name: str
    code: str


def parse_genre_list(page: Page) -> tuple[ListedGenre, ...]:
    """Read the items of a category list, without the "all" entry.

    Raises `ParseError` for anything that is not a category list, so a changed answer
    is `tabelog_unavailable` and not an empty list. A list may be empty: a level that has
    no children is a valid answer.
    """
    tree = LexborHTMLParser(page.html)
    if tree.css_first(ROOT) is None:
        raise ParseError(page.path, "not a tabelog.com category list (no items)")
    genres: list[ListedGenre] = []
    for node in tree.css(ITEM):
        code = (node.attributes.get("optval") or "").strip()
        name = normalize_text(node.attributes.get("name") or "")
        if code == ALL:
            continue
        if not name or CODE.fullmatch(code) is None:
            msg = "a category list item has no name or a code of another shape"
            raise ParseError(page.path, msg)
        genres.append(ListedGenre(name=name, code=code))
    return tuple(genres)
