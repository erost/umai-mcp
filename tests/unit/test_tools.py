"""The MCP tools, through an in-memory MCP client."""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx2
import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from structlog.testing import capture_logs

from umai_mcp.config import Settings
from umai_mcp.server import create_server
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import TabelogError
from umai_mcp.tabelog.resolver import REDIRECT_PATH, SUGGEST_PATH
from umai_mcp.tools.search import error_text as search_error_text

SITE = "https://tabelog.com"
TOKYO = ("/tokyo/", "東京都")
UENO_AREA = ("/tokyo/A1311/", "上野・浅草・日暮里")
UENO = ("/tokyo/A1311/A131101/", "上野・御徒町・湯島")


def crumbs(trail: list[tuple[str, str]], current: str) -> str:
    links = "".join(
        f'<li class="c-breadcrumbs__item"><a href="{SITE}{href}">{name}</a></li>'
        for href, name in trail
    )
    return (
        '<ol class="c-breadcrumbs c-breadcrumbs--mappin">'
        f'{links}<li class="c-breadcrumbs__item is-current"><span>{current}</span></li></ol>'
    )


def location_page(
    trail: list[tuple[str, str]], current: str, children: list[tuple[str, str]]
) -> str:
    links = "".join(
        f'<li class="list-balloon__list-item"><a href="{SITE}{href}">{name}</a></li>'
        for href, name in children
    )
    return (
        "<html><head><title>グルメ</title></head><body>"
        f'<div id="js-leftnavi-area-balloon">{crumbs(trail, current)}<ul>{links}</ul></div>'
        "</body></html>"
    )


def restaurant_page(total: int) -> str:
    return (
        "<html><head><title>一覧</title></head><body>"
        f"{crumbs([TOKYO, UENO_AREA, UENO], '上野駅')}"
        f'<div class="c-page-count">1~1 件を表示 / 全 {total} 件</div>'
        '<div class="js-rstlist-info"><div class="list-rst" data-rst-id="13000001">'
        f'<a class="list-rst__rst-name-target" href="{SITE}/tokyo/A1311/A131101/13000001/">'
        "Restaurant 1</a></div></div></body></html>"
    )


UENO_STATION = "/tokyo/A1311/A131101/R1157/"


def suggest(text: str) -> str:
    return f"{SUGGEST_PATH}?{urlencode({'area': text})}"


def suggestions(*entries: tuple[str, str, str]) -> httpx2.Response:
    result = [
        {"name": n, "type": t, "typeId": i, "latitude": 0, "longitude": 0} for n, t, i in entries
    ]
    return httpx2.Response(200, json={"suggestResult": result})


def redirect_from(name: str, type_: str, type_id: str) -> str:
    return f"{REDIRECT_PATH}?{urlencode({'sa': name, 'area_id': type_id, 'area_datatype': type_})}"


UENO_SUGGESTED = ("上野駅", "RailroadStation", "1157")
TOWNS = [(f"本町(東京都 区{n})", "Town", f"9000{n}") for n in range(1, 5)]
NAMES: dict[str, Answer] = {
    suggest("上野駅"): suggestions(UENO_SUGGESTED),
    redirect_from(*UENO_SUGGESTED): httpx2.Response(
        302, headers={"location": f"{SITE}{UENO_STATION}rstLst/?vs=1"}
    ),
    suggest("本町"): suggestions(*TOWNS),
    suggest("ほげほげ"): suggestions(),
}
PAGES = {
    "/tokyo/": location_page([], "東京都", [("/tokyo/A1311/", "上野・浅草・日暮里")]),
    "/tokyo/A1311/": location_page(
        [TOKYO], "上野・浅草・日暮里", [("/tokyo/A1311/A131101/", "上野・御徒町・湯島")]
    ),
    "/tokyo/A1311/A131101/": location_page(
        [TOKYO, UENO_AREA],
        "上野・御徒町・湯島",
        [
            ("/tokyo/A1311/A131101/R1157/rstLst/", "上野駅"),
            ("/tokyo/A1311/A131101/R1937/rstLst/", "御徒町駅"),
        ],
    ),
    UENO_STATION: restaurant_page(1_676),
    "/tokyo/A1311/A131101/R1157/rstLst/yakitori/": restaurant_page(42),
}


async def no_sleep(_seconds: float) -> None:
    return None


type Answer = httpx2.Response | Exception


