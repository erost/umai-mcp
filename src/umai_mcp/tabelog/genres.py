"""The genre tree: tabelog.com's category lists, learnt at runtime (`genre-filters` design D1-D6).

The tree is three levels of lists below the six broad categories, fetched through
`TabelogClient.fetch_map` and kept in a `GenreStore`. A crawl reads it breadth-first, one
list at a time, saving each list as it is fetched. A list that fails is skipped and
remembered, in memory, with its kind and time; nothing retries it on its own: a genre
search or `list_genres` call that finds a list missing or stale starts a crawl of those
lists, except those that failed less than the retry interval ago.

No name or code of the tree is in this code: only the six broad categories are (in
`POINT_CATEGORY_CODES`).
"""

import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Self

import structlog

from umai_mcp.config import Settings
from umai_mcp.metrics import SOURCE_GENRE_CRAWL, source
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    AccessCode,
    ChallengeBlockedError,
    GenreAmbiguousError,
    GenreCrawlError,
    GenreNotFoundError,
    GenresLoadingError,
    InvalidQueryError,
    NetworkError,
    TabelogError,
)
from umai_mcp.tabelog.genre_store import GenreStore, StoredGenre
from umai_mcp.tabelog.models import (
    POINT_CATEGORY_CODES,
    CrawlProgress,
    GenreAlternative,
    GenreEntry,
    GenreList,
    GenreRef,
    PointCategory,
)
from umai_mcp.tabelog.parsers.genre_list import parse_genre_list
from umai_mcp.tabelog.text import normalize_text

BROAD = tuple(POINT_CATEGORY_CODES.values())
"""The six broad categories: the keys of the first lists."""
LIST_PATHS = (
    "/xml/list_category1?Cat={key}&type=search",
    "/xml/list_category2?LstCat={key}&type=search",
    "/xml/list_category3?LstCatD={key}&type=search",
)
"""The list of a node, by the node's depth: a broad category, a first level, a second level."""
WHAT = "genre"
"""What an error says it is about."""

type Spawn = Callable[[Callable[[], Coroutine[Any, Any, None]]], None]

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class _Failure:
    """A list that could not be read: the kind of the failure and when it happened."""

    code: AccessCode
    at: float


