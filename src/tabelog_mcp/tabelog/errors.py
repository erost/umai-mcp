"""Errors raised when a Tabelog page cannot be fetched.

Every failure of `TabelogClient.fetch_page` is one of these, so tool adapters
can turn them into clear messages for the user.
"""


class TabelogError(Exception):
    """A Tabelog page could not be fetched."""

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
