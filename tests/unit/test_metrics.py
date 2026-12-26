"""Prometheus metrics: tool outcomes, reads, challenges, store sizes, the endpoint."""

import http.client
import inspect
import re
import socket
import time
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import anyio
import httpx2
import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from prometheus_client import generate_latest
from pydantic import ValidationError
from structlog.testing import capture_logs

from umai_mcp import metrics
from umai_mcp.config import Settings
from umai_mcp.server import create_server
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import ParseError, TabelogError
from umai_mcp.tabelog.genre_store import GenreStore
from umai_mcp.tabelog.genres import BROAD, GenreCatalogue
from umai_mcp.tabelog.parsers.genre_list import ListedGenre

CHALLENGE = httpx2.Response(
    403, headers={"cf-mitigated": "challenge"}, text="<title>Just a moment...</title>"
)
SOLVER_URL = "http://solver:8191"


def no_sleep_client(
    handler: Callable[[httpx2.Request], httpx2.Response],
    *,
    solver: Callable[[httpx2.Request], httpx2.Response] | None = None,
) -> TabelogClient:
    async def no_sleep(_seconds: float) -> None:
        await anyio.lowlevel.checkpoint()

    settings = (
        Settings.model_validate({"solver_mode": "solve", "solver_url": SOLVER_URL})
        if solver is not None
        else Settings()
    )
    return TabelogClient(
        settings,
        transport=httpx2.MockTransport(handler),
        solver_transport=httpx2.MockTransport(solver) if solver is not None else None,
        sleep=no_sleep,
    )


def value(name: str, **labels: str) -> float:
    return metrics.REGISTRY.get_sample_value(name, labels) or 0.0


def requests(kind: str, outcome: str, source: str = "tool") -> float:
    return value("umai_mcp_tabelog_requests_total", kind=kind, source=source, outcome=outcome)


def challenges(result: str) -> float:
    return value("umai_mcp_challenges_total", result=result)


def calls(tool: str, outcome: str) -> float:
    return value("umai_mcp_tool_calls_total", tool=tool, outcome=outcome)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def scrape(port: int) -> str:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/metrics")
        return connection.getresponse().read().decode()
    finally:
        connection.close()


def error_code(result: CallToolResult) -> str:
    [content] = result.content
    assert isinstance(content, TextContent)
    return str(__import__("json").loads(content.text)["error"])


# --- tool calls ---------------------------------------------------------------


@pytest.mark.anyio
async def test_a_tool_that_ends_in_an_error_counts_its_code_only() -> None:
    before = calls("search_around_point", "invalid_query")
    other = calls("search_around_point", "ok")

    async with Client(create_server(Settings())) as client:
        result = await client.call_tool("search_around_point", {"latitude": "x", "longitude": 1})

    assert error_code(result) == "invalid_query"
    assert calls("search_around_point", "invalid_query") == before + 1
    assert calls("search_around_point", "ok") == other


@pytest.mark.anyio
async def test_a_tool_that_succeeds_counts_ok(tmp_path: Path) -> None:
    store = GenreStore.open(tmp_path)
    store.replace_list("RC", 0, [ListedGenre(name="甲", code="RC01")], time.time())
    store.close()
    before = calls("list_genres", "ok")
    settings = Settings(data_dir=tmp_path)

    async with Client(create_server(settings)) as client:
        result = await client.call_tool("list_genres", {})

    assert not result.is_error
    assert calls("list_genres", "ok") == before + 1


@pytest.mark.anyio
async def test_a_bug_is_counted_unexpected_and_raised_again() -> None:
    @metrics.counted
    async def broken() -> CallToolResult:
        msg = "bug"
        raise RuntimeError(msg)

    before = calls("broken", "unexpected")

    with pytest.raises(RuntimeError):
        await broken()

    assert calls("broken", "unexpected") == before + 1


@pytest.mark.anyio
async def test_a_failure_to_count_never_fails_a_call(monkeypatch: pytest.MonkeyPatch) -> None:
    @metrics.counted
    async def fine() -> CallToolResult:
        return CallToolResult(content=[])

    def explode(*_labels: str) -> None:
        msg = "no"
        raise RuntimeError(msg)

    monkeypatch.setattr(metrics.TOOL_CALLS, "labels", explode)

    assert not (await fine()).is_error


