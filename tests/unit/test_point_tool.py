"""The `search_around_point` tool, end to end through the MCP client with a mocked site."""

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from structlog.testing import capture_logs

from umai_mcp.config import Settings
from umai_mcp.server import create_server
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.genre_store import GenreStore
from umai_mcp.tabelog.genres import BROAD
from umai_mcp.tabelog.models import PointSort
from umai_mcp.tabelog.parsers.genre_list import ListedGenre
from umai_mcp.tabelog.point import map_path, snapped_box

LATITUDE, LONGITUDE = 35.65862, 139.74543
PATH = map_path(
    snapped_box(LATITUDE, LONGITUDE, 500),
    sort=PointSort.STANDARD,
    page=1,
    category=None,
    budget_min=None,
    budget_max=None,
)
DETAILS_PAGE = "/tokyo/A1311/A131101/13000001/"
POINT = {"latitude": LATITUDE, "longitude": LONGITUDE}


def marker(number: int, lat: str = "35.6586", lng: str = "139.7454") -> str:
    return (
        f'<marker id="{13_000_000 + number}" rsturl="/tokyo/A1311/A131101/{13_000_000 + number}/" '
        f'rstname="Restaurant {number}" rstcat="ラーメン、居酒屋" rvwcnt="10" score="3.5" '
        'price_range1="－" price_range2="￥1,000～￥1,999" station_name="テスト1駅" '
        f'lat="{lat}" lng="{lng}" />'
    )


def xml(count: int, *markers: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        text=f'<markers><srchinfo cnt="{count}" nextpg="" prevpg="" />{"".join(markers)}</markers>',
    )


async def no_sleep(_seconds: float) -> None:
    return None


def served(
    requests: list[str], answers: dict[str, httpx2.Response]
) -> Callable[[Settings], TabelogClient]:
    def serve(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        requests.append(path)
        return answers.get(path, httpx2.Response(404, text=""))

    def make(settings: Settings) -> TabelogClient:
        return TabelogClient(settings, transport=httpx2.MockTransport(serve), sleep=no_sleep)

    return make


async def call(
    arguments: dict[str, Any],
    answers: dict[str, httpx2.Response],
    requests: list[str] | None = None,
) -> CallToolResult:
    server = create_server(Settings(), served([] if requests is None else requests, answers))
    async with Client(server) as client:
        return await client.call_tool("search_around_point", arguments)


def error_of(result: CallToolResult) -> dict[str, object]:
    assert result.is_error
    [content] = result.content
    assert isinstance(content, TextContent)
    return json.loads(content.text)


@pytest.mark.anyio
async def test_the_tool_is_published_with_ranges_and_the_guidance() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    tool = tools["search_around_point"]
    assert tool.input_schema["required"] == ["latitude", "longitude"]
    arguments = tool.input_schema["properties"]
    assert (arguments["latitude"]["minimum"], arguments["latitude"]["maximum"]) == (-90, 90)
    assert (arguments["longitude"]["minimum"], arguments["longitude"]["maximum"]) == (-180, 180)
    assert (arguments["distance"]["minimum"], arguments["distance"]["maximum"]) == (100, 5000)
    assert arguments["distance"]["default"] == 500
    assert arguments["sort"]["enum"] == ["standard", "ranking"]
    assert arguments["category"]["anyOf"][0]["enum"] == [
        "restaurant",
        "ramen",
        "cafe_sweets",
        "bar",
        "ryokan",
        "other",
    ]
    assert 3000 in arguments["budget_min"]["anyOf"][0]["enum"]
    assert tool.output_schema is not None
    assert {"total", "restaurants", "page", "last_page"} <= set(tool.output_schema["properties"])
    assert "distance_m" in str(tool.output_schema)


@pytest.mark.anyio
async def test_the_description_says_where_coordinates_come_from_and_what_the_results_are() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    description = tools["search_around_point"].description or ""
    for words in (
        "location tool",
        "ask the user",
        "never guess",
        "widen `distance`",
        "any coordinates",
        "`search_restaurants`",
        "`distance_m`",
        "beyond",
        "not nearest first",
        "dense area",
        "`distance` 100",
        "offer the user a wider distance",
    ):
        assert words in description
    for word in ("cloudflare", "solver", "challenge", "captcha"):
        assert word not in description.lower()


@pytest.mark.anyio
async def test_a_search_returns_the_area_total_and_each_restaurants_distance() -> None:
    requests: list[str] = []
    answers = {PATH: xml(265, marker(1), marker(2, lat="35.6631"))}

    result = await call(POINT, answers, requests)

    assert not result.is_error
    outcome = result.structured_content
    assert (outcome["total"], outcome["page"], outcome["last_page"]) == (265, 1, 14)
    first, second = outcome["restaurants"]
    assert (first["id"], first["name"]) == ("13000001", "Restaurant 1")
    assert first["distance_m"] < 50
    assert 480 <= second["distance_m"] <= 520
    assert first["genres"] == ["ラーメン", "居酒屋"]
    assert first["dinner_budget"] == "¥1,000~¥1,999"
    assert first["lunch_budget"] is None
    assert requests == [PATH]


@pytest.mark.anyio
async def test_the_site_is_sent_only_the_snapped_area() -> None:
    requests: list[str] = []

    await call(POINT, {PATH: xml(0)}, requests)

    assert "35.6586" not in requests[0]
    assert "139.7454" not in requests[0]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("arguments", "fields"),
    [
        ({"latitude": 200, "longitude": 139.0}, ["latitude"]),
        ({"latitude": 35.0, "longitude": "139.0"}, ["longitude"]),
        ({"latitude": True, "longitude": 139.0}, ["latitude"]),
        ({"latitude": 10**400, "longitude": 139.0}, ["latitude"]),
        ({"latitude": 35.0, "longitude": -(10**400)}, ["longitude"]),
        ({"latitude": 35.0, "longitude": 139.0, "distance": 50}, ["distance"]),
        ({"latitude": 35.0, "longitude": 139.0, "page": 0}, ["page"]),
        ({"latitude": 35.0, "longitude": 139.0, "budget_min": 4500}, ["budget_min"]),
        (
            {"latitude": 35.0, "longitude": 139.0, "budget_min": 5000, "budget_max": 3000},
            ["budget_min", "budget_max"],
        ),
    ],
)
async def test_invalid_arguments_name_the_field_and_send_no_request(
    arguments: dict[str, Any], fields: list[str]
) -> None:
    requests: list[str] = []

    result = await call(arguments, {}, requests)

    assert error_of(result) == {"error": "invalid_query", "fields": fields}
    assert requests == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "arguments", [{"sort": "review_count"}, {"sort": "new_open"}, {"category": "udon"}]
)
async def test_values_the_schema_does_not_list_are_invalid_queries(
    arguments: dict[str, Any],
) -> None:
    result = await call(POINT | arguments, {})

    payload = error_of(result)
    assert payload["error"] == "invalid_query"
    assert payload["fields"] == list(arguments)


