"""Exact name resolution through tabelog.com's suggestions (`exact-location-names` D2-D5).

A name means one place only when exactly one suggested place matches it: no
ranking, no partial match, no broader place. Suggestions come from
`/web-api/v1/search-suggestions/area`, and a place's path from the search
form's redirect, both through `TabelogClient`; both are cached in the
catalogue store.
"""

import re
import time
from collections.abc import Callable
from typing import Self
from urllib.parse import urlencode

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue_store import CatalogueStore, SuggestedPlace
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import AmbiguousLocationError, NotFoundError, ParseError
from umai_mcp.tabelog.models import Alternative, LocationInput, LocationKind, Prefecture
from umai_mcp.tabelog.paths import parse_location_path
from umai_mcp.tabelog.text import normalize_text

SUGGEST_PATH = "/web-api/v1/search-suggestions/area"
REDIRECT_PATH = "/rst/rstsearch/"
MAX_REDIRECTS = 3
"""Most redirects one lookup reads; more matches are ambiguous without any (design D4)."""

TYPE_KINDS = {
    "Prefecture": LocationKind.PREFECTURE,
    "Area1": LocationKind.AREA,
    "Area2": LocationKind.SUB_AREA,
    "AddressMaster": LocationKind.CITY,
    "Town": LocationKind.TOWN,
    "RailroadStation": LocationKind.STATION,
}
"""Suggestion types and the kinds they map to; any other type is ignored (design D3)."""

QUALIFIED = re.compile(r"^(?P<base>.+?) ?\((?P<qualifier>[^()]+)\)$")
"""A normalised name with a trailing qualifier: `本町(東京都 中野区)`, `浅草駅(つくばEXP)`."""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


class Resolved(BaseModel):
    """The one place a name means."""

    model_config = ConfigDict(frozen=True)

    path: str
    """Its location path, e.g. `/tokyo/C13114/C36655/`."""
    kind: LocationKind
    name: str
    """tabelog.com's spelling of it."""


class Ambiguous(BaseModel):
    """Several places match the name: the user has to choose."""

    model_config = ConfigDict(frozen=True)

    alternatives: tuple[Alternative, ...]


class NotFound(BaseModel):
    """No place matches the name; the other suggestions, possibly none, are alternatives."""

    model_config = ConfigDict(frozen=True)

    alternatives: tuple[Alternative, ...]


type Resolution = Resolved | Ambiguous | NotFound


class _Suggestion(BaseModel):
    name: str
    type: str
    type_id: str | int = Field(alias="typeId")


class _Answer(BaseModel):
    suggest_result: list[_Suggestion] = Field(alias="suggestResult")


def split_qualifier(name: str) -> tuple[str, str | None]:
    """Split a normalised name into its base and its trailing qualifier, if any."""
    match = QUALIFIED.match(name)
    return (name, None) if match is None else (match["base"], match["qualifier"])


def names_another_prefecture(place: SuggestedPlace, prefecture: Prefecture) -> bool:
    """Whether the place's qualifier names a prefecture other than `prefecture`."""
    qualifier = split_qualifier(normalize_text(place.name))[1]
    if qualifier is None:
        return False
    return any(other.ja_name in qualifier for other in Prefecture if other is not prefecture)


def kind_of(place: SuggestedPlace) -> LocationKind:
    """Return the kind of a stored place; only known types are ever stored."""
    return TYPE_KINDS[place.type]


