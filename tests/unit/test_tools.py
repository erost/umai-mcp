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
from umai_mcp.tools.errors import error_text as search_error_text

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


def json_answer(data: object) -> httpx2.Response:
    return httpx2.Response(200, json=data)


UENO_SUGGESTED = ("上野駅", "RailroadStation", "1157")
KAMIYACHO = ("神谷町駅", "RailroadStation", "2744")
TOWNS = [(f"本町(東京都 区{n})", "Town", f"9000{n}") for n in range(1, 5)]
NAMES: dict[str, Answer] = {
    suggest("上野駅"): suggestions(UENO_SUGGESTED),
    redirect_from(*UENO_SUGGESTED): httpx2.Response(
        302, headers={"location": f"{SITE}{UENO_STATION}rstLst/?vs=1"}
    ),
    suggest("本町"): suggestions(*TOWNS),
    suggest("ほげほげ"): suggestions(),
    suggest("神谷町駅"): suggestions(KAMIYACHO),
    redirect_from(*KAMIYACHO): httpx2.Response(
        302, headers={"location": f"{SITE}/tokyo/A1307/A130704/R2744/rstLst/?vs=1"}
    ),
    "/web-api/v1/area1-list?prefectureId=13": json_answer(
        {"area1List": [{"name": "上野・浅草・日暮里", "code": "A1311"}]}
    ),
    "/web-api/v1/area2-list?area1Code=A1311": json_answer(
        {"area2List": [{"name": "上野・御徒町・湯島", "code": "A131101"}]}
    ),
    "/web-api/v1/station-list?area2Code=A131101": json_answer(
        {"stationList": [{"name": "上野駅", "code": 1157}, {"name": "御徒町駅", "code": 1937}]}
    ),
}
PAGES = {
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

    assert set(tools) == {
        "search_restaurants",
        "find_locations",
        "get_restaurant_details",
        "list_genres",
        "search_around_point",
    }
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
        "requested": {"genre": None, "sort": "standard", **UNSET},
        "applied": {"genre": None, "sort": "standard", **UNSET},
    }
    assert outcome["total"] == 1_676
    assert (outcome["page"], outcome["last_page"]) == (1, 60)  # 84 pages, capped at 60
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
        "requested": {"genre": "yakitori", "sort": "ranking", **UNSET},
        "applied": {"genre": None, "sort": "standard", **UNSET},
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
async def test_find_locations_browses_the_areas_of_a_prefecture() -> None:
    requests: list[str] = []
    result = await call("find_locations", {"prefecture": "tokyo"}, requests)

    [area] = result.structured_content["locations"]
    assert (area["kind"], area["code"], area["name"]) == ("area", "A1311", "上野・浅草・日暮里")
    assert requests == ["/web-api/v1/area1-list?prefectureId=13"]


@pytest.mark.anyio
async def test_find_locations_browses_the_stations_of_a_sub_area() -> None:
    result = await call("find_locations", {"prefecture": "tokyo", "parent": "A131101"})

    stations = result.structured_content["locations"]
    assert [(s["code"], s["name"]) for s in stations] == [
        ("R1157", "上野駅"),
        ("R1937", "御徒町駅"),
    ]
    assert stations[0]["sub_area"] == {"code": "A131101", "name": "上野・御徒町・湯島"}
    assert stations[0]["area"] == {"code": "A1311", "name": "上野・浅草・日暮里"}


@pytest.mark.anyio
async def test_find_locations_name_lookup() -> None:
    requests: list[str] = []
    result = await call("find_locations", {"prefecture": "tokyo", "name": "神谷町駅"}, requests)

    [station] = result.structured_content["locations"]
    assert (station["kind"], station["code"], station["name"]) == ("station", "R2744", "神谷町駅")
    assert station["sub_area"]["code"] == "A130704"
    assert station["area"]["code"] == "A1307"
    assert requests == [suggest("神谷町駅"), redirect_from(*KAMIYACHO)]


@pytest.mark.anyio
async def test_find_locations_ambiguous_name() -> None:
    result = await call("find_locations", {"prefecture": "tokyo", "name": "本町"})

    assert json.loads(error_text(result)) == {
        "error": "location_ambiguous",
        "alternatives": [{"name": name, "kind": "town"} for name, _, _ in TOWNS],
    }
    assert result.structured_content is None