@pytest.mark.anyio
async def test_an_error_and_the_logs_hold_no_coordinate() -> None:
    with capture_logs() as logs:
        result = await call(POINT | {"distance": 50}, {})

    text = json.dumps(error_of(result)) + repr(logs)
    assert "35.65862" not in text
    assert "139.74543" not in text
    assert any(entry["event"] == "point_search.failed" for entry in logs)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (
            httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment..."),
            "tabelog_blocked",
        ),
        (httpx2.Response(200, text="<html lang='ja'>メンテナンス中</html>"), "tabelog_unavailable"),
        (httpx2.Response(503, text=""), "tabelog_unavailable"),
        (httpx2.ConnectError("down"), "tabelog_unreachable"),
    ],
)
async def test_access_failures_are_reported_with_codes(
    answer: httpx2.Response | Exception, code: str
) -> None:
    def serve(_request: httpx2.Request) -> httpx2.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    server = create_server(
        Settings(),
        lambda settings: TabelogClient(
            settings, transport=httpx2.MockTransport(serve), sleep=no_sleep
        ),
    )
    async with Client(server) as client:
        result = await client.call_tool("search_around_point", POINT)

    assert error_of(result) == {"error": code}


@pytest.mark.anyio
async def test_a_page_past_the_end_is_an_invalid_page() -> None:
    page_30 = map_path(
        snapped_box(LATITUDE, LONGITUDE, 500),
        sort=PointSort.STANDARD,
        page=30,
        category=None,
        budget_min=None,
        budget_max=None,
    )
    requests: list[str] = []

    result = await call(
        POINT | {"page": 30}, {PATH: xml(265, marker(1)), page_30: xml(0)}, requests
    )

    assert error_of(result) == {"error": "invalid_query", "fields": ["page"]}
    assert requests == [page_30, PATH]