class LocationResolver:
    """Resolves Japanese place names exactly, within a prefecture."""

    def __init__(
        self,
        client: TabelogClient,
        store: CatalogueStore,
        *,
        max_age: float,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Fetch through `client`, and cache in `store` for `max_age` seconds."""
        self._client = client
        self._store = store
        self._max_age = max_age
        self._clock = clock

    @classmethod
    def from_settings(
        cls, client: TabelogClient, store: CatalogueStore, settings: Settings
    ) -> Self:
        """Build a resolver whose cache ages like the catalogue."""
        return cls(client, store, max_age=settings.catalogue_max_age)

    async def resolve(
        self, prefecture: Prefecture, name: str, kind: LocationKind | None = None
    ) -> Resolution:
        """Return the one place `name` means in `prefecture`, or why there is none.

        Sends at most one suggestion request and `MAX_REDIRECTS` redirects; none
        while the cache is fresh. Access errors from the client pass through.
        """
        query = normalize_text(name)
        places, suggested = self._cached(query)
        if places is None:
            places, suggested = await self._suggest(query), True
        result = await self._match(prefecture, query, kind, places)
        if isinstance(result, NotFound) and not suggested:
            # Only places learnt under other names were known: ask tabelog.com itself.
            result = await self._match(prefecture, query, kind, await self._suggest(query))
        log.info(
            "resolver.resolved",
            prefecture=prefecture.value,
            name=query,
            kind=kind.value if kind is not None else None,
            outcome=type(result).__name__,
        )
        return result

    async def place(
        self, prefecture: Prefecture, name: str, kind: LocationKind | None = None
    ) -> tuple[LocationInput, Resolved]:
        """Return the codes of the one place `name` means, and how it resolved.

        Raises `AmbiguousLocationError` or `NotFoundError`, with the alternatives,
        when the name means several places or none: the same errors for every
        tool that takes a name.
        """
        description = f"name={name!r}"
        match await self.resolve(prefecture, name, kind):
            case Resolved() as resolved:
                return parse_location_path(prefecture, resolved.path), resolved
            case Ambiguous(alternatives=alternatives):
                message = f"{name} matches several places in {prefecture}"
                raise AmbiguousLocationError(description, message, alternatives)
            case NotFound(alternatives=alternatives):
                message = f"no place in {prefecture} is named {name}"
                raise NotFoundError(description, message, alternatives)

    # --- candidates -----------------------------------------------------------

    def _cached(self, query: str) -> tuple[list[SuggestedPlace] | None, bool]:
        """Return fresh cached candidates, and whether they are the query's own suggestions."""
        # A qualified name asks for its base name, so its suggestions are stored under the base.
        stored = self._store.suggestions(split_qualifier(query)[0])
        if stored is not None and self._fresh(stored[1]):
            return stored[0], True
        named = [p for p in self._store.places_named(query) if self._fresh(p.learnt_at)]
        return (named, False) if named else (None, False)

    async def _suggest(self, query: str) -> list[SuggestedPlace]:
        """Fetch and store tabelog.com's suggestions for `query`.

        A qualified name (`本町(東京都 中野区)`) gets no suggestions, so its base
        name (`本町`) is asked for instead, and matched on the full name.
        """
        text = split_qualifier(query)[0]
        path = f"{SUGGEST_PATH}?{urlencode({'area': text})}"
        data = await self._client.fetch_json(path)
        try:
            answer = _Answer.model_validate(data)
        except ValidationError as error:
            raise ParseError(path, "unexpected location suggestions") from error
        places = [
            SuggestedPlace(type=entry.type, id=str(entry.type_id), name=entry.name)
            for entry in answer.suggest_result
            if entry.type in TYPE_KINDS
        ]
        now = self._clock()
        self._store.set_suggestions(text, places, at=now)
        stored = self._store.suggestions(text)
        self._store.prune_suggestions(now - self._max_age)
        return stored[0] if stored is not None else []

    # --- matching -------------------------------------------------------------

    async def _match(
        self,
        prefecture: Prefecture,
        query: str,
        kind: LocationKind | None,
        places: list[SuggestedPlace],
    ) -> Resolution:
        kept = [p for p in places if not names_another_prefecture(p, prefecture)]
        matches = [p for p in kept if _named(p, query) and (kind is None or kind_of(p) is kind)]
        if not matches:
            return NotFound(alternatives=_alternatives(kept))
        if len(matches) > MAX_REDIRECTS:
            return Ambiguous(alternatives=_alternatives(matches))
        paths = {(p.type, p.id): await self._path(p) for p in matches}
        inside = [p for p in matches if _in(paths[p.type, p.id], prefecture)]
        if len(inside) == 1:
            [place] = inside
            return Resolved(path=paths[place.type, place.id], kind=kind_of(place), name=place.name)
        if inside:
            return Ambiguous(alternatives=_alternatives(inside))
        outside = {key for key, path in paths.items() if not _in(path, prefecture)}
        rest = [p for p in kept if (p.type, p.id) not in outside]
        return NotFound(alternatives=_alternatives(rest))

    async def _path(self, place: SuggestedPlace) -> str:
        """Return where the place's search-form redirect leads, from the cache if fresh."""
        if place.path is not None and self._fresh(place.learnt_at):
            return place.path
        query = urlencode({"sa": place.name, "area_id": place.id, "area_datatype": place.type})
        path = await self._client.read_redirect(f"{REDIRECT_PATH}?{query}")
        self._store.set_path(place, path, at=self._clock())
        return path

    def _fresh(self, at: float) -> bool:
        return self._clock() - at < self._max_age


def _named(place: SuggestedPlace, query: str) -> bool:
    """Whether the place's full name, or its name without the qualifier, is `query`."""
    full = normalize_text(place.name)
    return query in {full, split_qualifier(full)[0]}


def _in(path: str, prefecture: Prefecture) -> bool:
    return path.startswith(f"/{prefecture.value}/")


def _alternatives(places: list[SuggestedPlace]) -> tuple[Alternative, ...]:
    return tuple(Alternative(name=p.name, kind=kind_of(p)) for p in places)
