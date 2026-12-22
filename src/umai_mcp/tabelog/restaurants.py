"""One restaurant by id: its page, what is kept of it, and the reply (`restaurant-details`).

The page path comes from a search result, a URL, or tabelog.com's own redirect
for the id (design D1-D2). What a call learns is kept in memory only (design D3).
"""

import re
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, model_validator

from umai_mcp.config import Settings
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidQueryError,
    NotFoundError,
    ParseError,
    RestaurantNotFoundError,
)
from umai_mcp.tabelog.models import (
    Prefecture,
    RestaurantDetails,
    RestaurantPage,
    RestaurantSummary,
    SearchStatus,
)
from umai_mcp.tabelog.parsers.restaurant_page import parse_restaurant_page

MEMORY_LIMIT = 1000
"""Most restaurants kept, in each of the two maps; the oldest go first (design D3)."""

LOOKUP_PREFECTURE = "tokyo"
"""Any prefecture's slug makes tabelog.com redirect a bare id to its page (checked 2026-12-18)."""

SITE = "tabelog.com"
ID = re.compile(r"\d{6,10}")
PAGE_PATH = re.compile(
    r"/(?P<prefecture>[a-z]+)/(?P<area>A\d{4})/(?P<sub_area>A\d{6})/(?P<id>\d{6,10})/?"
)
"""A restaurant page's path, e.g. `/tokyo/A1303/A130302/13000001/`."""


@dataclass(frozen=True)
class RestaurantRef:
    """The restaurant a call asked for: its id, and its page path when the value gave one."""

    id: str
    path: str | None = None


def parse_restaurant(value: str) -> RestaurantRef:
    """Read a restaurant id or the URL of its page; raise `InvalidQueryError` for anything else.

    The path is rebuilt from the parsed parts, never taken from `value`, so only
    a path this module built reaches the client (design D1).
    """
    text = value.strip()
    if ID.fullmatch(text):
        return RestaurantRef(id=text)
    url = urlsplit(text)
    if url.scheme == "https" and url.netloc == SITE and (path := page_path(url.path)) is not None:
        return RestaurantRef(id=path.rstrip("/").rsplit("/", 1)[1], path=path)
    msg = "not a restaurant id or the URL of a restaurant page"
    raise InvalidQueryError(text, msg, fields=("restaurant",))


def page_path(path: str) -> str | None:
    """Return the canonical page path for a restaurant path, or `None` if it is not one."""
    match = PAGE_PATH.fullmatch(path)
    if match is None or match["prefecture"] not in Prefecture:
        return None
    return f"/{match['prefecture']}/{match['area']}/{match['sub_area']}/{match['id']}/"


async def lookup_path(client: TabelogClient, restaurant_id: str) -> str:
    """Return the page path of an id no search showed, from tabelog.com's redirect (design D2).

    Raises `RestaurantNotFoundError` for an id tabelog.com does not know, and
    `ParseError` when the redirect does not lead to that restaurant's page.
    """
    detail = f"/{LOOKUP_PREFECTURE}/rstdtl/{restaurant_id}/"
    try:
        target = await client.read_redirect(detail)
    except NotFoundError as error:
        msg = "no restaurant has this id"
        raise RestaurantNotFoundError(detail, msg) from error
    path = page_path(target)
    if path is None or not path.endswith(f"/{restaurant_id}/"):
        msg = "the detail address does not lead to a restaurant page"
        raise ParseError(detail, msg)
    return path


class RestaurantReply(BaseModel):
    """The reply of `get_restaurant_details`: complete with details, or partial with a summary."""

    model_config = ConfigDict(frozen=True)

    status: SearchStatus
    """`complete` when the page was read, `partial` when only the search summary is known."""
    id: str
    url: str
    name: str
    summary: RestaurantSummary | None = None
    """The summary of a recent search that listed the restaurant."""
    details: RestaurantDetails | None = None
    """What the page's table shows; only when `status` is `complete`."""

    @model_validator(mode="after")
    def _status_follows_what_is_known(self) -> Self:
        if (self.status is SearchStatus.COMPLETE) is (self.details is None):
            msg = f"status {self.status} contradicts the details"
            raise ValueError(msg)
        if self.status is SearchStatus.PARTIAL and self.summary is None:
            msg = "a partial reply has the search summary"
            raise ValueError(msg)
        return self