@pytest.mark.anyio
async def test_a_restaurant_listed_around_a_point_has_its_details_fallback() -> None:
    blocked = httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment...")
    answers = {PATH: xml(1, marker(1)), DETAILS_PAGE: blocked}
    server = create_server(Settings(), served([], answers))
    async with Client(server) as client:
        await client.call_tool("search_around_point", POINT)
        details = await client.call_tool("get_restaurant_details", {"restaurant": "13000001"})

    reply = details.structured_content
    assert not details.is_error
    assert reply["status"] == "partial"
    assert reply["summary"]["name"] == "Restaurant 1"
    assert "distance_m" not in reply["summary"]


# --- genres ------------------------------------------------------------------------------

GENRE_LISTS = {
    "RC": [("ジャンル甲", "RC01"), ("ジャンル乙", "RC02")],
    "MC": [],
    "SC": [],
    "BC": [],
    "YC": [],
    "ZZ": [("ジャンル乙", "ZZ01")],
    "RC01": [("ジャンル丙", "RC0101")],
    "RC02": [],
    "ZZ01": [],
    "RC0101": [("ジャンル丁", "RC010101")],
}


def learnt(data_dir: Path, *, skip: tuple[str, ...] = ()) -> None:
    """Fill the genre store of `data_dir` with invented lists, as a finished crawl leaves it."""
    store = GenreStore.open(data_dir)
    for key, items in GENRE_LISTS.items():
        if key not in skip:
            depth = 0 if key in BROAD else (1 if len(key) == 4 else 2)
            listed = [ListedGenre(name=name, code=code) for name, code in items]
            store.replace_list(key, depth, listed, time.time())
    store.close()


async def genre_call(
    arguments: dict[str, Any], data_dir: Path, answers: dict[str, httpx2.Response] | None = None
) -> tuple[CallToolResult, list[str]]:
    requests: list[str] = []
    settings = Settings(data_dir=data_dir, genre_mode="lazy")
    async with Client(create_server(settings, served(requests, answers or {}))) as client:
        return await client.call_tool("search_around_point", arguments), requests


def genre_path(*codes: str) -> str:
    box = snapped_box(LATITUDE, LONGITUDE, 500)
    return map_path(
        box,
        sort=PointSort.STANDARD,
        page=1,
        category=None,
        budget_min=None,
        budget_max=None,
        genre_codes=codes,
    )


@pytest.mark.anyio
async def test_a_genre_search_returns_the_results_of_the_genres_codes(tmp_path: Path) -> None:
    learnt(tmp_path)
    answers = {genre_path("RC", "RC01", "RC0101", "RC010101"): xml(4, marker(1))}

    result, requests = await genre_call({**POINT, "genre": "ジャンル丁"}, tmp_path, answers)

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["total"] == 4
    assert result.structured_content["note"] is None
    assert requests == list(answers)


@pytest.mark.anyio
async def test_a_genre_that_is_not_in_the_tree_says_where_the_names_are(tmp_path: Path) -> None:
    learnt(tmp_path)

    result, requests = await genre_call({**POINT, "genre": "ジャンル壬"}, tmp_path)

    assert error_of(result) == {"error": "genre_not_found", "use": "list_genres"}
    assert requests == []


@pytest.mark.anyio
async def test_an_ambiguous_genre_gives_its_alternatives(tmp_path: Path) -> None:
    learnt(tmp_path)

    result, requests = await genre_call({**POINT, "genre": "ジャンル乙"}, tmp_path)

    payload = error_of(result)
    assert payload["error"] == "genre_ambiguous"
    assert payload["alternatives"] == [
        {"name": "ジャンル乙", "parent": "restaurant"},
        {"name": "ジャンル乙", "parent": "other"},
    ]
    assert requests == []


@pytest.mark.anyio
async def test_a_genre_in_a_list_not_learnt_yet_is_loading_with_the_progress(
    tmp_path: Path,
) -> None:
    learnt(tmp_path, skip=("RC0101",))

    result, requests = await genre_call({**POINT, "genre": "ジャンル丁"}, tmp_path)

    payload = error_of(result)
    assert payload["error"] == "genres_loading"
    assert payload["progress"] == {"lists_stored": 9, "lists_known": 10}
    assert [r for r in requests if "/rstmap" in r] == []  # no search was sent
    assert any("list_category" in r for r in requests)  # the crawl started at the genre use


@pytest.mark.anyio
async def test_a_genre_that_disagrees_with_the_category_is_an_invalid_genre(
    tmp_path: Path,
) -> None:
    learnt(tmp_path)

    result, requests = await genre_call(
        {**POINT, "genre": "ジャンル丁", "category": "ramen"}, tmp_path
    )

    assert error_of(result) == {"error": "invalid_query", "fields": ["genre"]}
    assert requests == []


