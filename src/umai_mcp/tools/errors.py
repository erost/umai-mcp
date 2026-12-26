"""Typed error results, shared by every tool (`location-apis` design D3).

An error result's text is a JSON object: an `error` code and the fields that code
defines, with no prose (`exact-location-names` design D7). Technical details go
to the log only.
"""

import json
from collections.abc import Mapping
from enum import StrEnum
from typing import Literal

import structlog
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, WithJsonSchema

from umai_mcp.tabelog.errors import (
    AmbiguousLocationError,
    ChallengeBlockedError,
    GenreAmbiguousError,
    GenreCrawlError,
    GenreNotFoundError,
    GenresLoadingError,
    InvalidPathError,
    InvalidQueryError,
    NetworkError,
    NotFoundError,
    RestaurantNotFoundError,
    TabelogError,
)
from umai_mcp.tabelog.models import Alternative, CrawlProgress, GenreAlternative

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


def one_of(values: type[StrEnum], *, optional: bool = False) -> WithJsonSchema:
    """Publish `values` as the argument's enum, while the tool validates it itself.

    The SDK would answer an argument outside the schema with its own error text;
    validating in the tool gives it an `invalid_query` code instead.
    """
    schema: dict[str, object] = {"type": "string", "enum": [value.value for value in values]}
    return WithJsonSchema({"anyOf": [schema, {"type": "null"}]} if optional else schema)


class AccessFailure(BaseModel):
    """tabelog.com could not be read: nothing to fix in the request."""

    error: Literal["tabelog_unreachable", "tabelog_unavailable", "tabelog_blocked"]


class LocationFailure(BaseModel):
    """The location name means no place, or several: the user has to choose."""

    error: Literal["location_not_found", "location_ambiguous"]
    alternatives: tuple[Alternative, ...]


class RestaurantFailure(BaseModel):
    """tabelog.com has no such restaurant."""

    error: Literal["restaurant_not_found"]


class QueryFailure(BaseModel):
    """An argument is not valid."""

    error: Literal["invalid_query"]
    fields: tuple[str, ...]
    """The tool arguments at fault."""


class GenreNotFoundFailure(BaseModel):
    """The genre is on no list of the complete tree."""

    error: Literal["genre_not_found"]
    use: Literal["list_genres"] = "list_genres"
    """Where the names are."""


class GenreAmbiguousFailure(BaseModel):
    """The genre name is on more than one branch: the model has to choose."""

    error: Literal["genre_ambiguous"]
    alternatives: tuple[GenreAlternative, ...]


class GenresLoadingFailure(BaseModel):
    """The genre may be in a list the crawl has not fetched yet."""

    error: Literal["genres_loading"]
    progress: CrawlProgress


type Failure = (
    AccessFailure
    | GenreAmbiguousFailure
    | GenreNotFoundFailure
    | GenresLoadingFailure
    | LocationFailure
    | QueryFailure
    | RestaurantFailure
)

ACCESS_CODES: tuple[
    tuple[tuple[type[TabelogError], ...], Literal["tabelog_unreachable", "tabelog_blocked"]], ...
] = (
    ((NetworkError,), "tabelog_unreachable"),
    ((ChallengeBlockedError,), "tabelog_blocked"),
)
"""Access errors with their own code; any other is `tabelog_unavailable`."""


def failure_of(error: TabelogError, arguments: Mapping[str, str] | None = None) -> Failure:
    """Return the typed payload for `error`.

    `arguments` maps query fields to the tool's argument names where they differ,
    so `fields` names what the client sent.
    """
    if isinstance(error, AmbiguousLocationError):
        return LocationFailure(error="location_ambiguous", alternatives=error.alternatives)
    if isinstance(error, RestaurantNotFoundError):
        return RestaurantFailure(error="restaurant_not_found")
    if isinstance(error, NotFoundError):
        return LocationFailure(error="location_not_found", alternatives=error.alternatives)
    if isinstance(error, InvalidQueryError | InvalidPathError):
        names = arguments or {}
        fields = error.fields if isinstance(error, InvalidQueryError) else ()
        return QueryFailure(error="invalid_query", fields=tuple(names.get(f, f) for f in fields))
    for types, code in ACCESS_CODES:
        if isinstance(error, types):
            return AccessFailure(error=code)
    # UpstreamError, ParseError, any other
    return _genre_failure(error) or AccessFailure(error="tabelog_unavailable")


def _genre_failure(error: TabelogError) -> Failure | None:
    """Return the payload of a genre error, or `None` for any other."""
    if isinstance(error, GenreNotFoundError):
        return GenreNotFoundFailure(error="genre_not_found")
    if isinstance(error, GenreAmbiguousError):
        return GenreAmbiguousFailure(error="genre_ambiguous", alternatives=error.alternatives)
    if isinstance(error, GenresLoadingError):
        return GenresLoadingFailure(error="genres_loading", progress=error.progress)
    if isinstance(error, GenreCrawlError):
        return AccessFailure(error=error.code)
    return None


def error_text(error: TabelogError, arguments: Mapping[str, str] | None = None) -> str:
    """Return a tool's error text: the payload as JSON, with no prose."""
    return json.dumps(failure_of(error, arguments).model_dump(mode="json"), ensure_ascii=False)


def failure(
    error: TabelogError, event: str, arguments: Mapping[str, str] | None = None
) -> CallToolResult:
    """Return the error result for `error`, and log its technical detail as `event`.

    Returned rather than raised: the SDK prefixes a raised `ToolError` with
    `Error executing tool …`, and the text must be the JSON payload alone.
    """
    payload = failure_of(error, arguments)
    log.warning(event, code=payload.error, error=type(error).__name__, detail=str(error))
    text = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)
