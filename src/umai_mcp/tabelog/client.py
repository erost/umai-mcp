"""HTTP access to tabelog.com.

This is the only module that talks to the network. `TabelogClient.fetch_page`
is the single entry point for pages: it keeps every page Japanese, paces and
caches requests, detects Cloudflare challenges and, when configured, retries
them through a solver (see the `add-tabelog-access` design, D1-D7).
`fetch_json` and `read_redirect` follow the same rules for location
suggestions and the search form's redirects, without the solver
(`exact-location-names` design D1).
"""

import fnmatch
import json
import time
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http import HTTPStatus
from types import TracebackType
from typing import Self
from urllib.parse import urljoin, urlsplit

import anyio
import httpx2
import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from umai_mcp import __version__
from umai_mcp.config import Settings
from umai_mcp.metrics import ReadCount, count_challenge
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    ChallengeCause,
    InvalidPathError,
    NetworkError,
    NotFoundError,
    ParseError,
    UpstreamError,
)
from umai_mcp.tabelog.models import FetchedVia, Page

BASE_URL = "https://tabelog.com"
USER_AGENT = f"umai-mcp/{__version__} (+https://github.com/erost/umai-mcp)"
ACCEPT_LANGUAGE = "ja"
TIMEOUT = httpx2.Timeout(10.0, connect=5.0)

LOCALE_PREFIXES = frozenset({"en", "cn", "tw", "kr"})
"""First path segments of Tabelog's translated editions; un-prefixed paths are Japanese."""

ROBOTS_DISALLOW = (
    "/ad_mobile/*",
    "/rvwr/*/visitdtl/*",
    "/yoyaku/tabelog_booking/*",
    "/blog/to_blog*",
    "/btb/*",
    "/*_disallow_bot*",
)
"""robots.txt `Disallow` rules for `User-agent: *` (checked 2026-12-11), as prefix globs."""

CHALLENGE_MARKERS = ("<title>Just a moment...</title>", "/cdn-cgi/challenge-platform/")
"""Body markers of Cloudflare's challenge page."""

BLOCKED = "blocked by a Cloudflare challenge"

CACHE_MAX_BYTES = 16 * 1024 * 1024
"""Most compressed page text the cache holds; the oldest-inserted entry is dropped first."""
CLEARANCE_FALLBACK_SECONDS = 30 * 60.0
"""Lifetime of solver clearance whose `cf_clearance` cookie has no expiry."""
SOLVER_TIMEOUT_MARGIN = 5.0
"""Seconds added to the solver's solve timeout for the HTTP call around it."""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class _CachedPage:
    """One cached page: its expiry, metadata and `zlib`-compressed HTML text."""

    expires_at: float
    url: str
    fetched_via: FetchedVia
    html: bytes


class Clearance(BaseModel):
    """Cookies and User-Agent of a browser that passed the challenge (`reuse` mode)."""

    model_config = ConfigDict(frozen=True)

    cookies: dict[str, str]
    user_agent: str
    expires_at: float
    """Deadline on the client's monotonic clock."""


class _SolverCookie(BaseModel):
    name: str
    value: str
    domain: str = ""
    expires: float | None = None


class _SolverSolution(BaseModel):
    url: str
    status: int
    response: str = ""
    cookies: list[_SolverCookie] = Field(default_factory=list[_SolverCookie])
    user_agent: str = Field(default="", alias="userAgent")


class _SolverReply(BaseModel):
    status: str
    message: str = ""
    solution: _SolverSolution | None = None


def validate_path(path: str) -> None:
    """Raise `InvalidPathError` unless `path` is a Japanese, crawlable tabelog.com path."""
    if not path.startswith("/") or path.startswith("//") or "://" in path:
        raise InvalidPathError(path, "not a tabelog.com path")
    if path.split("/", 2)[1] in LOCALE_PREFIXES:
        raise InvalidPathError(path, "translated editions are not used, request the Japanese path")
    if any(fnmatch.fnmatchcase(path, rule) for rule in ROBOTS_DISALLOW):
        raise InvalidPathError(path, "disallowed by tabelog.com's robots.txt")


def looks_like_challenge(html: str) -> bool:
    """Whether a page body is Cloudflare's challenge page."""
    return any(marker in html for marker in CHALLENGE_MARKERS)


def is_challenge(response: httpx2.Response) -> bool:
    """Whether a tabelog.com response is a Cloudflare challenge (design D4)."""
    if response.status_code != HTTPStatus.FORBIDDEN:
        return False
    return response.headers.get("cf-mitigated") == "challenge" or looks_like_challenge(
        response.text
    )