@pytest.mark.anyio
@pytest.mark.parametrize("genre", ["", "   ", True, 123, ["ジャンル丁"], {"name": "ジャンル丁"}])
async def test_a_genre_that_is_not_a_name_is_an_invalid_genre(
    tmp_path: Path, genre: object
) -> None:
    learnt(tmp_path)

    result, requests = await genre_call({**POINT, "genre": genre}, tmp_path)

    assert error_of(result) == {"error": "invalid_query", "fields": ["genre"]}
    assert requests == []


@pytest.mark.anyio
async def test_a_genre_that_disagrees_with_the_category_starts_no_crawl(tmp_path: Path) -> None:
    learnt(tmp_path, skip=("RC0101",))  # a list is missing: a crawl is due

    result, requests = await genre_call(
        {**POINT, "genre": "ジャンル丙", "category": "ramen"}, tmp_path
    )

    assert error_of(result) == {"error": "invalid_query", "fields": ["genre"]}
    assert requests == []


@pytest.mark.anyio
async def test_a_genre_from_a_stale_list_says_so_in_the_answer(tmp_path: Path) -> None:
    store = GenreStore.open(tmp_path)
    for key, items in GENRE_LISTS.items():
        depth = 0 if key in BROAD else (1 if len(key) == 4 else 2)
        listed = [ListedGenre(name=name, code=code) for name, code in items]
        store.replace_list(key, depth, listed, time.time() - 200 * 86_400)
    store.close()
    answers = {genre_path("RC", "RC01", "RC0101"): xml(4, marker(1))}

    result, _ = await genre_call({**POINT, "genre": "ジャンル丙"}, tmp_path, answers)

    assert result.structured_content is not None
    assert "refreshed" in str(result.structured_content["note"])


@pytest.mark.anyio
async def test_list_genres_returns_the_names_with_their_parents(tmp_path: Path) -> None:
    learnt(tmp_path)

    async with Client(create_server(Settings(data_dir=tmp_path, genre_mode="lazy"))) as client:
        result = await client.call_tool("list_genres", {})

    assert not result.is_error
    assert result.structured_content is not None
    names = [(g["name"], g["parent"]) for g in result.structured_content["genres"]]
    assert names == [
        ("ジャンル甲", "restaurant"),
        ("ジャンル丙", "ジャンル甲"),
        ("ジャンル丁", "ジャンル丙"),
        ("ジャンル乙", "restaurant"),
        ("ジャンル乙", "other"),
    ]
    assert result.structured_content["complete"] is True
    assert "RC01" not in str(result.structured_content)


@pytest.mark.anyio
async def test_list_genres_before_anything_is_learnt_is_loading(tmp_path: Path) -> None:
    requests: list[str] = []
    settings = Settings(data_dir=tmp_path, genre_mode="lazy")

    async with Client(create_server(settings, served(requests, {}))) as client:
        result = await client.call_tool("list_genres", {})

    payload = error_of(result)
    assert payload["error"] == "genres_loading"
    assert payload["progress"] == {"lists_stored": 0, "lists_known": 6}


@pytest.mark.anyio
async def test_the_tools_are_described_with_the_genre_guidance() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    around = tools["search_around_point"].description or ""
    for words in ("`list_genres`", "several categories", "1,200", "`genre_ambiguous`"):
        assert words in around
    listing = tools["list_genres"].description or ""
    for words in ("`search_around_point`", "`search_restaurants`", "once per conversation"):
        assert words in listing
    for description in (around, listing):
        for word in ("cloudflare", "solver", "challenge", "captcha"):
            assert word not in description.lower()
    assert "genre" in tools["search_around_point"].input_schema["properties"]
    assert tools["list_genres"].input_schema.get("properties", {}) == {}


@pytest.mark.anyio
async def test_the_point_description_routes_and_states_its_limits() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    description = " ".join((tools["search_around_point"].description or "").split())
    for fact in (
        "place tree",
        "`search_restaurants`",
        "`meal`",
        "`radius`",
        "`review_count`",
        "`new_open`",
        "from 100 to 5000 metres",
        "not a circle",
        "beyond `distance`",
        "not nearest first",
        "`list_genres`",
        "slugs",
        "never converted",
        "landmark, an address or a shop needs no question",
    ):
        assert fact in description
    assert "which also takes a genre" not in description
    for word in ("cloudflare", "solver", "challenge", "captcha"):
        assert word not in description.lower()
