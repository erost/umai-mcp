from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient, validate_path
from umai_mcp.tabelog.errors import InvalidQueryError, NotFoundError
from umai_mcp.tabelog.models import (
    Genre,
    LocationInput,
    LocationKind,
    Prefecture,
    SearchQuery,
    Sort,
)
from umai_mcp.tabelog.search import (
    build_search_path,
    parse_location,
    parse_query,
    run_search,
    search_restaurants,
)

PATHS = [
    ({"prefecture": "tokyo"}, "/tokyo/rstLst/"),
    (
        {"prefecture": "tokyo", "area": "A1302", "sub_area": "A130204"},
        "/tokyo/A1302/A130204/rstLst/",
    ),
    (
        {"prefecture": "osaka", "area": "A2701", "sub_area": "A270202"},
        "/osaka/A2701/A270202/rstLst/",
    ),
    ({"prefecture": "tokyo", "area": "A1302", "genre": "udon"}, "/tokyo/A1302/rstLst/udon/"),
    (
        {"prefecture": "tokyo", "area": "A1302", "genre": "udon", "sort": "ranking"},
        "/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1",
    ),
    ({"prefecture": "tokyo", "sort": "review_count"}, "/tokyo/rstLst/?Srt=D&SrtT=rvcn"),
    ({"prefecture": "tokyo", "sort": "new_open"}, "/tokyo/rstLst/?Srt=D&SrtT=nod"),
    ({"prefecture": "tokyo", "sort": "standard"}, "/tokyo/rstLst/"),
    (
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1157"},
        "/tokyo/A1311/A131101/R1157/rstLst/",
    ),
    # The genre follows rstLst/ whatever the depth of the location.
    ({"prefecture": "tokyo", "genre": "yakitori"}, "/tokyo/rstLst/yakitori/"),
    (
        {"prefecture": "tokyo", "area": "A1311", "genre": "yakitori"},
        "/tokyo/A1311/rstLst/yakitori/",
    ),
    (
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "genre": "yakitori"},
        "/tokyo/A1311/A131101/rstLst/yakitori/",
    ),
    (
        {
            "prefecture": "tokyo",
            "area": "A1311",
            "sub_area": "A131101",
            "station": "R1157",
            "genre": "yakitori",
        },
        "/tokyo/A1311/A131101/R1157/rstLst/yakitori/",
    ),
]


@pytest.mark.parametrize(("fields", "expected"), PATHS)
def test_build_search_path(fields: dict[str, str], expected: str) -> None:
    path = build_search_path(parse_query(fields))

    assert path == expected
    validate_path(path)  # the client would accept it


@pytest.mark.parametrize("sort", list(Sort))
@pytest.mark.parametrize("genre", [None, *Genre])
def test_every_built_path_is_fetchable(sort: Sort, genre: Genre | None) -> None:
    query = SearchQuery(prefecture=Prefecture.KYOTO, area="A2601", genre=genre, sort=sort)

    validate_path(build_search_path(query))


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"prefecture": "tokio"}, "prefecture: not a supported value"),
        ({"prefecture": "tokyo", "area": "1302"}, "area: String should match pattern"),
        ({"prefecture": "tokyo", "sub_area": "A130204"}, "a sub-area needs an area"),
        ({"prefecture": "osaka", "area": "A1302"}, "area A1302 is not in osaka (27)"),
        (
            {"prefecture": "tokyo", "area": "A1302", "sub_area": "A270202"},
            "sub-area A270202 is not in the prefecture of area A1302",
        ),
        ({"prefecture": "tokyo", "genre": "lunch"}, "genre: not a supported value"),
        (
            {"prefecture": "tokyo", "area": "A1311", "station": "R1157"},
            "a station needs a sub-area",
        ),
        (
            {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "1157"},
            "station: String should match pattern",
        ),
    ],
)
def test_parse_query_raises_invalid_query_error(fields: dict[str, str], reason: str) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_query(fields)

    assert reason in str(caught.value)
    assert caught.value.path.startswith(f"prefecture={fields['prefecture']!r}")


# --- search_restaurants: a real client on a mock transport --------------------

FIXTURES = Path(__file__).parents[1] / "fixtures" / "html"
ISSUE_EXAMPLE = {"prefecture": "tokyo", "area": "A1302", "genre": "udon", "sort": "ranking"}


class Site:
    """Serves one canned response and records every request the client makes."""

    def __init__(self, response: httpx2.Response) -> None:
        self.response = response
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.response


def fixture_response(name: str) -> httpx2.Response:
    return httpx2.Response(200, text=(FIXTURES / f"restaurant_list_{name}.html").read_text())


