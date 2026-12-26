"""Prometheus metrics: tool outcomes, reads from tabelog.com, challenges, store sizes.

A registry of our own, so the Python, platform and garbage-collector metrics are not
exposed. Every label value comes from a closed set in this module or from the code that
counts (tool names, error codes): none is ever built from a request, so a coordinate, name,
query or id cannot reach a metric. Counting is always on; only the endpoint is optional.
"""

import functools
import json
from collections.abc import Awaitable, Callable, Iterable
from contextvars import ContextVar
from pathlib import Path
from types import TracebackType
from typing import Self

import structlog
from mcp.types import CallToolResult, TextContent
from prometheus_client import CollectorRegistry, Counter, disable_created_metrics
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.process_collector import ProcessCollector
from prometheus_client.registry import Collector

from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidPathError,
    NetworkError,
    NotFoundError,
    ParseError,
    TabelogError,
)

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)

disable_created_metrics()  # no `*_created` series: only the metrics below
REGISTRY = CollectorRegistry(auto_describe=True)

TOOL_CALLS = Counter(
    "umai_mcp_tool_calls_total",
    "Tool calls by tool and outcome (ok, or the error code of the failure).",
    ["tool", "outcome"],
    registry=REGISTRY,
)
REQUESTS = Counter(
    "umai_mcp_tabelog_requests_total",
    "Reads from tabelog.com by kind, source and outcome.",
    ["kind", "source", "outcome"],
    registry=REGISTRY,
)
CACHE_HITS = Counter(
    "umai_mcp_tabelog_cache_hits_total",
    "Reads answered from the client's cache, by kind.",
    ["kind"],
    registry=REGISTRY,
)
CHALLENGES = Counter(
    "umai_mcp_challenges_total",
    "Challenges met by a read, by result.",
    ["result"],
    registry=REGISTRY,
)

SOURCE_TOOL = "tool"
SOURCE_GENRE_CRAWL = "genre_crawl"
source: ContextVar[str] = ContextVar("umai_mcp_metrics_source", default=SOURCE_TOOL)
"""Who is asking tabelog.com: background work sets it once, in its own task."""

UNEXPECTED = "unexpected"
type Kind = str  # `page`, `json`, `map` or `redirect`
type ChallengeResult = (
    str  # `solved`, `solver_failed`, `still_challenged`, `solver_off`, `not_retried`
)

PROCESS_METRICS = frozenset({"process_cpu_seconds", "process_resident_memory_bytes"})


def outcome_of_read(error: BaseException) -> str | None:
    """Return the outcome label of a failed read, or `None` for an error that is not a read's."""
    result: str | None = None
    if isinstance(error, TabelogError):
        match error:
            case NotFoundError():
                result = "not_found"
            case NetworkError():
                result = "unreachable"
            case ParseError():
                result = "unparseable"
            case ChallengeBlockedError():
                result = "challenged"
            case InvalidPathError():
                result = "refused"
            case _:
                result = "upstream"
    return result


class ReadCount:
    """Count one read of tabelog.com when its `with` block ends.

    Set `hit` when the cache answered: that counts a cache hit and no request. A bug or a
    cancelled read counts nothing, and no error is ever swallowed or raised here.
    """

    def __init__(self, kind: Kind) -> None:
        """Count a read of this `kind`."""
        self._kind = kind
        self.hit = False

    def __enter__(self) -> Self:
        """Start counting."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Count the read: a hit, `ok`, or the failure's outcome."""
        if self.hit:
            CACHE_HITS.labels(self._kind).inc()
        elif exc is None:
            REQUESTS.labels(self._kind, source.get(), "ok").inc()
        elif (outcome := outcome_of_read(exc)) is not None:
            REQUESTS.labels(self._kind, source.get(), outcome).inc()


def count_challenge(result: ChallengeResult) -> None:
    """Count a challenge and how it ended."""
    CHALLENGES.labels(result).inc()


def tool_outcome(result: CallToolResult) -> str:
    """Return `ok`, or the error code a failure result carries."""
    if not result.is_error:
        return "ok"
    for block in result.content:
        if isinstance(block, TextContent):
            try:
                code = json.loads(block.text).get("error")
            except ValueError, AttributeError:
                break
            if isinstance(code, str):
                return code
    return UNEXPECTED


def counted[**P](
    function: Callable[P, Awaitable[CallToolResult]],
) -> Callable[P, Awaitable[CallToolResult]]:
    """Decorate a tool function (its name is the tool's): count each call by its outcome.

    Counting never fails or changes a call; a bug in the tool is counted `unexpected` and
    re-raised.
    """
    tool = function.__name__

    @functools.wraps(function)
    async def call(*args: P.args, **kwargs: P.kwargs) -> CallToolResult:
        try:
            result = await function(*args, **kwargs)
        except Exception:
            _count_tool(tool, UNEXPECTED)
            raise
        _count_tool(tool, tool_outcome(result))
        return result

    return call


def _count_tool(tool: str, outcome: str) -> None:
    try:
        TOOL_CALLS.labels(tool, outcome).inc()
    except Exception:  # noqa: BLE001 - a failure to count must not fail a call
        log.warning("metrics.count_failed", tool=tool)


class _ProcessMetrics(Collector):
    """The standard process collector, keeping only CPU time and resident memory."""

    def __init__(self) -> None:
        self._inner = ProcessCollector(registry=None)

    def collect(self) -> Iterable[Metric]:
        return (metric for metric in self._inner.collect() if metric.name in PROCESS_METRICS)


class _ServerMetrics(Collector):
    """Store sizes and the genre tree's state, read at each scrape."""

    def __init__(self) -> None:
        self.stores: dict[str, Path] = {}
        self.tree_complete: Callable[[], bool] | None = None

    def collect(self) -> Iterable[Metric]:
        sizes = GaugeMetricFamily(
            "umai_mcp_store_size_bytes",
            "Size of each store: the database file and its write-ahead log.",
            labels=["store"],
        )
        for name, path in self.stores.items():
            size = _size(path)
            if size is not None:
                sizes.add_metric([name], size)
        yield sizes
        if self.tree_complete is not None:
            tree = GaugeMetricFamily(
                "umai_mcp_genre_tree_complete", "1 when the genre tree is complete, else 0."
            )
            tree.add_metric([], 1 if self.tree_complete() else 0)
            yield tree


def _size(database: Path) -> int | None:
    """Return the size of a database and its `-wal` file, or `None` when it does not exist."""
    sizes = [
        file.stat().st_size
        for file in (database, database.with_name(database.name + "-wal"))
        if file.exists()
    ]
    return sum(sizes) if database.exists() else None


SERVER = _ServerMetrics()
REGISTRY.register(_ProcessMetrics())
REGISTRY.register(SERVER)