@pytest.mark.anyio
async def test_find_locations_name_not_found() -> None:
    with capture_logs() as logs:
        result = await call("find_locations", {"prefecture": "tokyo", "name": "ほげほげ"})

    assert error_text(result) == '{"error": "location_not_found", "alternatives": []}'
    assert [e["code"] for e in logs if e["event"] == "locations.failed"] == ["location_not_found"]


@pytest.mark.anyio
async def test_both_tools_agree_on_a_name() -> None:
    found = await call("find_locations", {"prefecture": "tokyo", "name": "本町"})
    searched = await call("search_restaurants", {"prefecture": "tokyo", "location": "本町"})

    assert error_text(found) == error_text(searched)


@pytest.mark.anyio
async def test_find_locations_kind_narrows_a_name() -> None:
    result = await call(
        "find_locations", {"prefecture": "tokyo", "name": "本町(東京都 区2)", "kind": "station"}
    )

    assert json.loads(error_text(result))["error"] == "location_not_found"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("arguments", "fields"),
    [
        ({"prefecture": "tokio"}, ["prefecture"]),
        ({"prefecture": "tokyo", "kind": "ward", "name": "中野区"}, ["kind"]),
        ({"prefecture": "tokyo", "parent": "C13114"}, ["parent"]),
        ({"prefecture": "tokyo", "name": " 　"}, ["name"]),
        ({"prefecture": "tokyo", "name": "上野", "parent": "A1311"}, ["name", "parent"]),
        ({"prefecture": "tokyo", "kind": "station"}, ["kind"]),
    ],
)
async def test_find_locations_invalid_queries(arguments: dict[str, str], fields: list[str]) -> None:
    requests: list[str] = []
    result = await call("find_locations", arguments, requests)

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": fields}
    assert requests == []


@pytest.mark.anyio
async def test_find_locations_unknown_parent() -> None:
    result = await call("find_locations", {"prefecture": "tokyo", "parent": "A131199"})

    assert error_text(result) == '{"error": "location_not_found", "alternatives": []}'


@pytest.mark.anyio
async def test_find_locations_schema() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    found = tools["find_locations"]
    arguments = found.input_schema["properties"]
    assert arguments["kind"]["anyOf"][0]["enum"] == [
        "prefecture",
        "area",
        "sub_area",
        "city",
        "town",
        "station",
    ]
    assert "tokyo" in arguments["prefecture"]["enum"]
    assert found.output_schema is not None
    assert set(found.output_schema["properties"]) == {"locations"}
    description = found.description or ""
    for words in ("location_ambiguous", "location_not_found", "ask the user", "`name`", "`kind`"):
        assert words in description
    assert "fetches a few" not in description


DETAILS_PAGE = "/tokyo/A1311/A131101/13000001/"
DETAILS_HTML = (
    Path(__file__).parents[1] / "fixtures" / "html" / "restaurant_page.html"
).read_text()
DETAILS_ANSWERS: dict[str, Answer] = {
    "/tokyo/rstdtl/13000001/": httpx2.Response(302, headers={"location": f"{SITE}{DETAILS_PAGE}"}),
}


async def search_then_details(
    arguments: dict[str, Any],
    requests: list[str],
    answers: Mapping[str, Answer] | None = None,
    *,
    search: bool = True,
) -> CallToolResult:
    """Run a search (which lists restaurant 13000001), then ask for details in the same session."""
    server = create_server(Settings(), factory(requests, DETAILS_ANSWERS | dict(answers or {})))
    async with Client(server) as client:
        if search:
            await client.call_tool("search_restaurants", SEARCH_UENO)
        return await client.call_tool("get_restaurant_details", arguments)


@pytest.mark.anyio
async def test_restaurant_details_tool_is_published_without_the_access_story() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    details = tools["get_restaurant_details"]
    description = details.description or ""
    for words in ("complete", "partial", "restaurant_not_found", "tabelog_blocked", "full details"):
        assert words in description
    for word in ("solver", "cloudflare", "challenge", "captcha"):
        assert word not in description.lower()
    assert details.input_schema["required"] == ["restaurant"]
    assert details.output_schema is not None
    assert {"status", "details", "summary"} <= set(details.output_schema["properties"])