class GenreCatalogue:
    """Learns, keeps and resolves the genre tree."""

    def __init__(  # noqa: PLR0913 - the collaborators and the three ages
        self,
        client: TabelogClient,
        store: GenreStore,
        *,
        max_age: float,
        retry_interval: float,
        clock: Callable[[], float] = time.time,
        spawn: Spawn | None = None,
    ) -> None:
        """Use `client` to fetch lists and `store` to keep them.

        `spawn` runs the crawl in the background; without it nothing starts by itself and
        a test calls `crawl` directly.
        """
        self._client = client
        self._store = store
        self._max_age = max_age
        self._retry_interval = retry_interval
        self._clock = clock
        self._spawn = spawn
        self._failed: dict[str, _Failure] = {}
        self._running = False
        self.complete = self.is_complete()
        """`is_complete` as of the last list stored, readable from any thread (the store is not)."""

    @classmethod
    def from_settings(
        cls,
        client: TabelogClient,
        store: GenreStore,
        settings: Settings,
        spawn: Spawn | None = None,
    ) -> Self:
        """Build a catalogue with the ages from `settings`."""
        return cls(
            client,
            store,
            max_age=settings.genre_max_age,
            retry_interval=settings.genre_retry_interval,
            spawn=spawn,
        )

    # --- the crawl ------------------------------------------------------------------

    def touch(self) -> None:
        """Start a crawl in the background when a list is missing or stale and none is running.

        Lists that failed less than the retry interval ago do not count. Cheap: it reads
        the store and sends nothing itself.
        """
        if self._running or self._spawn is None or not self._any_due():
            return
        self._running = True
        self._spawn(self._run)

    async def crawl(self) -> None:
        """Fetch every list that is missing or stale, level by level, one at a time.

        A list that fails is marked failed and skipped, with the lists below it; the crawl
        goes on. Only cancellation or a bug ends it early.
        """
        fetched = failed = 0
        keys = list(BROAD)
        for depth, paths in enumerate(LIST_PATHS):
            for key in keys:
                if not self._is_due(key):
                    continue
                try:
                    await self._fetch_list(key, depth, paths)
                except TabelogError as error:
                    self._fail(key, error)
                    failed += 1
                else:
                    fetched += 1
            keys = self._children_of(keys)
        if failed:
            log.warning("genres.crawl_failed_lists", failed=failed, fetched=fetched)
        log.info("genres.crawl_done", fetched=fetched, failed=failed)

    async def _run(self) -> None:
        source.set(SOURCE_GENRE_CRAWL)  # this task's reads are the crawl's, not a tool's
        try:
            await self.crawl()
        except Exception:
            log.exception("genres.crawl_error")  # a bug must not end the server
        finally:
            self._running = False

    async def _fetch_list(self, key: str, depth: int, path: str) -> None:
        page = await self._client.fetch_map(path.format(key=key))
        items = parse_genre_list(page)
        self._store.replace_list(key, depth, items, self._clock())
        self._failed.pop(key, None)
        self.complete = self.is_complete()

    def _fail(self, key: str, error: TabelogError) -> None:
        code = _failure_code(error)
        self._failed[key] = _Failure(code=code, at=self._clock())
        log.warning("genres.list_failed", list=key, code=code, error=type(error).__name__)

    def _is_due(self, key: str) -> bool:
        """Whether a list is missing or stale, and has not failed within the retry interval."""
        fetched_at = self._store.fetched_at(key)
        if fetched_at is not None and self._clock() - fetched_at <= self._max_age:
            return False
        failure = self._failed.get(key)
        return failure is None or self._clock() - failure.at >= self._retry_interval

    def _any_due(self) -> bool:
        return any(self._is_due(key) for key, _depth in self._lists())

    def _lists(self) -> list[tuple[str, int]]:
        """Every list known so far, with its depth: the broad ones and those they lead to."""
        known: list[tuple[str, int]] = []
        keys = list(BROAD)
        for depth in range(len(LIST_PATHS)):
            known.extend((key, depth) for key in keys)
            keys = self._children_of(keys)
        return known

    def _children_of(self, keys: list[str]) -> list[str]:
        return [item.code for key in keys for item in self._store.items(key)]

    # --- state ----------------------------------------------------------------------

    def progress(self) -> CrawlProgress:
        """Return how many of the known lists are stored."""
        known = self._lists()
        stored = sum(1 for key, _depth in known if self._store.fetched_at(key) is not None)
        return CrawlProgress(lists_stored=stored, lists_known=len(known))

    def is_complete(self) -> bool:
        """Whether the broad lists and every list they lead to are stored (a stale one counts)."""
        progress = self.progress()
        return progress.lists_stored == progress.lists_known

    # --- resolution -----------------------------------------------------------------

    def resolve(self, genre: object, category: PointCategory | None = None) -> GenreRef:
        """Return the genre named `genre`, matched exactly after NFKC normalisation.

        A name on several nodes of one branch is one genre, the shallowest. Raises
        `InvalidQueryError` (naming `genre`) for a value that is not a name, or for a genre
        that is not in `category`; `GenreAmbiguousError` for a name in different branches; and,
        for a name found nowhere, `GenresLoadingError`, `GenreCrawlError` or
        `GenreNotFoundError` (see `_unresolved`). Starts a crawl when a list is due, except
        for a request that is invalid anyway: it sends nothing.
        """
        if not isinstance(genre, str) or not (name := normalize_text(genre)):
            msg = "genre must be a Japanese genre name, as listed by list_genres"
            raise InvalidQueryError(WHAT, msg, fields=("genre",))
        by_branch: dict[str, tuple[StoredGenre, tuple[str, ...]]] = {}
        for node in self._store.named(name):
            chain = self._chain(node)
            if chain is not None:
                by_branch.setdefault(chain[0], (node, chain))  # nodes come shallowest first
        if len(by_branch) == 1 and category is not None:
            found = _category_of(next(iter(by_branch)))
            if found != category:
                msg = f"the genre is in category {found}, not {category}"
                raise InvalidQueryError(WHAT, msg, fields=("genre",))
        self.touch()
        if not by_branch:
            raise self._unresolved()
        if len(by_branch) > 1:
            raise GenreAmbiguousError(
                WHAT,
                tuple(
                    GenreAlternative(name=node.name, parent=self._parent_name(node))
                    for node, _chain in by_branch.values()
                ),
            )
        node, chain = next(iter(by_branch.values()))
        return GenreRef(
            name=node.name,
            codes=chain,
            category=_category_of(chain[0]),
            stale=any(self._is_stale(key) for key in chain[:-1]),
        )

    def _chain(self, node: StoredGenre) -> tuple[str, ...] | None:
        """Return the codes from the broad category to `node`, or `None` if a parent is gone."""
        codes = [node.code]
        key = node.list_key
        while key not in BROAD:
            parent = self._store.get(key)
            if parent is None or len(codes) >= len(LIST_PATHS):
                return None  # a refresh dropped the parent (an orphan), or the lists loop
            codes.append(parent.code)
            key = parent.list_key
        codes.append(key)
        return tuple(reversed(codes))

    def _parent_name(self, node: StoredGenre) -> str:
        if node.list_key in BROAD:
            return _category_of(node.list_key).value
        parent = self._store.get(node.list_key)
        return parent.name if parent is not None else node.list_key

    def _is_stale(self, key: str) -> bool:
        fetched_at = self._store.fetched_at(key)
        return fetched_at is not None and self._clock() - fetched_at > self._max_age

    def _unresolved(self) -> TabelogError:
        """Return the error for a name found in no stored list.

        Not found once the tree is complete. While a crawl is running or about to start, the
        name may be in a list not fetched yet. Once the crawl is over with lists that failed,
        the kind of the latest failure: the name may be in the list that failed.
        """
        if self.is_complete():
            return GenreNotFoundError(WHAT, "no such genre in the tree: see list_genres")
        if not self._running and self._failed:
            latest = max(self._failed.values(), key=lambda failure: failure.at)
            return GenreCrawlError(WHAT, latest.code)
        return GenresLoadingError(WHAT, self.progress())

    # --- listing --------------------------------------------------------------------

    def list_genres(self) -> GenreList:
        """Return every genre learnt so far with its parent, and whether the tree is whole.

        A name on nodes of different branches is listed for each, with its own parent; a name
        repeated down one branch is listed once, at its shallowest node. Raises what
        `resolve` raises for a name, while nothing at all is stored.
        """
        self.touch()
        progress = self.progress()
        if progress.lists_stored == 0:
            raise self._unresolved()
        entries: list[GenreEntry] = []
        for broad in BROAD:
            branch = self._branch(broad)
            first: dict[str, int] = {}
            for index, node in enumerate(branch):
                best = first.get(node.name)
                if best is None or node.level < branch[best].level:
                    first[node.name] = index
            entries.extend(
                GenreEntry(name=node.name, parent=self._parent_name(node))
                for index, node in enumerate(branch)
                if first[node.name] == index
            )
        return GenreList(
            genres=tuple(entries),
            complete=progress.lists_stored == progress.lists_known,
            progress=progress,
        )

    def _branch(self, broad: str) -> list[StoredGenre]:
        """Return the stored genres below a broad category, parents before their children."""
        ordered: list[StoredGenre] = []

        def visit(key: str, depth: int) -> None:
            for item in self._store.items(key):
                ordered.append(item)
                if depth < len(LIST_PATHS):
                    visit(item.code, depth + 1)

        visit(broad, 1)
        return ordered


def _category_of(broad: str) -> PointCategory:
    for category, code in POINT_CATEGORY_CODES.items():
        if code == broad:
            return category
    msg = f"{broad} is not a broad category"  # a list key outside BROAD: a bug
    raise ValueError(msg)


def _failure_code(error: TabelogError) -> AccessCode:
    if isinstance(error, NetworkError):
        return "tabelog_unreachable"
    if isinstance(error, ChallengeBlockedError):
        return "tabelog_blocked"
    return "tabelog_unavailable"