@pytest.mark.anyio
async def test_the_decorator_keeps_the_tools_signature() -> None:
    async def tool(_ctx: int, *, _name: str = "a") -> CallToolResult:
        return CallToolResult(content=[])

    assert inspect.signature(metrics.counted(tool)) == inspect.signature(tool)


# --- reads --------------------------------------------------------------------


@pytest.mark.anyio
async def test_failed_reads_are_counted_by_kind_and_outcome() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.startswith("/xml/"):
            return httpx2.Response(503)
        msg = "down"
        raise httpx2.ConnectError(msg)

    unreachable, upstream = requests("page", "unreachable"), requests("map", "upstream")

    async with no_sleep_client(handler) as client:
        with pytest.raises(TabelogError):
            await client.fetch_page("/tokyo/")
        with pytest.raises(TabelogError):
            await client.fetch_map("/xml/rstmap?a=1")

    assert requests("page", "unreachable") == unreachable + 1
    assert requests("map", "upstream") == upstream + 1


@pytest.mark.anyio
async def test_a_cached_read_is_a_hit_and_not_a_request() -> None:
    async with no_sleep_client(lambda _r: httpx2.Response(200, text="<html></html>")) as client:
        await client.fetch_page("/tokyo/")
        ok = requests("page", "ok")
        hits = value("umai_mcp_tabelog_cache_hits_total", kind="page")

        await client.fetch_page("/tokyo/")

    assert value("umai_mcp_tabelog_cache_hits_total", kind="page") == hits + 1
    assert requests("page", "ok") == ok


@pytest.mark.anyio
async def test_a_path_robots_txt_disallows_is_refused() -> None:
    sent: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request.url.path)
        return httpx2.Response(200, text="{}")

    before = requests("json", "refused")

    async with no_sleep_client(handler) as client:
        with pytest.raises(TabelogError):
            await client.fetch_json("/btb/x/")

    assert sent == []
    assert requests("json", "refused") == before + 1


@pytest.mark.anyio
async def test_a_json_read_that_is_not_json_is_unparseable() -> None:
    before = requests("json", "unparseable")

    async with no_sleep_client(lambda _r: httpx2.Response(200, text="<html>")) as client:
        with pytest.raises(ParseError):
            await client.fetch_json("/x/json")

    assert requests("json", "unparseable") == before + 1


@pytest.mark.anyio
async def test_a_redirect_read_is_counted() -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(302, headers={"location": "https://tabelog.com/tokyo/A1/rstLst/"})

    before = requests("redirect", "ok")

    async with no_sleep_client(handler) as client:
        assert await client.read_redirect("/rst/rstsearch/?sw=a") == "/tokyo/A1/"

    assert requests("redirect", "ok") == before + 1


@pytest.mark.anyio
async def test_every_public_read_of_the_client_is_counted() -> None:
    reads = {
        "fetch_page": "page",
        "fetch_json": "json",
        "fetch_map": "map",
        "read_redirect": "redirect",
    }
    public = {
        name
        for name, _member in inspect.getmembers(TabelogClient, inspect.iscoroutinefunction)
        if not name.startswith("_") and name.startswith(("fetch_", "read_"))
    }
    assert public == set(reads)

    def handler(request: httpx2.Request) -> httpx2.Response:
        if "redirect" in request.url.path:
            return httpx2.Response(302, headers={"location": "https://tabelog.com/a/"})
        return httpx2.Response(200, text="{}")

    async with no_sleep_client(handler) as client:
        paths = {
            "fetch_page": "/a/",
            "fetch_json": "/b/json",
            "fetch_map": "/xml/c",
            "read_redirect": "/redirect/",
        }
        for name, kind in reads.items():
            before = requests(kind, "ok")
            await getattr(client, name)(paths[name])
            assert requests(kind, "ok") == before + 1, name