@pytest.mark.anyio
async def test_restaurant_details_by_id_from_a_search_reads_the_page_once() -> None:
    requests: list[str] = []
    answers = {DETAILS_PAGE: httpx2.Response(200, text=DETAILS_HTML)}
    server = create_server(Settings(), factory(requests, DETAILS_ANSWERS | answers))
    async with Client(server) as client:
        await client.call_tool("search_restaurants", SEARCH_UENO)
        first = await client.call_tool("get_restaurant_details", {"restaurant": "13000001"})
        again = await client.call_tool("get_restaurant_details", {"restaurant": "13000001"})

    reply = first.structured_content
    assert reply["status"] == "complete"
    assert reply["id"] == "13000001"
    assert reply["url"] == f"{SITE}{DETAILS_PAGE}"
    assert reply["summary"]["name"] == "Restaurant 1"
    assert reply["details"]["address"] == "東京都テスト区1-2-3 テストビル"
    assert again.structured_content == reply
    assert requests.count(DETAILS_PAGE) == 1
    assert "/tokyo/rstdtl/13000001/" not in requests  # the search gave the path


@pytest.mark.anyio
async def test_restaurant_details_of_an_unseen_id_and_of_a_url() -> None:
    answers = {DETAILS_PAGE: httpx2.Response(200, text=DETAILS_HTML)}
    requests: list[str] = []
    by_id = await search_then_details({"restaurant": "13000001"}, requests, answers, search=False)
    by_url = await search_then_details(
        {"restaurant": f"{SITE}{DETAILS_PAGE}"}, requests := [], answers, search=False
    )

    assert by_id.structured_content["status"] == "complete"
    assert by_id.structured_content["summary"] is None
    assert by_url.structured_content["details"]["phone"] == "03-0000-0000"
    assert requests == [DETAILS_PAGE]  # a URL needs no lookup


@pytest.mark.anyio
async def test_a_blocked_page_is_partial_after_a_search_and_blocked_without_one() -> None:
    blocked: dict[str, Answer] = {
        DETAILS_PAGE: httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text=CHALLENGE)
    }
    partial = await search_then_details({"restaurant": "13000001"}, [], blocked)
    unseen = await search_then_details({"restaurant": "13000001"}, [], blocked, search=False)

    reply = partial.structured_content
    assert not partial.is_error
    assert reply["status"] == "partial"
    assert reply["details"] is None
    assert reply["name"] == "Restaurant 1"
    assert reply["summary"]["id"] == "13000001"
    text = str(reply).lower()
    assert not any(word in text for word in ("solver", "cloudflare", "challenge", "cause"))
    assert json.loads(error_text(unseen)) == {"error": "tabelog_blocked"}


@pytest.mark.anyio
async def test_an_unknown_restaurant_is_not_found_even_after_a_search() -> None:
    unknown = await search_then_details({"restaurant": "99999999"}, [], search=False)
    gone = await search_then_details(
        {"restaurant": "13000001"}, [], {DETAILS_PAGE: httpx2.Response(404, text="")}
    )

    assert json.loads(error_text(unknown)) == {"error": "restaurant_not_found"}
    assert json.loads(error_text(gone)) == {"error": "restaurant_not_found"}


@pytest.mark.anyio
@pytest.mark.parametrize("value", ["", "ebisu", "http://tabelog.com/tokyo/A1303/A130302/13000001/"])
async def test_restaurant_details_rejects_what_is_not_a_restaurant(value: str) -> None:
    result = await call("get_restaurant_details", {"restaurant": value})

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": ["restaurant"]}


@pytest.mark.anyio
async def test_a_page_that_is_not_a_restaurant_page_is_unavailable() -> None:
    answers = {DETAILS_PAGE: httpx2.Response(200, text="<html><body>x</body></html>")}
    result = await search_then_details({"restaurant": "13000001"}, [], answers)

    assert json.loads(error_text(result)) == {"error": "tabelog_unavailable"}


UNSET = {"radius": None, "meal": None, "budget_min": None, "budget_max": None}
"""The criteria a plain search leaves out."""

UENO_PAGE_2 = "/tokyo/A1311/A131101/R1157/rstLst/2/"
UENO_300M = "/tokyo/A1311/A131101/R1157/rstLst/?LstRange=SF"


@pytest.mark.anyio
async def test_search_restaurants_publishes_page_and_radius() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    search = tools["search_restaurants"]
    arguments = search.input_schema["properties"]
    assert arguments["page"]["minimum"] == 1
    assert arguments["radius"]["anyOf"][0]["enum"] == [300, 500, 800, 1000, 3000, 5000, 10000]
    assert search.input_schema["required"] == ["prefecture"]
    assert search.output_schema is not None
    assert {"page", "last_page"} <= set(search.output_schema["properties"])
    description = search.description or ""
    for words in ("next `page`", "only when the user wants more", "`last_page`", "radius"):
        assert words in description


