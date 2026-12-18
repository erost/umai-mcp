"""The location catalogue: tabelog.com's location tree, learnt at runtime.

Areas, sub-areas and stations are learnt from tabelog.com's JSON location lists
(fetched through `TabelogClient.fetch_json` when a client browses a level), from
the paths names resolve to, and from list pages that searches fetch anyway; and
kept in a `CatalogueStore` (`location-apis` design D1). The catalogue is
advisory: it never rejects a location it doesn't know.
"""

import time
from collections.abc import Callable
from typing import Self

import anyio
import structlog

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue_store import CatalogueStore, StoredLocation
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import NotFoundError
from umai_mcp.tabelog.locations_api import ListedLocation, list_request
from umai_mcp.tabelog.models import (
    Location,
    LocationKind,
    Place,
    Prefecture,
    SearchQuery,
    SearchResults,
)
from umai_mcp.tabelog.paths import kind_of

DEPTH = 3
"""Levels below a prefecture: area, sub-area, station."""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


class LocationCatalogue:
    """Learns, keeps and lists locations below the 47 prefectures."""

    def __init__(
        self,
        client: TabelogClient,
        store: CatalogueStore,
        *,
        max_age: float,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Use `client` to fetch location lists and `store` to keep what they say."""
        self._client = client
        self._store = store
        self._max_age = max_age
        self._clock = clock
        self._lock = anyio.Lock()

    @classmethod
    def from_settings(
        cls, client: TabelogClient, store: CatalogueStore, settings: Settings
    ) -> Self:
        """Build a catalogue with the maximum age from `settings`."""
        return cls(client, store, max_age=settings.catalogue_max_age)

    # --- browsing ----------------------------------------------------------------

    async def children(self, prefecture: Prefecture, parent: str | None = None) -> list[Location]:
        """List the locations directly under `parent` (the prefecture's areas when `None`).

        Fetches the parent's location list when it is missing or older than the
        maximum age; a station has none. Raises `NotFoundError` for a parent the
        catalogue doesn't know in `prefecture` (an area is looked for in the
        prefecture's list first), and passes access errors through.
        """
        if parent is not None:
            await self._check_parent(prefecture, parent)
        await self._list(prefecture, parent)
        key = parent or prefecture.value
        return [self._location(stored) for stored in self._store.children(key)]

    def locate(self, prefecture: Prefecture, code: str) -> Location | None:
        """Return a known location with its whole parent chain."""
        stored = self._store.get(code)
        if stored is None or stored.prefecture is not prefecture:
            return None
        return self._location(stored)

    def learn(self, location: Location) -> Location:
        """Record a resolved location's area-tree chain, and name it from the catalogue.

        The chain comes from the path tabelog.com redirected to, so it is the
        site's own. Known names are kept where `location` has none. A city or a
        town is not part of the area tree: it is returned as is.
        """
        chain = _chain(location)
        if not chain:
            return location
        self._confirm(location.prefecture, chain)
        known = self.locate(location.prefecture, chain[-1][1])
        return location if known is None else known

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
        names = _names(results.location)
        self._confirm(
            query.prefecture,
            [(kind, code, names.get(code)) for kind, code in query.location_codes()],
        )

    def evict(self, query: SearchQuery) -> None:
        """Remove the deepest requested location, and what is under it."""
        codes = query.location_codes()
        if codes:
            self._evict(codes[-1][1])

    # --- internals ---------------------------------------------------------------

    def _fresh(self, at: float | None) -> bool:
        return at is not None and self._clock() - at < self._max_age

    async def _check_parent(self, prefecture: Prefecture, parent: str) -> None:
        """Allow known locations of `prefecture`; look unknown ones up where they'd be listed.

        An unknown area is looked for in the prefecture's list, and an unknown
        sub-area in the list of the area its code starts with (`A131101` in
        `A1311`); a sub-area filed elsewhere needs its area listed first.
        """
        stored = self._store.get(parent)
        if stored is None and parent[1:3] == prefecture.code:
            match kind_of(parent):
                case LocationKind.AREA:
                    await self._list(prefecture, None)
                case LocationKind.SUB_AREA:
                    area = parent[: len("A0000")]
                    await self._list(prefecture, None)
                    if self._store.get(area) is not None:
                        await self._list(prefecture, area)
                case _:
                    pass
            stored = self._store.get(parent)
        if stored is None:
            msg = f"unknown location in {prefecture}: list its parent first, or look it up by name"
            raise NotFoundError(parent, msg)
        if stored.prefecture is not prefecture:
            raise NotFoundError(parent, f"this location is not in {prefecture}")

    async def _list(self, prefecture: Prefecture, parent: str | None) -> None:
        """Make sure `parent`'s children are listed, fetching its location list if needed."""
        request = list_request(prefecture, parent)
        key = parent or prefecture.value
        if request is None or self._fresh(self._store.listed_at(key)):
            return
        async with self._lock:
            if self._fresh(self._store.listed_at(key)):
                return  # listed while this task waited
            path, read = request
            listed = read(path, await self._client.fetch_json(path))
            self._record(prefecture, key, listed)

    def _record(
        self, prefecture: Prefecture, parent: str, children: tuple[ListedLocation, ...]
    ) -> None:
        now = self._clock()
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

    def _confirm(
        self, prefecture: Prefecture, chain: list[tuple[LocationKind, str, str | None]]
    ) -> None:
        """Record a top-down chain as confirmed now, keeping known names and positions."""
        now = self._clock()
        parent = prefecture.value
        for kind, code, name in chain:
            stored = self._store.get(code)
            self._store.upsert(
                StoredLocation(
                    code=code,
                    kind=kind,
                    prefecture=prefecture,
                    parent=parent,
                    name=name or (stored.name if stored is not None else None),
                    position=stored.position if stored is not None else 0,
                    confirmed_at=now,
                )
            )
            parent = code

    def _evict(self, code: str) -> None:
        removed = self._store.delete(code)
        log.info("catalogue.evicted", code=code, removed=len(removed))

    def _location(self, stored: StoredLocation) -> Location:
        chain: list[StoredLocation] = [stored]
        while (above := self._store.get(chain[-1].parent)) is not None and len(chain) < DEPTH:
            chain.append(above)
        levels = {entry.kind.value: Place(code=entry.code, name=entry.name) for entry in chain}
        return Location(prefecture=stored.prefecture, **levels)


def _chain(location: Location) -> list[tuple[LocationKind, str, str | None]]:
    levels = (
        (LocationKind.AREA, location.area),
        (LocationKind.SUB_AREA, location.sub_area),
        (LocationKind.STATION, location.station),
    )
    return [(kind, place.code, place.name) for kind, place in levels if place is not None]


def _names(location: Location | None) -> dict[str, str]:
    if location is None:
        return {}
    places = (location.area, location.sub_area, location.station)
    return {place.code: place.name for place in places if place is not None and place.name}
