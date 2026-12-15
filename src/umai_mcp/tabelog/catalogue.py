"""The location catalogue: tabelog.com's location tree, learnt at runtime.

Areas, sub-areas and stations are learnt from location pages fetched through
`TabelogClient.fetch_page` and from list pages that searches fetch anyway, and
kept in a `CatalogueStore` (`add-location-catalogue` design D3, D6, D7, D8).
The catalogue is advisory: it never rejects a location it doesn't know.
"""

import heapq
import time
from collections.abc import Callable
from typing import Self

import anyio
import structlog
from pydantic import BaseModel, ConfigDict

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue_store import CatalogueStore, StoredLocation
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError, NotFoundError
from umai_mcp.tabelog.models import (
    Location,
    LocationKind,
    Place,
    Prefecture,
    SearchQuery,
    SearchResults,
)
from umai_mcp.tabelog.parsers.location_page import ChildLink, kind_of, parse_location_page
from umai_mcp.tabelog.text import normalize_text

STATION_SUFFIX = "駅"
NAME_SEPARATORS = ("・", "～", "~", "/")
MAX_MATCHES = 10
LEVEL = {
    LocationKind.PREFECTURE: 0,
    LocationKind.AREA: 1,
    LocationKind.SUB_AREA: 2,
    LocationKind.STATION: 3,
}

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


class Resolution(BaseModel):
    """The locations a name resolved to, best first."""

    model_config = ConfigDict(frozen=True)

    name: str
    """The name as resolved, NFKC-normalised."""
    matches: tuple[Location, ...]
    incomplete: bool
    """No exact match, and the fetch budget ran out before every branch was searched."""
    fetched: int
    """Location pages fetched from tabelog.com for this lookup."""