@pytest.mark.anyio
async def test_the_crawl_marks_its_reads_and_tools_do_not() -> None:
    async def read(client: TabelogClient) -> None:
        await client.fetch_map("/xml/rstmap?a=1")

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            text='<items><item name="すべて" optval="0"/><item name="甲" optval="RC01"/></items>',
        )

    crawl, tool = requests("map", "ok", "genre_crawl"), requests("map", "ok", "tool")
    store = GenreStore.open(None)
    jobs: list[Callable[[], Coroutine[Any, Any, None]]] = []

    async with no_sleep_client(handler) as client:
        catalogue = GenreCatalogue(
            client, store, max_age=1.0, retry_interval=1800.0, spawn=jobs.append
        )
        catalogue.touch()
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(jobs[0])  # its own task, as the server spawns it
        await read(client)  # a tool's read, in this task

    store.close()
    assert requests("map", "ok", "genre_crawl") == crawl + len(BROAD) + 1
    assert requests("map", "ok", "tool") == tool + 1


# --- challenges ---------------------------------------------------------------


def solver_answer(status: str = "ok", html: str = "<html>solved</html>") -> httpx2.Response:
    body: dict[str, Any] = {"status": status, "message": "x"}
    if status == "ok":
        body["solution"] = {
            "url": "https://tabelog.com/a/",
            "status": 200,
            "response": html,
            "cookies": [],
            "userAgent": "UA",
        }
    return httpx2.Response(200, json=body)


@pytest.mark.anyio
async def test_a_challenge_with_no_solver_counts_solver_off() -> None:
    before, failed = challenges("solver_off"), challenges("solver_failed")

    async with no_sleep_client(lambda _r: CHALLENGE) as client:
        with pytest.raises(TabelogError):
            await client.fetch_page("/a/")

    assert challenges("solver_off") == before + 1
    assert challenges("solver_failed") == failed


@pytest.mark.anyio
async def test_a_solver_that_gets_past_counts_solved() -> None:
    before = challenges("solved")

    async with no_sleep_client(lambda _r: CHALLENGE, solver=lambda _r: solver_answer()) as client:
        await client.fetch_page("/a/")

    assert challenges("solved") == before + 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "result"),
    [
        pytest.param(lambda: solver_answer("error"), "solver_failed", id="failed"),
        pytest.param(
            lambda: httpx2.Response(500, text="no json"), "solver_failed", id="unreadable"
        ),
        pytest.param(
            lambda: solver_answer(html="<title>Just a moment...</title>"),
            "still_challenged",
            id="again",
        ),
    ],
)
async def test_a_solver_that_fails_is_counted(
    answer: Callable[[], httpx2.Response], result: str
) -> None:
    before = challenges(result)

    async with no_sleep_client(lambda _r: CHALLENGE, solver=lambda _r: answer()) as client:
        with pytest.raises(TabelogError):
            await client.fetch_page("/a/")

    assert challenges(result) == before + 1


@pytest.mark.anyio
async def test_a_solver_that_is_unreachable_counts_solver_failed() -> None:
    def down(_request: httpx2.Request) -> httpx2.Response:
        msg = "down"
        raise httpx2.ConnectError(msg)

    before = challenges("solver_failed")

    async with no_sleep_client(lambda _r: CHALLENGE, solver=down) as client:
        with pytest.raises(TabelogError):
            await client.fetch_page("/a/")

    assert challenges("solver_failed") == before + 1


@pytest.mark.anyio
async def test_a_read_that_never_uses_the_solver_counts_not_retried() -> None:
    not_retried, failed = challenges("not_retried"), challenges("solver_failed")

    async with no_sleep_client(lambda _r: CHALLENGE, solver=lambda _r: solver_answer()) as client:
        with pytest.raises(TabelogError):
            await client.fetch_map("/xml/rstmap?a=1")

    assert challenges("not_retried") == not_retried + 1
    assert challenges("solver_failed") == failed


# --- store sizes and the genre tree ---------------------------------------------


def test_a_stores_size_is_its_database_and_its_wal(tmp_path: Path) -> None:
    (tmp_path / "a.sqlite3").write_bytes(b"x" * 10)
    (tmp_path / "a.sqlite3-wal").write_bytes(b"x" * 5)
    (tmp_path / "a.sqlite3-shm").write_bytes(b"x" * 99)
    metrics.SERVER.stores = {"a": tmp_path / "a.sqlite3", "gone": tmp_path / "gone.sqlite3"}
    try:
        output = generate_latest(metrics.REGISTRY).decode()
    finally:
        metrics.SERVER.stores = {}

    assert 'umai_mcp_store_size_bytes{store="a"} 15.0' in output
    assert 'store="gone"' not in output