@pytest.mark.anyio
async def test_search_restaurants_page_2_with_a_solver_is_complete() -> None:
    requests: list[str] = []
    PAGES[UENO_PAGE_2] = restaurant_page(95)
    try:
        server = create_server(
            Settings.model_validate({"solver_mode": "solve", "solver_url": "http://solver:8191"}),
            factory(requests),
        )
        async with Client(server) as client:
            result = await client.call_tool("search_restaurants", SEARCH_UENO | {"page": 2})
    finally:
        del PAGES[UENO_PAGE_2]

    assert not result.is_error
    outcome = result.structured_content
    assert (outcome["page"], outcome["last_page"], outcome["total"]) == (2, 5, 95)
    assert outcome["status"] == "complete"
    assert requests == [UENO_PAGE_2]


@pytest.mark.anyio
async def test_search_restaurants_page_2_without_a_page_to_fall_back_on_is_blocked() -> None:
    requests: list[str] = []
    blocked = httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text=CHALLENGE)
    result = await call(
        "search_restaurants", SEARCH_UENO | {"page": 2}, requests, {UENO_PAGE_2: blocked}
    )

    assert json.loads(error_text(result)) == {"error": "tabelog_blocked"}
    assert requests == [UENO_PAGE_2]  # the place's own page is not shown instead


@pytest.mark.anyio
async def test_search_restaurants_radius_without_a_solver_is_partial() -> None:
    requests: list[str] = []
    result = await call("search_restaurants", SEARCH_UENO | {"radius": 300}, requests)

    outcome = result.structured_content
    assert outcome["status"] == "partial"
    assert outcome["criteria"]["requested"]["radius"] == 300
    assert outcome["criteria"]["applied"]["radius"] is None
    assert requests[-1] == UENO_STATION


@pytest.mark.anyio
async def test_search_restaurants_radius_800_is_the_plain_search() -> None:
    requests: list[str] = []
    result = await call("search_restaurants", SEARCH_UENO | {"radius": 800}, requests)

    assert result.structured_content["status"] == "complete"
    assert result.structured_content["criteria"]["requested"]["radius"] is None
    assert requests == [UENO_STATION]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("extra", "fields"),
    [
        ({"page": 0}, ["page"]),
        ({"page": 61}, ["page"]),
        ({"page": 1.5}, ["page"]),
        ({"page": True}, ["page"]),
        ({"page": "2"}, ["page"]),
        ({"page": None}, ["page"]),
        ({"radius": 400}, ["radius"]),
        ({"radius": "300"}, ["radius"]),
        ({"radius": True}, ["radius"]),
        ({"radius": 300, "station": None}, ["radius"]),
    ],
)
async def test_search_restaurants_rejects_a_bad_page_or_radius(
    extra: dict[str, Any], fields: list[str]
) -> None:
    requests: list[str] = []
    result = await call("search_restaurants", SEARCH_UENO | extra, requests)

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": fields}
    assert requests == []


@pytest.mark.anyio
async def test_search_restaurants_a_page_past_the_last_is_an_invalid_page() -> None:
    answers = {UENO_PAGE_2: httpx2.Response(404, text="")}
    server = create_server(
        Settings.model_validate({"solver_mode": "solve", "solver_url": "http://solver:8191"}),
        factory([], answers),
    )
    async with Client(server) as client:
        result = await client.call_tool("search_restaurants", SEARCH_UENO | {"page": 2})

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": ["page"]}


UENO_LUNCH = "/tokyo/A1311/A131101/R1157/rstLst/lunch/?LstCos=1&LstCosT=2&RdoCosTp=1"
BANDS = [
    *(1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000),
    *(15000, 20000, 30000, 40000, 50000, 60000, 80000, 100000),
]


@pytest.mark.anyio
async def test_search_restaurants_publishes_meal_and_budget() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    search = tools["search_restaurants"]
    arguments = search.input_schema["properties"]
    assert arguments["meal"]["anyOf"][0]["enum"] == ["lunch"]
    for name in ("budget_min", "budget_max"):
        assert arguments[name]["anyOf"][0]["enum"] == BANDS
    assert search.input_schema["required"] == ["prefecture"]
    assert search.output_schema is not None
    criteria = search.output_schema["$defs"]["SearchCriteria"]["properties"]
    assert {"meal", "budget_min", "budget_max"} <= set(criteria)
    description = search.description or ""
    for words in ("`meal`", "lunch", "dinner budget", "listed amounts", "nothing is rounded"):
        assert words in description
    assert "Cloudflare" not in description


