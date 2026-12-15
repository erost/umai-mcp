"""The MCP tools, through an in-memory MCP client."""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent

from umai_mcp.config import Settings
from umai_mcp.server import create_server
from umai_mcp.tabelog.client import TabelogClient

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


LIST_PAGE = (
    "<html><head><title>一覧</title></head><body>"
    f"{crumbs([TOKYO, UENO_AREA, UENO], '上野駅')}"
    '<div class="c-page-count">1~1 件を表示 / 全 42 件</div><div class="js-rstlist-info">'
    '<div class="list-rst" data-rst-id="13000001">'
    f'<a class="list-rst__rst-name-target" href="{SITE}/tokyo/A1311/A131101/13000001/">'
    "Restaurant 1</a></div></div></body></html>"
)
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
    "/tokyo/A1311/A131101/R1157/rstLst/yakitori/": LIST_PAGE,
}


async def no_sleep(_seconds: float) -> None:
    return None


def factory(requests: list[str]) -> Callable[[Settings], TabelogClient]:
    def serve(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        requests.append(path)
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
    name: str, arguments: dict[str, Any], requests: list[str] | None = None
) -> CallToolResult:
    server = create_server(Settings(), factory([] if requests is None else requests))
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
    assert tools["find_locations"].output_schema is not None


@pytest.mark.anyio
async def test_search_restaurants_by_station_name() -> None:
    requests: list[str] = []
    result = await call(
        "search_restaurants",
        {"prefecture": "tokyo", "location": "上野駅", "genre": "yakitori"},
        requests,
    )

    assert not result.is_error
    outcome = result.structured_content
    assert outcome["total"] == 42
    assert [r["name"] for r in outcome["restaurants"]] == ["Restaurant 1"]
    location = outcome["location"]
    assert (location["kind"], location["code"], location["name"]) == ("station", "R1157", "上野駅")
    assert location["sub_area"] == {"code": "A131101", "name": "上野・御徒町・湯島"}
    assert location["area"] == {"code": "A1311", "name": "上野・浅草・日暮里"}
    assert requests[-1] == "/tokyo/A1311/A131101/R1157/rstLst/yakitori/"


@pytest.mark.anyio
async def test_search_restaurants_rejects_a_genre_it_does_not_know() -> None:
    requests: list[str] = []
    result = await call("search_restaurants", {"prefecture": "tokyo", "genre": "pizza/2"}, requests)

    assert result.is_error
    assert requests == []


@pytest.mark.anyio
async def test_search_restaurants_name_and_codes_is_an_invalid_query() -> None:
    result = await call(
        "search_restaurants", {"prefecture": "tokyo", "location": "上野駅", "area": "A1311"}
    )

    assert result.is_error
    assert "invalid location" in error_text(result)
    assert "not both" in error_text(result)


@pytest.mark.anyio
async def test_search_restaurants_reports_not_found() -> None:
    result = await call("search_restaurants", {"prefecture": "tokyo", "area": "A1399"})

    assert result.is_error
    assert "no such page" in error_text(result)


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
