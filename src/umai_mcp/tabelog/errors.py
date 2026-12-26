"""Errors for anything that stops a Tabelog lookup.

Every failure of `TabelogClient.fetch_page`, of building a search and of
reading a fetched page is one of these, so tool adapters can turn them into
clear messages for the user with a single `except TabelogError`.
"""

from typing import Literal

from umai_mcp.tabelog.models import Alternative, CrawlProgress, GenreAlternative


class TabelogError(Exception):
    """A Tabelog lookup failed. `path` names the page, or describes the query."""

    def __init__(self, path: str, message: str) -> None:
        """Remember the requested path and the message, and join them."""
        self.path = path
        self.message = message
        """What went wrong, without the path."""
        super().__init__(f"{message}: {path}")


class InvalidPathError(TabelogError):
    """The path is not one this server may fetch (locale prefix, robots.txt, not a path)."""


type ChallengeCause = Literal["solver_off", "solver_failed", "still_challenged"]
"""Why a challenge could not be solved: no solver, the solver failed, or it was challenged again."""


class ChallengeBlockedError(TabelogError):
    """Cloudflare answered with a bot challenge that could not be solved."""

    def __init__(self, path: str, message: str, cause: ChallengeCause) -> None:
        """Remember why the challenge could not be solved."""
        self.cause: ChallengeCause = cause
        super().__init__(path, message)


class NotFoundError(TabelogError):
    """Tabelog has no page at this path (404), or no place matches a name."""

    def __init__(self, path: str, message: str, alternatives: tuple[Alternative, ...] = ()) -> None:
        """Remember the places the user may have meant, for a name; none for a path."""
        self.alternatives = alternatives
        super().__init__(path, message)


class RestaurantNotFoundError(TabelogError):
    """tabelog.com has no restaurant with this id, or its page is gone."""


class AmbiguousLocationError(TabelogError):
    """Several places match a location name. `path` describes the name."""

    def __init__(self, path: str, message: str, alternatives: tuple[Alternative, ...]) -> None:
        """Remember the places the name matches, for the user to choose from."""
        self.alternatives = alternatives
        super().__init__(path, message)


class UpstreamError(TabelogError):
    """Tabelog answered with an unexpected status (429, 5xx, ...)."""

    def __init__(self, path: str, status: int) -> None:
        """Remember the HTTP status."""
        self.status = status
        super().__init__(path, f"tabelog.com answered HTTP {status}")


class NetworkError(TabelogError):
    """tabelog.com could not be reached (connection failure or timeout)."""


class InvalidQueryError(TabelogError):
    """A search query is invalid, so no page was requested. `path` describes the query."""

    def __init__(self, path: str, message: str, fields: tuple[str, ...] = ()) -> None:
        """Remember the names of the fields at fault."""
        self.fields = fields
        super().__init__(path, message)


class ParseError(TabelogError):
    """A fetched tabelog.com page did not have the expected structure."""


class GenresLoadingError(TabelogError):
    """The genre is in no list stored yet: the crawl is still learning the tree."""

    def __init__(self, path: str, progress: CrawlProgress) -> None:
        """Remember how far the crawl has got."""
        self.progress = progress
        super().__init__(path, "the genre tree is still being learnt")


class GenreNotFoundError(TabelogError):
    """The genre is on no list of the complete tree."""


class GenreAmbiguousError(TabelogError):
    """The genre is on nodes of different branches of the tree."""

    def __init__(self, path: str, alternatives: tuple[GenreAlternative, ...]) -> None:
        """Remember the nodes it could mean."""
        self.alternatives = alternatives
        super().__init__(path, "the genre name is on more than one branch")


type AccessCode = Literal["tabelog_unreachable", "tabelog_unavailable", "tabelog_blocked"]
"""The kinds of failure to read tabelog.com that a tool reports."""


class GenreCrawlError(TabelogError):
    """A genre list could not be read and the crawl is over: the genre may be in it."""

    def __init__(self, path: str, code: AccessCode) -> None:
        """Remember the kind of the latest failure."""
        self.code: AccessCode = code
        super().__init__(path, f"a genre list could not be read ({code})")