def factory(
    requests: list[str], answers: Mapping[str, Answer] | None = None
) -> Callable[[Settings], TabelogClient]:
    """Serve `PAGES`, except the paths in `answers`, answered as given (or raised)."""

    def serve(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        requests.append(path)
        answer = (NAMES | dict(answers or {})).get(path)
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return answer
        if path not in PAGES:
            return httpx2.Response(404, text="")
        return httpx2.Response(200, text=PAGES[path])

    def make(settings: Settings) -> TabelogClient:
        return TabelogClient(settings, transport=httpx2.MockTransport(serve), sleep=no_sleep)

    return make


def error_text(result: CallToolResult) -> str:
    assert result.is_error
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


async def call(
    name: str,
    arguments: dict[str, Any],
    requests: list[str] | None = None,
    answers: Mapping[str, Answer] | None = None,
) -> CallToolResult:
    server = create_server(Settings(), factory([] if requests is None else requests, answers))
    async with Client(server) as client:
        return await client.call_tool(name, arguments)


@pytest.mark.anyio
async def test_both_tools_are_listed_with_enum_schemas() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    assert set(tools) == {"search_restaurants", "find_locations"}
    search = tools["search_restaurants"]
    assert "恵比寿駅" in (search.description or "")
    schema = str(search.input_schema)
    assert "yakitori" in schema
    assert "tokyo" in schema
    assert "ranking" in schema
    assert search.output_schema is not None
    assert {"status", "criteria"} <= set(search.output_schema["properties"])
    assert search.output_schema["$defs"]["SearchStatus"]["enum"] == ["complete", "partial"]
    arguments = search.input_schema["properties"]
    assert "yakitori" in arguments["genre"]["anyOf"][0]["enum"]
    assert arguments["sort"]["enum"] == ["standard", "ranking", "review_count", "new_open"]
    assert arguments["sort"]["default"] == "standard"
    assert search.input_schema["required"] == ["prefecture"]
    assert arguments["kind"]["anyOf"][0]["enum"] == [
        "prefecture",
        "area",
        "sub_area",
        "city",
        "town",
        "station",
    ]
    assert "other_matches" not in search.output_schema["properties"]
    description = search.description or ""
    for words in ("location_ambiguous", "location_not_found", "ask the user", "`name`", "`kind`"):
        assert words in description
    assert tools["find_locations"].output_schema is not None


@pytest.mark.anyio
async def test_search_restaurants_by_station_name() -> None:
    requests: list[str] = []
    result = await call(
        "search_restaurants", {"prefecture": "tokyo", "location": "上野駅"}, requests
    )

    assert not result.is_error
    outcome = result.structured_content
    assert outcome["status"] == "complete"
    assert outcome["criteria"] == {
        "requested": {"genre": None, "sort": "standard"},
        "applied": {"genre": None, "sort": "standard"},
    }
    assert outcome["total"] == 1_676
    assert [r["name"] for r in outcome["restaurants"]] == ["Restaurant 1"]
    location = outcome["location"]
    assert (location["kind"], location["code"], location["name"]) == ("station", "R1157", "上野駅")
    assert location["sub_area"] == {"code": "A131101", "name": "上野・御徒町・湯島"}
    assert location["area"] == {"code": "A1311", "name": "上野・浅草・日暮里"}
    assert requests[-1] == UENO_STATION


@pytest.mark.anyio
async def test_search_restaurants_without_a_solver_is_partial() -> None:
    requests: list[str] = []
    result = await call(
        "search_restaurants",
        {"prefecture": "tokyo", "location": "上野駅", "genre": "yakitori", "sort": "ranking"},
        requests,
    )

    assert not result.is_error
    outcome = result.structured_content
    assert outcome["status"] == "partial"
    assert outcome["criteria"] == {
        "requested": {"genre": "yakitori", "sort": "ranking"},
        "applied": {"genre": None, "sort": "standard"},
    }
    assert outcome["total"] == 1_676
    assert requests[-1] == UENO_STATION
    assert not any("rstLst/yakitori" in path for path in requests)
    # Nothing technical in the answer: no solver, Cloudflare or challenge.
    text = str(outcome).lower()
    assert not any(word in text for word in ("solver", "cloudflare", "challenge", "cause"))


@pytest.mark.anyio
@pytest.mark.parametrize(
    "arguments",
    [{"genre": "pizza/2"}, {"genre": "lunch"}, {"sort": "price"}, {"prefecture": "tokio"}],
)
async def test_search_restaurants_rejects_values_it_does_not_know(
    arguments: dict[str, str],
) -> None:
    requests: list[str] = []
    result = await call("search_restaurants", {"prefecture": "tokyo", **arguments}, requests)

    [field] = arguments
    assert error_text(result) == f'{{"error": "invalid_query", "fields": ["{field}"]}}'
    assert result.structured_content is None
    assert requests == []


@pytest.mark.anyio
async def test_search_restaurants_name_and_codes_is_an_invalid_query() -> None:
    result = await call(
        "search_restaurants", {"prefecture": "tokyo", "location": "上野駅", "area": "A1311"}
    )

    assert json.loads(error_text(result)) == {
        "error": "invalid_query",
        "fields": ["location", "area"],
    }


@pytest.mark.anyio
async def test_search_restaurants_kind_without_a_location_is_an_invalid_query() -> None:
    result = await call("search_restaurants", {"prefecture": "tokyo", "kind": "station"})

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": ["kind"]}


CHALLENGE = (
    Path(__file__).parents[1] / "fixtures" / "html" / "cloudflare_challenge.html"
).read_text()
UENO_YAKITORI = "/tokyo/A1311/A131101/R1157/rstLst/yakitori/"
SEARCH_UENO = {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1157"}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "text"),
    [
        (httpx2.ConnectError("connection refused"), '{"error": "tabelog_unreachable"}'),
        (httpx2.Response(503, text=""), '{"error": "tabelog_unavailable"}'),
        (
            httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text=CHALLENGE),
            '{"error": "tabelog_blocked"}',
        ),
        (httpx2.Response(404, text=""), '{"error": "location_not_found", "alternatives": []}'),
    ],
    ids=["network", "server-error", "blocked", "not-found"],
)
async def test_failed_searches_are_reported_with_codes(answer: Answer, text: str) -> None:
    with capture_logs() as logs:
        result = await call("search_restaurants", SEARCH_UENO, answers={UENO_STATION: answer})

    assert error_text(result) == text
    assert result.structured_content is None
    [failed] = [entry for entry in logs if entry["event"] == "search.failed"]
    assert failed["log_level"] == "warning"
    assert failed["code"] == json.loads(text)["error"]
    assert UENO_STATION in str(failed["detail"])  # the detail stays in the log


