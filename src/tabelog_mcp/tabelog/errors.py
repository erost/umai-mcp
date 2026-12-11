"""Errors for anything that stops a Tabelog lookup.

Every failure of `TabelogClient.fetch_page`, of building a search and of
reading a fetched page is one of these, so tool adapters can turn them into
clear messages for the user with a single `except TabelogError`.
"""


class TabelogError(Exception):
    """A Tabelog lookup failed. `path` names the page, or describes the query."""

    def __init__(self, path: str, message: str) -> None:
        """Remember the requested path and build the message."""
        self.path = path
        super().__init__(f"{message}: {path}")


class InvalidPathError(TabelogError):
    """The path is not one this server may fetch (locale prefix, robots.txt, not a path)."""


class ChallengeBlockedError(TabelogError):
    """Cloudflare answered with a bot challenge that could not be solved."""


class NotFoundError(TabelogError):
    """Tabelog has no page at this path (404)."""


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


class ParseError(TabelogError):
    """A fetched tabelog.com page did not have the expected structure."""