async def no_sleep(_seconds: float) -> None:
    return None


def client_for(site: Site) -> TabelogClient:
    return TabelogClient(Settings(), transport=httpx2.MockTransport(site), sleep=no_sleep)


@pytest.mark.anyio
async def test_search_fetches_one_page_and_parses_it() -> None:
    site = Site(fixture_response("ranking"))
    query = parse_query(ISSUE_EXAMPLE)

    async with client_for(site) as client:
        results = await search_restaurants(client, query)

    assert [request.url.raw_path.decode() for request in site.requests] == [
        "/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1"
    ]
    assert results.path == build_search_path(query)
    assert results.total == 98
    assert len(results.restaurants) == 5  # the fixture's first page


# --- run_search: the catalogue around a search ------------------------------------

SITE_URL = "https://tabelog.com"


def crumbs(trail: list[tuple[str, str]], current: str) -> str:
    links = "".join(
        f'<li class="c-breadcrumbs__item"><a href="{SITE_URL}{href}">{name}</a></li>'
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
        f'<li class="list-balloon__list-item"><a href="{SITE_URL}{href}">{name}</a></li>'
        for href, name in children
    )
    return (
        "<html><head><title>グルメ</title></head><body>"
        f'<div id="js-leftnavi-area-balloon">{crumbs(trail, current)}<ul>{links}</ul></div>'
        "</body></html>"
    )


def list_page(trail: list[tuple[str, str]], current: str, total: int = 1) -> str:
    item = (
        '<div class="list-rst" data-rst-id="13000001">'
        f'<a class="list-rst__rst-name-target" href="{SITE_URL}/tokyo/A1311/A131101/13000001/">'
        "Restaurant 1</a></div>"
    )
    return (
        "<html><head><title>一覧</title></head><body>"
        f"{crumbs(trail, current)}"
        f'<div class="c-page-count">全 {total} 件</div>'
        f'<div class="js-rstlist-info">{item if total else ""}</div></body></html>'
    )


TOKYO = ("/tokyo/", "東京都")
UENO_AREA = ("/tokyo/A1311/", "上野・浅草・日暮里")
UENO = ("/tokyo/A1311/A131101/", "上野・御徒町・湯島")
UENO_STATION_YAKITORI = "/tokyo/A1311/A131101/R1157/rstLst/yakitori/"


def tokyo() -> dict[str, str]:
    return {
        "/tokyo/": location_page([], "東京都", [("/tokyo/A1311/", "上野・浅草・日暮里")]),
        "/tokyo/A1311/": location_page(
            [TOKYO], "上野・浅草・日暮里", [("/tokyo/A1311/A131101/", "上野・御徒町・湯島")]
        ),
        "/tokyo/A1311/A131101/": location_page(
            [TOKYO, UENO_AREA],
            "上野・御徒町・湯島",
            [("/tokyo/A1311/A131101/R1157/rstLst/", "上野駅")],
        ),
        UENO_STATION_YAKITORI: list_page([TOKYO, UENO_AREA, UENO], "上野駅", total=1),
        "/tokyo/A1311/A131101/R1157/rstLst/": list_page([TOKYO, UENO_AREA, UENO], "上野駅"),
        "/tokyo/A1311/rstLst/": list_page([TOKYO], "上野・浅草・日暮里", total=1),
        "/tokyo/A1330/rstLst/": list_page([TOKYO], "新しいエリア", total=1),
        "/tokyo/A1311/A131101/rstLst/tapioca/": list_page(
            [TOKYO, UENO_AREA], "上野・御徒町・湯島", 0
        ),
    }