def _is_tabelog_domain(domain: str) -> bool:
    return domain.lstrip(".") == "tabelog.com" or domain.endswith(".tabelog.com")


class TabelogClient:
    """Fetches tabelog.com pages politely; one instance per server."""

    def __init__(  # noqa: PLR0913 - every collaborator is injectable for tests
        self,
        settings: Settings,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        solver_transport: httpx2.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        """Create the client. Transports are for tests; production code omits them."""
        self._settings = settings
        self._clock = clock
        self._wall_clock = wall_clock
        self._sleep = sleep
        self._lock = anyio.Lock()
        self._last_start: float | None = None
        self._cache: dict[str, _CachedPage] = {}
        self._cache_bytes = 0
        self._clearance: Clearance | None = None
        self._http = httpx2.AsyncClient(
            base_url=BASE_URL,
            headers={"User-Agent": USER_AGENT, "Accept-Language": ACCEPT_LANGUAGE},
            timeout=TIMEOUT,
            follow_redirects=True,
            transport=transport,
        )
        self._solver: httpx2.AsyncClient | None = None
        if settings.solver_mode != "off" and settings.solver_url is not None:
            self._solver = httpx2.AsyncClient(
                base_url=str(settings.solver_url),
                timeout=settings.solver_timeout + SOLVER_TIMEOUT_MARGIN,
                transport=solver_transport,
            )

    async def __aenter__(self) -> Self:
        """Use as `async with TabelogClient(settings) as client:`."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the HTTP clients."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the HTTP clients."""
        await self._http.aclose()
        if self._solver is not None:
            await self._solver.aclose()

    @property
    def is_closed(self) -> bool:
        """Whether `aclose` has run."""
        return self._http.is_closed

    @property
    def can_solve(self) -> bool:
        """Whether a challenged page can be retried through a solver (a solver is configured)."""
        return self._solver is not None

    @property
    def clearance(self) -> Clearance | None:
        """The solver clearance currently held (`reuse` mode), if any."""
        return self._clearance

    async def fetch_page(self, path: str) -> Page:
        """Fetch a tabelog.com page, e.g. `/tokyo/A1301/A130101/13002251/`.

        Raises a `TabelogError` subclass when the page cannot be fetched.
        """
        with ReadCount("page") as read:
            validate_path(path)
            if (page := self._cached(path)) is not None:
                read.hit = True
                return page
            async with self._lock:
                # Another task may have fetched it while this one waited for the lock.
                if (page := self._cached(path)) is not None:
                    read.hit = True
                    return page
                page = await self._fetch(path)
            self._remember(page)
            return page

    async def fetch_json(self, path: str) -> object:
        """Fetch a tabelog.com JSON answer, e.g. location suggestions (design D1).

        Same pacing, cache, robots.txt and challenge detection as `fetch_page`, but a
        challenge is never retried through the solver, which returns pages, not data.
        Raises `ParseError` when the body is not JSON.
        """
        with ReadCount("json") as read:
            page = await self._fetch_answer(path, read)
            try:
                return json.loads(page.html)
            except ValueError as error:
                msg = "tabelog.com answered with something other than JSON"
                raise ParseError(path, msg) from error

    async def fetch_map(self, path: str) -> Page:
        """Fetch the map's XML answer, e.g. `/xml/rstmap?maxLat=…` (`search-around-point` D6).

        Same pacing, cache, robots.txt and challenge detection as `fetch_json`; the answer's
        text is in the page's `html`. The path is logged and cached as given, so it must hold
        no more than the area the caller means the site to see.
        """
        with ReadCount("map") as read:
            return await self._fetch_answer(path, read)

    async def _fetch_answer(self, path: str, read: ReadCount) -> Page:
        """Fetch an answer that is data, not a page: no solver retry, cached by path."""
        validate_path(path)
        page = self._cached(path)
        read.hit = page is not None
        if page is None:
            async with self._lock:
                page = self._cached(path)
                read.hit = page is not None
                if page is None:
                    response = await self._send(path, follow_redirects=True)
                    self._check_direct(path, response)
                    page = Page(
                        path=path, url=str(response.url), html=response.text, fetched_via="direct"
                    )
            self._remember(page)
        return page

    async def read_redirect(self, path: str) -> str:
        """Request `path`, expecting a redirect, and return its target's location path.

        The target, e.g. `https://tabelog.com/tokyo/A1311/A131101/R1157/rstLst/?vs=1`,
        is not requested: its path is returned without `rstLst/…` and the query
        (`/tokyo/A1311/A131101/R1157/`). Not cached here. Raises `UpstreamError`
        for an answer that is not a redirect to a tabelog.com path.
        """
        with ReadCount("redirect"):
            validate_path(path)
            async with self._lock:
                response = await self._send(path, follow_redirects=False)
            if not response.is_redirect:
                self._check_direct(path, response)  # a challenge, a 404 or another status
                raise UpstreamError(path, response.status_code)
            target = urlsplit(urljoin(BASE_URL + path, response.headers.get("location", "")))
            if target.netloc != "tabelog.com" or not target.path.startswith("/"):
                raise UpstreamError(path, response.status_code)
            return target.path.split("rstLst/", 1)[0]

    # --- cache ----------------------------------------------------------------

    def _cached(self, path: str) -> Page | None:
        entry = self._cache.get(path)
        if entry is None:
            return None
        if self._clock() >= entry.expires_at:
            self._drop(path)
            return None
        log.debug("tabelog.cache_hit", path=path)
        return Page(
            path=path,
            url=entry.url,
            html=zlib.decompress(entry.html).decode(),
            fetched_via=entry.fetched_via,
        )

    def _remember(self, page: Page) -> None:
        if self._settings.cache_ttl == 0:
            return
        html = zlib.compress(page.html.encode())
        if len(html) > CACHE_MAX_BYTES:
            self._drop(page.path)
            return
        self._drop(page.path)
        self._cache[page.path] = _CachedPage(
            expires_at=self._clock() + self._settings.cache_ttl,
            url=page.url,
            fetched_via=page.fetched_via,
            html=html,
        )
        self._cache_bytes += len(html)
        while self._cache_bytes > CACHE_MAX_BYTES:
            self._drop(next(iter(self._cache)))

    def _drop(self, path: str) -> None:
        entry = self._cache.pop(path, None)
        if entry is not None:
            self._cache_bytes -= len(entry.html)

    # --- pacing ---------------------------------------------------------------

    async def _wait_turn(self) -> None:
        """Space request starts by `request_interval`. Call with the lock held."""
        if self._last_start is not None:
            delay = self._last_start + self._settings.request_interval - self._clock()
            if delay > 0:
                await self._sleep(delay)
        self._last_start = self._clock()

    # --- fetching -------------------------------------------------------------

    async def _send(self, path: str, *, follow_redirects: bool) -> httpx2.Response:
        """Send one paced request, with the held clearance if any. Call with the lock held."""
        clearance = self._valid_clearance()
        await self._wait_turn()
        response = await self._get(path, clearance, follow_redirects=follow_redirects)
        log.info(
            "tabelog.fetch",
            path=path,
            status=response.status_code,
            fetched_via="direct",
            with_clearance=clearance is not None,
        )
        if clearance is not None and is_challenge(response):
            self._clearance = None
            log.info("tabelog.clearance", action="dropped", reason="challenged")
        return response

    def _check_direct(self, path: str, response: httpx2.Response) -> None:
        """Raise the typed error for a direct answer that is not 200; no solver retry."""
        if response.status_code == HTTPStatus.OK:
            return
        if is_challenge(response):
            # The solver never runs for these reads: it is off, or it is not used for them.
            count_challenge("solver_off" if self._solver is None else "not_retried")
            cause: ChallengeCause = "solver_off" if self._solver is None else "solver_failed"
            msg = f"{BLOCKED} (not retried: the solver returns pages, not this answer)"
            raise ChallengeBlockedError(path, msg, cause)
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise NotFoundError(path, "no such page on tabelog.com")
        raise UpstreamError(path, response.status_code)

    async def _fetch(self, path: str) -> Page:
        response = await self._send(path, follow_redirects=True)
        if response.status_code == HTTPStatus.OK:
            return Page(path=path, url=str(response.url), html=response.text, fetched_via="direct")
        if is_challenge(response):
            if self._solver is None:
                count_challenge("solver_off")
                raise ChallengeBlockedError(
                    path,
                    f"{BLOCKED} (set UMAI_MCP_SOLVER_MODE to retry through a solver)",
                    "solver_off",
                )
            return await self._solve(path, self._solver)
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise NotFoundError(path, "no such page on tabelog.com")
        raise UpstreamError(path, response.status_code)

    async def _get(
        self, path: str, clearance: Clearance | None, *, follow_redirects: bool
    ) -> httpx2.Response:
        headers: dict[str, str] | None = None
        if clearance is not None:
            # Per-request headers, not the shared cookie jar: dropping the clearance
            # leaves nothing behind. An explicit Cookie header replaces the jar's.
            cookie = "; ".join(f"{name}={value}" for name, value in clearance.cookies.items())
            headers = {"User-Agent": clearance.user_agent, "Cookie": cookie}
            log.debug("tabelog.clearance", action="used")
        try:
            return await self._http.get(path, headers=headers, follow_redirects=follow_redirects)
        except httpx2.TransportError as error:
            log.warning("tabelog.network_error", path=path, error=type(error).__name__)
            msg = f"could not reach tabelog.com ({type(error).__name__})"
            raise NetworkError(path, msg) from error

    async def _solve(self, path: str, solver: httpx2.AsyncClient) -> Page:
        """Fetch a challenged page through the solver (design D3).

        The solver speaks FlareSolverr's API: `POST /v1` with the `request.get` command.
        """
        await self._wait_turn()
        started = self._clock()
        payload = {
            "cmd": "request.get",
            "url": f"{BASE_URL}{path}",
            "maxTimeout": round(self._settings.solver_timeout * 1000),
        }
        try:
            response = await solver.post("v1", json=payload)
        except httpx2.TransportError as error:
            log.warning("tabelog.solver", path=path, outcome="unreachable")
            count_challenge("solver_failed")
            msg = f"{BLOCKED}; the solver failed ({type(error).__name__})"
            raise ChallengeBlockedError(path, msg, "solver_failed") from error
        duration = round(self._clock() - started, 3)
        try:
            reply = _SolverReply.model_validate_json(response.content)
        except ValidationError as error:
            log.warning("tabelog.solver", path=path, outcome="unreadable", duration=duration)
            count_challenge("solver_failed")
            msg = f"{BLOCKED}; the solver answered HTTP {response.status_code}"
            raise ChallengeBlockedError(path, msg, "solver_failed") from error
        solution = reply.solution
        if reply.status != "ok" or solution is None:
            log.warning(
                "tabelog.solver",
                path=path,
                outcome="failed",
                message=reply.message,
                duration=duration,
            )
            count_challenge("solver_failed")
            msg = f"{BLOCKED}; the solver failed ({reply.message or reply.status})"
            raise ChallengeBlockedError(path, msg, "solver_failed")
        if looks_like_challenge(solution.response):
            log.warning("tabelog.solver", path=path, outcome="still_challenged", duration=duration)
            count_challenge("still_challenged")
            msg = f"{BLOCKED}; the solver did not get past it"
            raise ChallengeBlockedError(path, msg, "still_challenged")
        log.info(
            "tabelog.solver", path=path, outcome="solved", status=solution.status, duration=duration
        )
        count_challenge("solved")
        if self._settings.solver_mode == "reuse":
            self._store_clearance(solution)
        if solution.status == HTTPStatus.NOT_FOUND:
            raise NotFoundError(path, "no such page on tabelog.com")
        if solution.status != HTTPStatus.OK:
            raise UpstreamError(path, solution.status)
        return Page(path=path, url=solution.url, html=solution.response, fetched_via="solver")

    # --- clearance (reuse mode, design D3a) -----------------------------------

    def _valid_clearance(self) -> Clearance | None:
        clearance = self._clearance
        if clearance is not None and self._clock() >= clearance.expires_at:
            self._clearance = None
            log.info("tabelog.clearance", action="expired")
            return None
        return clearance

    def _store_clearance(self, solution: _SolverSolution) -> None:
        cookies = [c for c in solution.cookies if _is_tabelog_domain(c.domain)]
        if not cookies or not solution.user_agent:
            log.info("tabelog.clearance", action="not_stored", reason="no cookies or user agent")
            return
        lifetime = CLEARANCE_FALLBACK_SECONDS
        cf_clearance = next((c for c in cookies if c.name == "cf_clearance"), None)
        if (
            cf_clearance is not None
            and cf_clearance.expires is not None
            and cf_clearance.expires > 0
        ):
            lifetime = cf_clearance.expires - self._wall_clock()
        self._clearance = Clearance(
            cookies={c.name: c.value for c in cookies},
            user_agent=solution.user_agent,
            expires_at=self._clock() + lifetime,
        )
        log.info("tabelog.clearance", action="stored", expires_in=round(lifetime))