def test_no_genre_tree_exposes_no_gauge() -> None:
    assert "umai_mcp_genre_tree_complete" not in generate_latest(metrics.REGISTRY).decode()


# --- the endpoint -------------------------------------------------------------


def http_settings(port: int, data_dir: Path) -> Settings:
    return Settings(
        transport="streamable-http", host="127.0.0.1", metrics_port=port, data_dir=data_dir
    )


@pytest.mark.anyio
async def test_the_endpoint_serves_only_the_metrics_of_this_capability(tmp_path: Path) -> None:
    port = free_port()

    async with Client(create_server(http_settings(port, tmp_path))):
        text = scrape(port)

    names = set(re.findall(r"^# TYPE (\S+) ", text, re.MULTILINE))
    allowed = re.compile(
        r"umai_mcp_(tool_calls|tabelog_requests|tabelog_cache_hits|challenges)(_total)?"
        r"|umai_mcp_store_size_bytes|umai_mcp_genre_tree_complete"
        r"|process_cpu_seconds_total|process_resident_memory_bytes"
    )
    assert names
    assert all(allowed.fullmatch(name) for name in names), names
    assert 'umai_mcp_store_size_bytes{store="catalogue"}' in text
    assert 'umai_mcp_store_size_bytes{store="genres"}' in text
    assert "umai_mcp_genre_tree_complete 0.0" in text
    assert "python_" not in text
    assert "process_open_fds" not in text


@pytest.mark.anyio
async def test_the_port_is_free_again_after_the_server_stops(tmp_path: Path) -> None:
    port = free_port()
    async with Client(create_server(http_settings(port, tmp_path))):
        pass

    async with Client(create_server(http_settings(port, tmp_path))):
        assert scrape(port)


@pytest.mark.anyio
async def test_no_port_is_opened_without_the_setting(tmp_path: Path) -> None:
    async with Client(create_server(Settings(transport="streamable-http", data_dir=tmp_path))):
        pass  # nothing to scrape: the start would otherwise have bound a port


@pytest.mark.anyio
async def test_stdio_ignores_the_port_with_a_warning(tmp_path: Path) -> None:
    port = free_port()
    settings = Settings(transport="stdio", metrics_port=port, data_dir=tmp_path)

    with capture_logs() as logs:
        async with Client(create_server(settings)):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", port))  # still free: no endpoint was started

    [warning] = [log for log in logs if log["event"] == "metrics.ignored"]
    assert warning["setting"] == "UMAI_MCP_METRICS_PORT"
    assert warning["log_level"] == "warning"


@pytest.mark.parametrize("port", [0, 70000, -1])
def test_a_port_that_is_not_valid_is_rejected_naming_the_setting(port: int) -> None:
    with pytest.raises(ValidationError, match="metrics_port"):
        Settings(metrics_port=port)


# --- nothing private ------------------------------------------------------------


@pytest.mark.anyio
async def test_no_request_value_reaches_the_exposition(tmp_path: Path) -> None:
    secrets = ("35.65862", "139.74543", "恵比寿駅", "yakitori-secret", "13999999")
    port = free_port()

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, text="")

    calls_made: dict[str, dict[str, Any]] = {
        "search_around_point": {"latitude": 35.65862, "longitude": 139.74543, "genre": "恵比寿駅"},
        "search_restaurants": {
            "prefecture": "tokyo",
            "location": "恵比寿駅",
            "genre": "yakitori-secret",
        },
        "find_locations": {"prefecture": "tokyo", "name": "恵比寿駅"},
        "get_restaurant_details": {"restaurant": "13999999"},
        "list_genres": {},
    }
    settings = http_settings(port, tmp_path)
    async with Client(create_server(settings, lambda s: no_sleep_client_for(s, handler))) as client:
        for tool, arguments in calls_made.items():
            await client.call_tool(tool, arguments)
        text = scrape(port)

    assert "umai_mcp_tool_calls_total" in text
    for secret in secrets:
        assert secret not in text


def no_sleep_client_for(
    settings: Settings, handler: Callable[[httpx2.Request], httpx2.Response]
) -> TabelogClient:
    async def no_sleep(_seconds: float) -> None:
        await anyio.lowlevel.checkpoint()

    return TabelogClient(settings, transport=httpx2.MockTransport(handler), sleep=no_sleep)