@dataclass(frozen=True)
class KnownPage:
    """A restaurant page that was read: where it is, and what it showed."""

    path: str
    page: RestaurantPage


@dataclass(frozen=True)
class _Entry[T]:
    value: T
    at: float


class _Store[T]:
    """Entries by id, each expiring after `ttl`, the oldest dropped past `limit`."""

    def __init__(self, ttl: float, clock: Callable[[], float], limit: int) -> None:
        self._ttl = ttl
        self._clock = clock
        self._limit = limit
        self._entries: OrderedDict[str, _Entry[T]] = OrderedDict()

    def get(self, key: str) -> T | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if self._clock() - entry.at >= self._ttl:
            del self._entries[key]
            return None
        return entry.value

    def put(self, key: str, value: T) -> None:
        if self._ttl <= 0:
            return
        self._entries.pop(key, None)
        self._entries[key] = _Entry(value, self._clock())
        while len(self._entries) > self._limit:
            self._entries.popitem(last=False)


class RestaurantMemory:
    """Restaurant summaries listed by searches and pages read by calls, kept in memory only.

    A time to live of `0` keeps nothing. Nothing is written to disk (design D3).
    """

    def __init__(
        self,
        ttl: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        limit: int = MEMORY_LIMIT,
    ) -> None:
        """Keep entries for `ttl` seconds by `clock`, at most `limit` of each kind."""
        self._summaries = _Store[RestaurantSummary](ttl, clock, limit)
        self._pages = _Store[KnownPage](ttl, clock, limit)

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """Build the memory with the configured time to live."""
        return cls(settings.restaurant_cache_ttl)

    def remember(self, summaries: Iterable[RestaurantSummary]) -> None:
        """Keep the restaurants a search listed, replacing older summaries of the same ones."""
        for summary in summaries:
            self._summaries.put(summary.id, summary)

    def summary(self, restaurant_id: str) -> RestaurantSummary | None:
        """Return the summary a recent search listed for the restaurant."""
        return self._summaries.get(restaurant_id)

    def keep(self, restaurant_id: str, known: KnownPage) -> None:
        """Keep a page that was read."""
        self._pages.put(restaurant_id, known)

    def page(self, restaurant_id: str) -> KnownPage | None:
        """Return the page that was read for the restaurant, if it is still kept."""
        return self._pages.get(restaurant_id)


async def get_restaurant(
    client: TabelogClient, memory: RestaurantMemory, ref: RestaurantRef
) -> RestaurantReply:
    """Answer for one restaurant: its details, or the summary of a search when its page is blocked.

    The order is design D4: a page already read, then the page itself at the path a
    URL, a search or the id's redirect gives. A blocked page is a `partial` reply
    when a search listed the restaurant, and the error otherwise. A page tabelog.com
    does not have is `RestaurantNotFoundError` even if a search listed it.
    """
    summary = memory.summary(ref.id)
    if (known := memory.page(ref.id)) is not None:
        return _complete(ref.id, known, summary)
    path = ref.path or (summary_path(summary) if summary else None)
    path = path or await lookup_path(client, ref.id)
    try:
        page = parse_restaurant_page(await client.fetch_page(path))
    except ChallengeBlockedError:
        if summary is None:
            raise
        return RestaurantReply(
            status=SearchStatus.PARTIAL,
            id=ref.id,
            url=summary.url,
            name=summary.name,
            summary=summary,
        )
    except NotFoundError as error:
        msg = "no restaurant page at this address"
        raise RestaurantNotFoundError(path, msg) from error
    known = KnownPage(path=path, page=page)
    memory.keep(ref.id, known)
    return _complete(ref.id, known, summary)


def summary_path(summary: RestaurantSummary) -> str | None:
    """Return the page path of a listed restaurant, from its link."""
    return page_path(urlsplit(summary.url).path)


def _complete(
    restaurant_id: str, known: KnownPage, summary: RestaurantSummary | None = None
) -> RestaurantReply:
    return RestaurantReply(
        status=SearchStatus.COMPLETE,
        id=restaurant_id,
        url=f"https://{SITE}{known.path}",
        name=known.page.name,
        summary=summary,
        details=known.page.details,
    )
