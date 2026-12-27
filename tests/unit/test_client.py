import json
import zlib
from collections.abc import Callable, Coroutine
from pathlib import Path

import anyio
import httpx2
import pytest
from structlog.testing import capture_logs

from umai_mcp.config import Settings
from umai_mcp.tabelog import client as client_module
from umai_mcp.tabelog.client import BASE_URL, TabelogClient
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidPathError,
    NetworkError,
    NotFoundError,
    ParseError,
    UpstreamError,
)

CHALLENGE_HTML = (Path(__file__).parents[1] / "fixtures/html/cloudflare_challenge.html").read_text()
SOLVER_URL = "http://solver:8191"
SOLVER_UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/142.0 Safari/537.36"
WALL_START = 1_800_000_000.0
PAGE_HTML = "<html lang='ja'></html>"

type Handler = (
    Callable[[httpx2.Request], httpx2.Response]
    | Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]
)
type Json = dict[str, str | float]


class FakeTime:
    """Monotonic and wall clocks that only move when the client sleeps or a test says so."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def wall(self) -> float:
        return WALL_START + self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        await anyio.lowlevel.checkpoint()


class Recorder:
    """A MockTransport handler that records requests and replays canned responses."""

    def __init__(self, *responses: httpx2.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response


def ok(html: str = PAGE_HTML) -> httpx2.Response:
    return httpx2.Response(200, text=html)


def challenge(*, header: bool = True) -> httpx2.Response:
    headers = {"cf-mitigated": "challenge"} if header else {}
    return httpx2.Response(403, headers=headers, text=CHALLENGE_HTML)


def cookie(name: str, value: str, *, domain: str = ".tabelog.com", expires: float = -1) -> Json:
    return {"name": name, "value": value, "domain": domain, "expires": expires}


def solved(
    html: str = "<html lang='ja'>solved</html>",
    *,
    status: int = 200,
    cookies: list[Json] | None = None,
    user_agent: str = SOLVER_UA,
) -> httpx2.Response:
    solution = {
        "url": f"{BASE_URL}/solved/",
        "status": status,
        "response": html,
        "cookies": cookies if cookies is not None else [],
        "userAgent": user_agent,
    }
    return httpx2.Response(200, json={"status": "ok", "message": "", "solution": solution})


def make_client(
    handler: Handler,
    *,
    solver: Handler | None = None,
    time: FakeTime | None = None,
    **settings: object,
) -> TabelogClient:
    if solver is not None:
        settings.setdefault("solver_mode", "solve")
        settings.setdefault("solver_url", SOLVER_URL)
    time = time or FakeTime()
    return TabelogClient(
        Settings.model_validate(settings),
        transport=httpx2.MockTransport(handler),
        solver_transport=httpx2.MockTransport(solver) if solver is not None else None,
        clock=time.clock,
        wall_clock=time.wall,
        sleep=time.sleep,
    )


# --- 2.1 direct fetch and path validation -----------------------------------


@pytest.mark.anyio
async def test_fetches_japanese_page_with_honest_headers() -> None:
    site = Recorder(ok("<html lang='ja'>東京</html>"))

    async with make_client(site) as client:
        page = await client.fetch_page("/tokyo/rstLst/?SrtT=rt")

    [request] = site.requests
    assert str(request.url) == f"{BASE_URL}/tokyo/rstLst/?SrtT=rt"
    assert request.headers["user-agent"].startswith("umai-mcp/")
    assert "+https://github.com/erost/umai-mcp" in request.headers["user-agent"]
    assert request.headers["accept-language"] == "ja"
    assert "cookie" not in request.headers
    assert page.path == "/tokyo/rstLst/?SrtT=rt"
    assert page.url == f"{BASE_URL}/tokyo/rstLst/?SrtT=rt"
    assert page.html == "<html lang='ja'>東京</html>"
    assert page.fetched_via == "direct"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "path",
    [
        "tokyo/",
        "//evil.example/tokyo/",
        "https://tabelog.com/tokyo/",
        "/en/tokyo/",
        "/en",
        "/cn/tokyo/",
        "/tw/",
        "/kr/osaka/",
        "/yoyaku/tabelog_booking/123/",
        "/rvwr/someone/visitdtl/456/",
        "/btb/",
        "/ad_mobile/x",
        "/blog/to_blog?id=1",
        "/tokyo/foo_disallow_bot.js",
    ],
)
async def test_rejects_invalid_paths_without_a_request(path: str) -> None:
    site = Recorder(ok())

    async with make_client(site) as client:
        with pytest.raises(InvalidPathError) as raised:
            await client.fetch_page(path)

    assert raised.value.path == path
    assert site.requests == []


@pytest.mark.anyio
@pytest.mark.parametrize("path", ["/english-menu/", "/tokyo/A1301/", "/rvwr/someone/"])
async def test_allows_paths_that_only_resemble_rejected_ones(path: str) -> None:
    async with make_client(Recorder(ok())) as client:
        assert (await client.fetch_page(path)).path == path


# --- 2.2 typed errors --------------------------------------------------------


@pytest.mark.anyio
async def test_not_found() -> None:
    async with make_client(Recorder(httpx2.Response(404))) as client:
        with pytest.raises(NotFoundError) as raised:
            await client.fetch_page("/tokyo/missing/")

    assert raised.value.path == "/tokyo/missing/"


@pytest.mark.anyio
@pytest.mark.parametrize("status", [429, 500, 503, 302, 418])
async def test_upstream_errors_carry_status(status: int) -> None:
    async with make_client(Recorder(httpx2.Response(status))) as client:
        with pytest.raises(UpstreamError) as raised:
            await client.fetch_page("/tokyo/")

    assert raised.value.status == status


@pytest.mark.anyio
@pytest.mark.parametrize("error", [httpx2.ReadTimeout("timed out"), httpx2.ConnectError("refused")])
async def test_transport_failures_are_network_errors(error: Exception) -> None:
    async with make_client(Recorder(error)) as client:
        with pytest.raises(NetworkError) as raised:
            await client.fetch_page("/tokyo/")

    assert raised.value.path == "/tokyo/"
    assert type(error).__name__ in str(raised.value)


# --- 2.3 challenge detection -------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize("header", [True, False])
async def test_challenge_without_solver_is_blocked(*, header: bool) -> None:
    async with make_client(Recorder(challenge(header=header))) as client:
        with pytest.raises(ChallengeBlockedError) as raised:
            await client.fetch_page("/tokyo/A1301/A130101/13002251/")

    assert "UMAI_MCP_SOLVER_MODE" in str(raised.value)
    assert raised.value.cause == "solver_off"


@pytest.mark.anyio
async def test_plain_forbidden_is_not_a_challenge() -> None:
    async with make_client(Recorder(httpx2.Response(403, text="Forbidden"))) as client:
        with pytest.raises(UpstreamError) as raised:
            await client.fetch_page("/tokyo/")

    assert raised.value.status == 403


# --- 3.1 rate limit ----------------------------------------------------------


@pytest.mark.anyio
async def test_sequential_fetches_are_spaced_by_the_interval() -> None:
    time = FakeTime()

    async with make_client(Recorder(ok()), time=time) as client:
        await client.fetch_page("/tokyo/")
        await client.fetch_page("/osaka/")
        time.now += 10  # a user pause longer than the interval: no wait
        await client.fetch_page("/kyoto/")

    assert time.sleeps == [3.0]


@pytest.mark.anyio
async def test_interval_is_configurable() -> None:
    time = FakeTime()

    async with make_client(Recorder(ok()), time=time, request_interval=1.5) as client:
        await client.fetch_page("/tokyo/")
        await client.fetch_page("/osaka/")

    assert time.sleeps == [1.5]


@pytest.mark.anyio
async def test_concurrent_fetches_never_overlap() -> None:
    in_flight = 0
    peak = 0
    done: list[str] = []

    async def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await anyio.sleep(0.01)
        in_flight -= 1
        return ok()

    async with make_client(handler) as client:

        async def fetch(path: str) -> None:
            await client.fetch_page(path)
            done.append(path)

        async with anyio.create_task_group() as tg:
            for path in ("/tokyo/", "/osaka/", "/kyoto/"):
                tg.start_soon(fetch, path)

    assert sorted(done) == ["/kyoto/", "/osaka/", "/tokyo/"]
    assert peak == 1


# --- 3.2 cache ---------------------------------------------------------------


@pytest.mark.anyio
async def test_repeated_fetch_within_ttl_uses_cache() -> None:
    site = Recorder(ok())

    async with make_client(site) as client:
        first = await client.fetch_page("/tokyo/")
        second = await client.fetch_page("/tokyo/")

    assert len(site.requests) == 1
    assert second == first


@pytest.mark.anyio
async def test_fetch_after_ttl_hits_the_site_again() -> None:
    site = Recorder(ok())
    time = FakeTime()

    async with make_client(site, time=time) as client:
        await client.fetch_page("/tokyo/")
        time.now += 601
        await client.fetch_page("/tokyo/")

    assert len(site.requests) == 2


@pytest.mark.anyio
async def test_errors_are_not_cached() -> None:
    site = Recorder(httpx2.Response(503), ok())

    async with make_client(site) as client:
        with pytest.raises(UpstreamError):
            await client.fetch_page("/tokyo/")
        page = await client.fetch_page("/tokyo/")

    assert len(site.requests) == 2
    assert page.fetched_via == "direct"


@pytest.mark.anyio
async def test_zero_ttl_disables_cache() -> None:
    site = Recorder(ok())

    async with make_client(site, cache_ttl=0) as client:
        await client.fetch_page("/tokyo/")
        await client.fetch_page("/tokyo/")

    assert len(site.requests) == 2


@pytest.mark.anyio
async def test_oldest_entry_is_evicted_at_the_byte_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    size = len(zlib.compress(PAGE_HTML.encode()))
    monkeypatch.setattr(client_module, "CACHE_MAX_BYTES", 2 * size + size // 2)
    site = Recorder(ok())

    async with make_client(site) as client:
        for path in ("/a/", "/b/", "/c/", "/c/", "/b/", "/a/"):
            await client.fetch_page(path)

    assert [request.url.path for request in site.requests] == ["/a/", "/b/", "/c/", "/a/"]


@pytest.mark.anyio
async def test_a_compressible_page_is_kept_within_a_small_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    html = "<html>" + "a" * 100_000 + "</html>"
    monkeypatch.setattr(client_module, "CACHE_MAX_BYTES", 1000)
    site = Recorder(ok(html))

    async with make_client(site) as client:
        first = await client.fetch_page("/tokyo/")
        second = await client.fetch_page("/tokyo/")

    assert len(site.requests) == 1
    assert second == first


@pytest.mark.anyio
async def test_a_page_larger_than_the_budget_is_not_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(client_module, "CACHE_MAX_BYTES", 1)
    site = Recorder(ok())

    async with make_client(site) as client:
        first = await client.fetch_page("/tokyo/")
        second = await client.fetch_page("/tokyo/")

    assert len(site.requests) == 2
    assert second == first


@pytest.mark.anyio
async def test_an_expired_entry_releases_its_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    size = len(zlib.compress(PAGE_HTML.encode()))
    monkeypatch.setattr(client_module, "CACHE_MAX_BYTES", 2 * size)
    site, time = Recorder(ok()), FakeTime()

    async with make_client(site, time=time) as client:
        for path in ("/a/", "/b/"):
            await client.fetch_page(path)
        time.now += 601
        await client.fetch_page("/a/")  # expired: dropped, then fetched again
        await client.fetch_page("/c/")  # drops the oldest remaining entry, /b/
        await client.fetch_page("/a/")  # still cached
        await client.fetch_page("/c/")  # still cached

    assert [request.url.path for request in site.requests] == ["/a/", "/b/", "/a/", "/c/"]


@pytest.mark.anyio
async def test_concurrent_fetches_of_one_path_hit_the_site_once() -> None:
    site = Recorder(ok())

    async with make_client(site) as client, anyio.create_task_group() as tg:
        for _ in range(3):
            tg.start_soon(client.fetch_page, "/tokyo/")

    assert len(site.requests) == 1


# --- 4.1 solver fallback -----------------------------------------------------


@pytest.mark.anyio
async def test_solver_resolves_a_challenge() -> None:
    time = FakeTime()
    solver = Recorder(solved("<html lang='ja'>店舗</html>"))

    async with make_client(Recorder(challenge()), solver=solver, time=time) as client:
        page = await client.fetch_page("/tokyo/A1301/A130101/13002251/")

    assert page.fetched_via == "solver"
    assert page.html == "<html lang='ja'>店舗</html>"
    assert page.url == f"{BASE_URL}/solved/"
    [request] = solver.requests
    assert str(request.url) == f"{SOLVER_URL}/v1"
    assert json.loads(request.content) == {
        "cmd": "request.get",
        "url": f"{BASE_URL}/tokyo/A1301/A130101/13002251/",
        "maxTimeout": 60000,
    }
    assert time.sleeps == [3.0]  # the solver call is paced like any request


@pytest.mark.anyio
async def test_unchallenged_page_never_calls_the_solver() -> None:
    solver = Recorder(solved())

    async with make_client(Recorder(ok()), solver=solver) as client:
        page = await client.fetch_page("/tokyo/")

    assert page.fetched_via == "direct"
    assert solver.requests == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("reply", "cause"),
    [
        (
            httpx2.Response(500, json={"status": "error", "message": "Challenge not solved"}),
            "solver_failed",
        ),
        (httpx2.Response(200, json={"status": "ok", "message": ""}), "solver_failed"),
        (httpx2.Response(502, text="<html>Bad Gateway</html>"), "solver_failed"),
        (httpx2.ReadTimeout("solver timed out"), "solver_failed"),
        (httpx2.ConnectError("solver down"), "solver_failed"),
        (solved(CHALLENGE_HTML), "still_challenged"),
    ],
    ids=["error-status", "no-solution", "unreadable", "timeout", "unreachable", "still-challenged"],
)
async def test_solver_failures_are_blocked(reply: httpx2.Response | Exception, cause: str) -> None:
    async with make_client(Recorder(challenge()), solver=Recorder(reply)) as client:
        with pytest.raises(ChallengeBlockedError) as raised:
            await client.fetch_page("/tokyo/A1301/A130101/13002251/")

    assert "the solver" in str(raised.value)
    assert raised.value.cause == cause


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("mode", "expected"),
    [("off", False), ("solve", True), ("reuse", True)],
)
async def test_can_solve_only_with_a_configured_solver(mode: str, *, expected: bool) -> None:
    solver_url = None if mode == "off" else SOLVER_URL
    async with make_client(Recorder(ok()), solver_mode=mode, solver_url=solver_url) as client:
        assert client.can_solve is expected


@pytest.mark.anyio
async def test_solved_not_found() -> None:
    async with make_client(Recorder(challenge()), solver=Recorder(solved(status=404))) as client:
        with pytest.raises(NotFoundError):
            await client.fetch_page("/tokyo/missing/")


@pytest.mark.anyio
async def test_solved_server_error() -> None:
    async with make_client(Recorder(challenge()), solver=Recorder(solved(status=503))) as client:
        with pytest.raises(UpstreamError) as raised:
            await client.fetch_page("/tokyo/")

    assert raised.value.status == 503


# --- 4.2 clearance reuse -----------------------------------------------------


def clearance_cookies(value: str = "clear-1", *, expires: float = -1) -> list[Json]:
    return [
        cookie("cf_clearance", value, expires=expires),
        cookie("__cf_bm", "bm-1"),
        cookie("tracker", "other", domain=".example.com"),
    ]


@pytest.mark.anyio
async def test_reuse_replays_clearance_on_later_requests() -> None:
    site = Recorder(challenge(), ok())
    solver = Recorder(solved(cookies=clearance_cookies()))

    async with make_client(site, solver=solver, solver_mode="reuse") as client:
        await client.fetch_page("/tokyo/A1301/A130101/13002251/")
        page = await client.fetch_page("/tokyo/A1301/A130101/13002251/dtlrvwlst/")

    assert page.fetched_via == "direct"
    assert len(solver.requests) == 1
    replayed = site.requests[1]
    assert replayed.headers["user-agent"] == SOLVER_UA
    assert replayed.headers["cookie"] == "cf_clearance=clear-1; __cf_bm=bm-1"
    assert replayed.headers["accept-language"] == "ja"


@pytest.mark.anyio
async def test_challenged_clearance_is_dropped_and_solved_again() -> None:
    site = Recorder(challenge())
    solver = Recorder(
        solved(cookies=clearance_cookies("clear-1")),
        solved(cookies=clearance_cookies("clear-2")),
    )

    async with make_client(site, solver=solver, solver_mode="reuse") as client:
        await client.fetch_page("/a/")
        page = await client.fetch_page("/b/")
        clearance = client.clearance

    assert page.fetched_via == "solver"
    assert len(solver.requests) == 2
    assert "cf_clearance=clear-1" in site.requests[1].headers["cookie"]
    assert clearance is not None
    assert clearance.cookies["cf_clearance"] == "clear-2"


@pytest.mark.anyio
async def test_expired_clearance_is_not_sent() -> None:
    time = FakeTime()
    site = Recorder(challenge(), ok())
    expires = time.wall() + 100
    solver = Recorder(solved(cookies=clearance_cookies(expires=expires)))

    async with make_client(site, solver=solver, time=time, solver_mode="reuse") as client:
        await client.fetch_page("/a/")
        time.now += 101
        await client.fetch_page("/b/")
        clearance = client.clearance

    later = site.requests[1]
    assert later.headers["user-agent"].startswith("umai-mcp/")
    assert "cookie" not in later.headers
    assert clearance is None


@pytest.mark.anyio
async def test_clearance_without_expiry_uses_the_fallback_lifetime() -> None:
    time = FakeTime()
    solver = Recorder(solved(cookies=[cookie("cf_clearance", "c")]))

    async with make_client(
        Recorder(challenge()), solver=solver, time=time, solver_mode="reuse"
    ) as client:
        await client.fetch_page("/a/")
        clearance = client.clearance

    assert clearance is not None
    assert clearance.expires_at == time.now + client_module.CLEARANCE_FALLBACK_SECONDS


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("cookies", "user_agent"),
    [([cookie("tracker", "x", domain=".example.com")], SOLVER_UA), (clearance_cookies(), "")],
    ids=["no-tabelog-cookies", "no-user-agent"],
)
async def test_unusable_clearance_is_not_stored(cookies: list[Json], user_agent: str) -> None:
    solver = Recorder(solved(cookies=cookies, user_agent=user_agent))

    async with make_client(Recorder(challenge()), solver=solver, solver_mode="reuse") as client:
        await client.fetch_page("/a/")
        assert client.clearance is None


@pytest.mark.anyio
async def test_solve_mode_keeps_no_clearance() -> None:
    site = Recorder(challenge(), ok())
    solver = Recorder(solved(cookies=clearance_cookies()))

    async with make_client(site, solver=solver, solver_mode="solve") as client:
        await client.fetch_page("/a/")
        await client.fetch_page("/b/")
        assert client.clearance is None

    later = site.requests[1]
    assert later.headers["user-agent"].startswith("umai-mcp/")
    assert "cookie" not in later.headers


# --- 4.3 logging -------------------------------------------------------------


@pytest.mark.anyio
async def test_logs_outcomes_without_cookie_values() -> None:
    site = Recorder(challenge(), ok())
    solver = Recorder(solved(cookies=clearance_cookies("secret-clearance")))

    with capture_logs() as logs:
        async with make_client(site, solver=solver, solver_mode="reuse") as client:
            await client.fetch_page("/a/")
            await client.fetch_page("/b/")
            await client.fetch_page("/b/")

    events = [(entry["event"], entry.get("action") or entry.get("outcome")) for entry in logs]
    assert ("tabelog.solver", "solved") in events
    assert ("tabelog.clearance", "stored") in events
    assert ("tabelog.clearance", "used") in events
    assert ("tabelog.cache_hit", None) in events
    fetches = [entry for entry in logs if entry["event"] == "tabelog.fetch"]
    assert [entry["status"] for entry in fetches] == [403, 200]
    assert "secret-clearance" not in repr(logs)
    assert "bm-1" not in repr(logs)
    assert all("html" not in entry for entry in logs)


@pytest.mark.anyio
async def test_close_closes_both_clients() -> None:
    client = make_client(Recorder(ok()), solver=Recorder(solved()))

    await client.aclose()

    assert client.is_closed


# --- fetch_json and read_redirect (exact-location-names design D1) ---------------

SUGGESTIONS = json.loads((Path(__file__).parents[1] / "fixtures/json/suggestions.json").read_text())
SUGGEST_PATH = "/web-api/v1/search-suggestions/area?area=%E3%83%86%E3%82%B9%E3%83%881%E9%A7%85"
REDIRECT_PATH = (
    "/rst/rstsearch/?sa=%E4%B8%8A%E9%87%8E%E9%A7%85&area_id=1157&area_datatype=RailroadStation"
)


def json_answer(name: str) -> httpx2.Response:
    return httpx2.Response(200, json=SUGGESTIONS[name])


def redirect(location: str, status: int = 302) -> httpx2.Response:
    return httpx2.Response(status, headers={"location": location})


@pytest.mark.anyio
async def test_fetch_json_parses_suggestions_like_a_page() -> None:
    site = Recorder(json_answer("station"))

    async with make_client(site) as client:
        data = await client.fetch_json(SUGGEST_PATH)

    assert data == SUGGESTIONS["station"]
    [request] = site.requests
    assert request.url.raw_path.decode() == SUGGEST_PATH
    assert request.headers["accept-language"] == "ja"
    assert request.headers["user-agent"].startswith("umai-mcp/")


@pytest.mark.anyio
async def test_fetch_json_of_nothing_suggested_is_an_empty_list() -> None:
    async with make_client(Recorder(json_answer("nothing"))) as client:
        assert await client.fetch_json(SUGGEST_PATH) == {"suggestResult": []}


@pytest.mark.anyio
async def test_fetch_json_challenge_is_blocked_without_the_solver() -> None:
    def solver(_request: httpx2.Request) -> httpx2.Response:
        raise AssertionError  # pragma: no cover - never called

    async with make_client(Recorder(challenge()), solver=solver) as client:
        with pytest.raises(ChallengeBlockedError) as caught:
            await client.fetch_json(SUGGEST_PATH)

    assert caught.value.cause == "solver_failed"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (ok("<html>not json</html>"), ParseError),
        (challenge(), ChallengeBlockedError),
        (httpx2.Response(404, text=""), NotFoundError),
        (httpx2.Response(503, text=""), UpstreamError),
        (httpx2.ConnectError("down"), NetworkError),
    ],
)
async def test_fetch_json_errors(
    answer: httpx2.Response | Exception, error: type[Exception]
) -> None:
    async with make_client(Recorder(answer)) as client:
        with pytest.raises(error):
            await client.fetch_json(SUGGEST_PATH)


@pytest.mark.anyio
async def test_fetch_json_is_cached_paced_and_checks_robots() -> None:
    time = FakeTime()
    site = Recorder(json_answer("station"))

    async with make_client(site, time=time) as client:
        await client.fetch_json(SUGGEST_PATH)
        await client.fetch_json(SUGGEST_PATH)  # cached
        await client.fetch_page("/tokyo/")  # paced after the JSON request
        with pytest.raises(InvalidPathError):
            await client.fetch_json("/x_disallow_bot.json")

    assert len(site.requests) == 2
    assert time.sleeps == [3.0]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("location", "expected"),
    [
        (
            "https://tabelog.com/tokyo/A1311/A131101/R1157/rstLst/?vs=1&sa=%E4%B8%8A%E9%87%8E",
            "/tokyo/A1311/A131101/R1157/",
        ),
        ("https://tabelog.com/tokyo/C13114/C36655/rstLst/?vs=1", "/tokyo/C13114/C36655/"),
        ("/tokyo/C13114/rstLst/", "/tokyo/C13114/"),
        ("https://tabelog.com/tokyo/", "/tokyo/"),
    ],
)
async def test_read_redirect_returns_the_location_path(location: str, expected: str) -> None:
    site = Recorder(redirect(location), ok())

    async with make_client(site) as client:
        path = await client.read_redirect(REDIRECT_PATH)

    assert path == expected
    [request] = site.requests  # the target is not requested
    assert request.url.raw_path.decode() == REDIRECT_PATH


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (ok(), UpstreamError),
        (redirect("https://example.com/tokyo/"), UpstreamError),
        (redirect("https://tabelog.com.example.com/tokyo/"), UpstreamError),
        (challenge(), ChallengeBlockedError),
        (httpx2.Response(404, text=""), NotFoundError),
        (httpx2.Response(500, text=""), UpstreamError),
    ],
    ids=["200", "off-site", "look-alike", "challenge", "404", "500"],
)
async def test_read_redirect_errors(answer: httpx2.Response, error: type[Exception]) -> None:
    async with make_client(Recorder(answer)) as client:
        with pytest.raises(error):
            await client.read_redirect(REDIRECT_PATH)


@pytest.mark.anyio
async def test_read_redirect_is_paced_and_not_cached() -> None:
    time = FakeTime()
    site = Recorder(redirect("https://tabelog.com/tokyo/A1311/rstLst/"))

    async with make_client(site, time=time) as client:
        await client.read_redirect(REDIRECT_PATH)
        await client.read_redirect(REDIRECT_PATH)

    assert len(site.requests) == 2
    assert time.sleeps == [3.0]


# --- fetch_map (search-around-point design D6) --------------------------------

MAP_PATH = "/xml/rstmap?maxLat=35.005&minLat=34.995&maxLon=139.0075&minLon=138.9925&lst=20&pg=1"
MAP_XML = '<markers><srchinfo cnt="0" nextpg="" prevpg="" /></markers>'


@pytest.mark.anyio
async def test_fetch_map_returns_the_answer_as_a_page_and_caches_it() -> None:
    site = Recorder(ok(MAP_XML))

    async with make_client(site) as client:
        page = await client.fetch_map(MAP_PATH)
        again = await client.fetch_map(MAP_PATH)

    assert page.html == MAP_XML
    assert page.path == MAP_PATH
    assert again == page
    [request] = site.requests  # the second call came from the cache
    assert request.url.raw_path.decode() == MAP_PATH
    assert request.headers["accept-language"] == "ja"


@pytest.mark.anyio
async def test_fetch_map_logs_only_the_path_it_was_given() -> None:
    with capture_logs() as logs:
        async with make_client(Recorder(ok(MAP_XML))) as client:
            await client.fetch_map(MAP_PATH)

    assert [entry["path"] for entry in logs if entry["event"] == "tabelog.fetch"] == [MAP_PATH]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (challenge(), ChallengeBlockedError),
        (httpx2.Response(404, text=""), NotFoundError),
        (httpx2.Response(503, text=""), UpstreamError),
        (httpx2.ConnectError("down"), NetworkError),
    ],
)
async def test_fetch_map_errors(
    answer: httpx2.Response | Exception, error: type[Exception]
) -> None:
    async with make_client(Recorder(answer)) as client:
        with pytest.raises(error):
            await client.fetch_map(MAP_PATH)


@pytest.mark.anyio
async def test_fetch_map_challenge_is_not_retried_through_the_solver() -> None:
    def solver(_request: httpx2.Request) -> httpx2.Response:
        raise AssertionError  # pragma: no cover - never called

    async with make_client(Recorder(challenge()), solver=solver) as client:
        with pytest.raises(ChallengeBlockedError):
            await client.fetch_map(MAP_PATH)