class Pages:
    """Serves pages by path, 404 otherwise, and records the paths requested."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.requests: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        self.requests.append(path)
        if path not in self.pages:
            return httpx2.Response(404, text="")
        return httpx2.Response(200, text=self.pages[path])


@asynccontextmanager
async def searching(site: Pages) -> AsyncGenerator[tuple[TabelogClient, LocationCatalogue]]:
    store = CatalogueStore.open(None)
    client = TabelogClient(
        Settings(cache_ttl=0), transport=httpx2.MockTransport(site), sleep=no_sleep
    )
    async with client:
        yield client, LocationCatalogue(client, store, max_age=30 * 86_400, fetch_budget=5)
    store.close()


def where(**fields: str) -> LocationInput:
    return parse_location({"prefecture": "tokyo", **fields})


@pytest.mark.anyio
async def test_yakitori_around_a_station_by_name() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        outcome = await run_search(client, catalogue, where(name="上野駅"), Genre.YAKITORI)

    assert site.requests == [
        "/tokyo/",
        "/tokyo/A1311/",
        "/tokyo/A1311/A131101/",
        UENO_STATION_YAKITORI,
    ]
    assert outcome.path == UENO_STATION_YAKITORI
    assert outcome.location_name == "上野駅"
    assert (outcome.location.kind, outcome.location.code, outcome.location.name) == (
        LocationKind.STATION,
        "R1157",
        "上野駅",
    )
    assert outcome.location.sub_area is not None
    assert outcome.location.sub_area.code == "A131101"
    assert outcome.total == 1
    assert [r.name for r in outcome.restaurants] == ["Restaurant 1"]


@pytest.mark.anyio
async def test_a_search_by_codes_sends_exactly_one_request() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        outcome = await run_search(
            client,
            catalogue,
            where(area="A1311", sub_area="A131101", station="R1157"),
            Genre.YAKITORI,
        )

    assert site.requests == [UENO_STATION_YAKITORI]
    assert outcome.location_name is None
    # Names come from the page's breadcrumb, and the codes are now known.
    assert outcome.location.name == "上野駅"
    assert outcome.location.area is not None
    assert outcome.location.area.name == "上野・浅草・日暮里"


@pytest.mark.anyio
async def test_a_known_wrong_pair_fails_without_a_request() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        site.requests.clear()

        with pytest.raises(NotFoundError, match="A131101 is in A1311"):
            await run_search(client, catalogue, where(area="A1302", sub_area="A131101"))

    assert site.requests == []


@pytest.mark.anyio
async def test_an_unknown_location_goes_to_the_site_and_is_added() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        outcome = await run_search(client, catalogue, where(area="A1330"))

        assert site.requests == ["/tokyo/A1330/rstLst/"]
        assert outcome.location.name == "新しいエリア"
        assert catalogue.locate(Prefecture.TOKYO, "A1330") is not None


@pytest.mark.anyio
async def test_zero_results_keep_and_confirm_the_location() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        outcome = await run_search(
            client, catalogue, where(area="A1311", sub_area="A131101"), Genre.TAPIOCA
        )

        assert outcome.total == 0
        assert catalogue.locate(Prefecture.TOKYO, "A131101") is not None


@pytest.mark.anyio
async def test_not_found_evicts_the_location() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        await catalogue.children(Prefecture.TOKYO, "A1311")

        with pytest.raises(NotFoundError):
            await run_search(client, catalogue, where(area="A1311", sub_area="A131101"))

        assert catalogue.locate(Prefecture.TOKYO, "A131101") is None
        assert catalogue.locate(Prefecture.TOKYO, "A1311") is not None


@pytest.mark.anyio
async def test_a_prefecture_only_search() -> None:
    pages = tokyo() | {"/tokyo/rstLst/": list_page([], "東京都")}
    async with searching(Pages(pages)) as (client, catalogue):
        outcome = await run_search(client, catalogue, where())

    assert outcome.location.kind is LocationKind.PREFECTURE
    assert outcome.location.name == "東京都"


@pytest.mark.anyio
async def test_a_name_with_codes_is_an_invalid_query() -> None:
    with pytest.raises(InvalidQueryError, match="not both"):
        where(name="上野駅", area="A1311")


@pytest.mark.anyio
async def test_a_name_not_found() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue):
        with pytest.raises(NotFoundError, match="no location in tokyo matches") as caught:
            await run_search(client, catalogue, where(name="どこにもない"))

    assert "name='どこにもない'" in str(caught.value)
    assert "stopped early" not in str(caught.value)
    assert UENO_STATION_YAKITORI not in site.requests


@pytest.mark.anyio
async def test_a_name_not_found_within_the_budget_says_so() -> None:
    async with searching(Pages(tokyo())) as (client, _):
        store = CatalogueStore.open(None)
        catalogue = LocationCatalogue(client, store, max_age=1, fetch_budget=1)
        with pytest.raises(NotFoundError, match="stopped early, try find_locations"):
            await run_search(client, catalogue, where(name="どこにもない駅"))
        store.close()


@pytest.mark.anyio
async def test_other_matches_are_reported() -> None:
    async with searching(Pages(tokyo())) as (client, catalogue):
        await catalogue.resolve(Prefecture.TOKYO, "上野駅")
        outcome = await run_search(client, catalogue, where(name="上野"))

    assert outcome.location.code == "R1157"  # 上野駅 is exactly 上野
    assert [location.code for location in outcome.other_matches] == ["A1311", "A131101"]