@pytest.mark.anyio
async def test_search_restaurants_lunch_budget_with_a_solver_is_complete() -> None:
    requests: list[str] = []
    PAGES[UENO_LUNCH] = restaurant_page(40)
    try:
        server = create_server(
            Settings.model_validate({"solver_mode": "solve", "solver_url": "http://solver:8191"}),
            factory(requests),
        )
        async with Client(server) as client:
            result = await client.call_tool(
                "search_restaurants",
                SEARCH_UENO | {"meal": "lunch", "budget_min": 1000, "budget_max": 2000},
            )
    finally:
        del PAGES[UENO_LUNCH]

    assert not result.is_error
    outcome = result.structured_content
    assert outcome["status"] == "complete"
    requested = outcome["criteria"]["requested"]
    assert (requested["meal"], requested["budget_min"], requested["budget_max"]) == (
        "lunch",
        1000,
        2000,
    )
    assert requests == [UENO_LUNCH]


@pytest.mark.anyio
async def test_search_restaurants_lunch_without_a_solver_is_partial() -> None:
    requests: list[str] = []
    result = await call(
        "search_restaurants", SEARCH_UENO | {"meal": "lunch", "budget_max": 2000}, requests
    )

    outcome = result.structured_content
    assert outcome["status"] == "partial"
    assert outcome["criteria"]["requested"]["meal"] == "lunch"
    assert outcome["criteria"]["requested"]["budget_max"] == 2000
    assert outcome["criteria"]["applied"]["meal"] is None
    assert outcome["criteria"]["applied"]["budget_max"] is None
    assert requests[-1] == UENO_STATION


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("extra", "fields"),
    [
        ({"meal": "dinner"}, ["meal"]),
        ({"genre": "lunch"}, ["genre"]),
        ({"budget_max": 4500}, ["budget_max"]),
        ({"budget_min": 0}, ["budget_min"]),
        ({"budget_min": "1000"}, ["budget_min"]),
        ({"budget_max": True}, ["budget_max"]),
        ({"budget_min": 5000, "budget_max": 3000}, ["budget_min", "budget_max"]),
    ],
)
async def test_search_restaurants_rejects_a_bad_meal_or_budget(
    extra: dict[str, Any], fields: list[str]
) -> None:
    requests: list[str] = []
    result = await call("search_restaurants", SEARCH_UENO | extra, requests)

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": fields}
    assert requests == []


@pytest.mark.anyio
async def test_search_restaurants_a_budget_the_wrong_way_round_sends_no_request_for_a_name() -> (
    None
):
    requests: list[str] = []
    result = await call(
        "search_restaurants",
        {"prefecture": "tokyo", "location": "上野駅", "budget_min": 5000, "budget_max": 3000},
        requests,
    )

    assert json.loads(error_text(result)) == {
        "error": "invalid_query",
        "fields": ["budget_min", "budget_max"],
    }
    assert requests == []


@pytest.mark.anyio
async def test_search_restaurants_a_radius_with_a_name_of_another_kind_sends_no_request() -> None:
    requests: list[str] = []
    result = await call(
        "search_restaurants",
        {"prefecture": "tokyo", "location": "中野区", "kind": "city", "radius": 300},
        requests,
    )

    assert json.loads(error_text(result)) == {"error": "invalid_query", "fields": ["radius"]}
    assert requests == []


@pytest.mark.anyio
async def test_search_restaurants_routes_to_the_point_search_and_hands_over() -> None:
    async with Client(create_server(Settings())) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    description = " ".join((tools["search_restaurants"].description or "").split())
    # Capabilities and the other tool's limits
    for fact in (
        "`radius`",
        "`review_count`",
        "`new_open`",
        "`search_around_point`",
        "coordinates",
        "`distance_m`",
        "`list_genres`",
        "slugs",
        "never converted",
        "not a circle",
        "not nearest first",
    ):
        assert fact in description
    # Asking when a place-tree name is only "near", and not for a landmark
    assert 'only as "near"' in description
    assert "landmark, an address or a shop goes" in description
    # Handover on a partial result: only what a point search can recover
    assert "`partial`" in description
    assert "never for `meal`, `radius`, `review_count` or `new_open`" in description
    # A blocked page 1 may be handed over, a later page may not
    page_one, later = description.split("`tabelog_blocked` answers page 1")[1].split("a later page")
    assert "search failed" in page_one
    assert "`search_around_point`" in page_one
    assert "without offering `search_around_point`" in later
    for word in ("cloudflare", "solver"):
        assert word not in description.lower()