class LocationCatalogue:
    """Learns, keeps and looks up locations below the 47 prefectures."""

    def __init__(
        self,
        client: TabelogClient,
        store: CatalogueStore,
        *,
        max_age: float,
        fetch_budget: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Use `client` to fetch location pages and `store` to keep what they say."""
        self._client = client
        self._store = store
        self._max_age = max_age
        self._fetch_budget = fetch_budget
        self._clock = clock
        self._lock = anyio.Lock()

    @classmethod
    def from_settings(
        cls, client: TabelogClient, store: CatalogueStore, settings: Settings
    ) -> Self:
        """Build a catalogue with the maximum age and fetch budget from `settings`."""
        return cls(
            client,
            store,
            max_age=settings.catalogue_max_age,
            fetch_budget=settings.catalogue_fetch_budget,
        )

    # --- browsing ----------------------------------------------------------------

    async def children(self, prefecture: Prefecture, parent: str | None = None) -> list[Location]:
        """List the locations directly under `parent` (the prefecture's areas when `None`).

        Fetches the parent's page when its listing is missing or older than the
        maximum age. Raises `NotFoundError` for a parent the site doesn't have,
        or a sub-area whose area isn't known yet, and passes access errors through.
        """
        key = parent or prefecture.value
        if parent is not None:
            self._check_parent(prefecture, parent)
        if parent is None or kind_of(parent) is not LocationKind.STATION:
            await self._list(prefecture, key)
        return [self._location(stored) for stored in self._store.children(key)]

    def locate(self, prefecture: Prefecture, code: str) -> Location | None:
        """Return a known location with its whole parent chain."""
        stored = self._store.get(code)
        if stored is None or stored.prefecture is not prefecture:
            return None
        return self._location(stored)

    # --- name resolution ---------------------------------------------------------

    async def resolve(
        self, prefecture: Prefecture, name: str, kind: LocationKind | None = None
    ) -> Resolution:
        """Resolve a Japanese name to locations in `prefecture`, best match first.

        Known names cost nothing. Otherwise location pages are fetched, the most
        promising branches first, until an exact match or the fetch budget runs
        out; then the closest matches found are returned, marked incomplete.
        """
        query = normalize_text(name)
        if not query:
            description = f"name={name!r}"
            raise InvalidQueryError(description, "a location name is required")
        matches, exact = self._matches(prefecture, query, kind)
        if exact:
            return Resolution(name=query, matches=matches, incomplete=False, fetched=0)
        stem = _stem(query)
        frontier: list[tuple[int, int, int, str]] = [(0, 0, 0, prefecture.value)]
        order = 0
        fetched = 0
        while frontier:
            _, depth, _, parent = heapq.heappop(frontier)
            if not self._fresh(self._store.listed_at(parent)):
                if fetched >= self._fetch_budget:
                    return Resolution(name=query, matches=matches, incomplete=True, fetched=fetched)
                fetched += 1
            try:
                await self._list(prefecture, parent)
            except NotFoundError:
                continue  # evicted; other branches may still hold the name
            matches, exact = self._matches(prefecture, query, kind)
            if exact:
                return Resolution(name=query, matches=matches, incomplete=False, fetched=fetched)
            for child in self._store.children(parent):
                if child.kind is LocationKind.STATION:
                    continue
                order += 1
                relevance = 0 if _overlaps(child.name, stem) else 1
                heapq.heappush(frontier, (relevance, depth + 1, order, child.code))
        return Resolution(name=query, matches=matches, incomplete=False, fetched=fetched)

    def _matches(
        self, prefecture: Prefecture, query: str, kind: LocationKind | None
    ) -> tuple[tuple[Location, ...], bool]:
        """Rank known locations against `query`; also say whether the best is exact.

        Exact means the name, or the name without 駅, equals the query or its stem;
        for a query ending in 駅 an exact match must also be a station.
        """
        prefer_station = query.endswith(STATION_SUFFIX)
        forms = {query, _stem(query)}
        ranked: list[tuple[int, int, int, int, StoredLocation]] = []
        for index, stored in enumerate(self._store.in_prefecture(prefecture)):
            if stored.name is None or (kind is not None and stored.kind is not kind):
                continue
            tier = _tier(stored.name, forms)
            if tier is None:
                continue
            level = LEVEL[stored.kind]
            preference = -level if prefer_station else level
            ranked.append((tier, preference, stored.position, index, stored))
        ranked.sort(key=lambda entry: entry[:4])
        exact = bool(ranked) and ranked[0][0] == 0
        if exact and prefer_station:
            exact = ranked[0][4].kind is LocationKind.STATION
        return tuple(self._location(entry[4]) for entry in ranked[:MAX_MATCHES]), exact

    # --- searches ----------------------------------------------------------------

    def check(self, query: SearchQuery, path: str) -> None:
        """Reject, without a request, a pair a recently confirmed entry contradicts.

        Raises `NotFoundError` naming `path`. Unknown and stale entries pass.
        """
        parent = query.prefecture.value
        for _, code in query.location_codes():
            stored = self._store.get(code)
            if stored is not None and self._fresh(stored.confirmed_at) and stored.parent != parent:
                known = stored.parent
                msg = f"{code} is in {known}, not in {parent}, according to tabelog.com"
                raise NotFoundError(path, msg)
            parent = code

    def confirm(self, query: SearchQuery, results: SearchResults) -> None:
        """Record every requested location as confirmed now, named from the page."""
        now = self._clock()
        names = _names(results.location)
        parent = query.prefecture.value
        for kind, code in query.location_codes():
            stored = self._store.get(code)
            self._store.upsert(
                StoredLocation(
                    code=code,
                    kind=kind,
                    prefecture=query.prefecture,
                    parent=parent,
                    name=names.get(code),
                    position=stored.position if stored is not None else 0,
                    confirmed_at=now,
                )
            )
            parent = code

    def evict(self, query: SearchQuery) -> None:
        """Remove the deepest requested location, and what is under it."""
        codes = query.location_codes()
        if codes:
            self._evict(codes[-1][1])

    # --- internals ---------------------------------------------------------------

    def _fresh(self, at: float | None) -> bool:
        return at is not None and self._clock() - at < self._max_age

    def _check_parent(self, prefecture: Prefecture, parent: str) -> None:
        """Allow known locations of `prefecture`, and unknown areas (fetchable by code)."""
        stored = self._store.get(parent)
        if stored is not None:
            if stored.prefecture is not prefecture:
                raise NotFoundError(parent, f"this location is not in {prefecture}")
            return
        if kind_of(parent) is LocationKind.AREA and parent[1:3] == prefecture.code:
            return
        msg = f"unknown location in {prefecture}: list its parent first, or look it up by name"
        raise NotFoundError(parent, msg)

    async def _list(self, prefecture: Prefecture, parent: str) -> None:
        """Make sure `parent`'s children are listed, fetching its page if needed."""
        if self._fresh(self._store.listed_at(parent)):
            return
        async with self._lock:
            if self._fresh(self._store.listed_at(parent)):
                return  # listed while this task waited
            path = self._page_path(prefecture, parent)
            try:
                page = await self._client.fetch_page(path)
                result = parse_location_page(page)
            except NotFoundError:
                if parent != prefecture.value:
                    self._evict(parent)
                raise
            self._record(prefecture, parent, result.location, result.children)

    def _record(
        self,
        prefecture: Prefecture,
        parent: str,
        location: Location,
        children: tuple[ChildLink, ...],
    ) -> None:
        now = self._clock()
        self._confirm_chain(location, now)
        listed: set[str] = set()
        for position, child in enumerate(children):
            listed.add(child.code)
            self._store.upsert(
                StoredLocation(
                    code=child.code,
                    kind=child.kind,
                    prefecture=prefecture,
                    parent=parent,
                    name=child.name,
                    position=position,
                    confirmed_at=now,
                )
            )
        for stored in self._store.children(parent):
            if stored.code not in listed:
                self._evict(stored.code)
        self._store.set_listed(parent, now)
        log.info("catalogue.listed", parent=parent, children=len(listed))

    def _confirm_chain(self, location: Location, now: float) -> None:
        """Record the page's own location and its parents, as its breadcrumb names them."""
        parent = location.prefecture.value
        for kind, place in (
            (LocationKind.AREA, location.area),
            (LocationKind.SUB_AREA, location.sub_area),
            (LocationKind.STATION, location.station),
        ):
            if place is None:
                continue
            stored = self._store.get(place.code)
            self._store.upsert(
                StoredLocation(
                    code=place.code,
                    kind=kind,
                    prefecture=location.prefecture,
                    parent=parent,
                    name=place.name,
                    position=stored.position if stored is not None else 0,
                    confirmed_at=now,
                )
            )
            parent = place.code

    def _evict(self, code: str) -> None:
        removed = self._store.delete(code)
        log.info("catalogue.evicted", code=code, removed=len(removed))

    def _page_path(self, prefecture: Prefecture, parent: str) -> str:
        location = self.locate(prefecture, parent)
        codes = [] if location is None else _codes(location)
        if location is None and parent != prefecture.value:
            codes = [parent]  # an unknown area: its page path needs only its code
        return "/" + "/".join([prefecture.value, *codes]) + "/"

    def _location(self, stored: StoredLocation) -> Location:
        chain: list[StoredLocation] = [stored]
        while (above := self._store.get(chain[-1].parent)) is not None and len(chain) < len(LEVEL):
            chain.append(above)
        levels = {entry.kind.value: Place(code=entry.code, name=entry.name) for entry in chain}
        return Location(prefecture=stored.prefecture, **levels)


def _codes(location: Location) -> list[str]:
    return [place.code for place in (location.area, location.sub_area, location.station) if place]


def _names(location: Location | None) -> dict[str, str]:
    if location is None:
        return {}
    places = (location.area, location.sub_area, location.station)
    return {place.code: place.name for place in places if place is not None and place.name}


def _stem(query: str) -> str:
    """`上野駅` -> `上野`; other names are their own stem."""
    if query.endswith(STATION_SUFFIX) and len(query) > len(STATION_SUFFIX):
        return query.removesuffix(STATION_SUFFIX)
    return query


def _tier(name: str, forms: set[str]) -> int | None:
    """0 for an exact match, 1 for a prefix, 2 for a substring, `None` for no match."""
    if name in forms or _stem(name) in forms:
        return 0
    if any(name.startswith(form) for form in forms):
        return 1
    if any(form in name for form in forms):
        return 2
    return None


def _overlaps(name: str | None, stem: str) -> bool:
    """Whether one of the name's `・`-separated parts overlaps the query's stem."""
    if not name:
        return False
    parts = [name]
    for separator in NAME_SEPARATORS:
        parts = [piece for part in parts for piece in part.split(separator)]
    return any(part and (part in stem or stem in part) for part in parts)