@pytest.mark.anyio
async def test_an_ambiguous_name_lists_its_alternatives() -> None:
    requests: list[str] = []
    result = await call("search_restaurants", {"prefecture": "tokyo", "location": "本町"}, requests)

    assert json.loads(error_text(result)) == {
        "error": "location_ambiguous",
        "alternatives": [{"name": name, "kind": "town"} for name, _, _ in TOWNS],
    }
    assert '"本町(東京都 区1)"' in error_text(result)  # Japanese as is, not escaped
    assert requests == [suggest("本町")]  # no restaurant page


@pytest.mark.anyio
async def test_a_name_not_found() -> None:
    result = await call("search_restaurants", {"prefecture": "tokyo", "location": "ほげほげ"})

    assert error_text(result) == '{"error": "location_not_found", "alternatives": []}'


def test_an_unlisted_error_is_reported_as_unavailable() -> None:
    assert search_error_text(TabelogError("/tokyo/", "something new")) == (
        '{"error": "tabelog_unavailable"}'
    )


@pytest.mark.anyio
async def test_find_locations_browses_areas_and_stations() -> None:
    areas = await call("find_locations", {"prefecture": "tokyo"})
    stations = await call("find_locations", {"prefecture": "tokyo", "name": "上野駅"})

    assert [a["code"] for a in areas.structured_content["locations"]] == ["A1311"]
    assert areas.structured_content["locations"][0]["kind"] == "area"
    found = stations.structured_content["locations"][0]
    assert (found["code"], found["name"]) == ("R1157", "上野駅")
    assert found["sub_area"]["code"] == "A131101"
    assert stations.structured_content["incomplete"] is False


@pytest.mark.anyio
async def test_find_locations_lists_the_stations_of_a_sub_area() -> None:
    server = create_server(Settings(), factory([]))
    async with Client(server) as client:
        await client.call_tool("find_locations", {"prefecture": "tokyo", "parent": "A1311"})
        result = await client.call_tool(
            "find_locations", {"prefecture": "tokyo", "parent": "A131101"}
        )

    assert [s["name"] for s in result.structured_content["locations"]] == ["上野駅", "御徒町駅"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"prefecture": "tokio"}, "tokio"),
        ({"prefecture": "tokyo", "name": "上野", "parent": "A1311"}, "not both"),
        ({"prefecture": "tokyo", "parent": "A131199"}, "list its parent first"),
    ],
)
async def test_find_locations_errors(arguments: dict[str, str], message: str) -> None:
    requests: list[str] = []
    result = await call("find_locations", arguments, requests)

    assert result.is_error
    assert message in error_text(result)
    assert requests == []
