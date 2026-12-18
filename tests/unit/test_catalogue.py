"""The location catalogue on a real `TabelogClient` over a mock transport.

Locations are listed from tabelog.com's JSON location lists (`location-apis`
design D1); each test names the `location-catalogue` scenario it stands for.
"""

import json
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from urllib.parse import urlencode

import anyio
import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import NetworkError, NotFoundError, ParseError
from umai_mcp.tabelog.models import (
    Location,
    LocationKind,
    Place,
    Prefecture,
    SearchQuery,
    SearchResults,
)

DAY = 86_400.0
MAX_AGE = 30 * DAY


def areas_of(prefecture_id: int) -> str:
    return f"/web-api/v1/area1-list?{urlencode({'prefectureId': prefecture_id})}"


def sub_areas_of(area: str) -> str:
    return f"/web-api/v1/area2-list?{urlencode({'area1Code': area})}"


def stations_of(sub_area: str) -> str:
    return f"/web-api/v1/station-list?{urlencode({'area2Code': sub_area})}"


def answer(key: str, entries: Sequence[tuple[str | int, str]]) -> object:
    return {key: [{"name": name, "code": code} for code, name in entries]}


TOKYO_AREAS = areas_of(13)
UENO_AREA = sub_areas_of("A1311")
UENO = stations_of("A131101")


def tree() -> dict[str, object]:
    """A small Tokyo, and Osaka's city area: lists by path."""
    return {
        TOKYO_AREAS: answer(
            "area1List",
            [
                ("A1301", "銀座・新橋・有楽町"),
                ("A1303", "渋谷・恵比寿・代官山"),
                ("A1311", "上野・浅草・日暮里"),
            ],
        ),
        sub_areas_of("A1303"): answer("area2List", [("A130301", "渋谷"), ("A130302", "恵比寿")]),
        UENO_AREA: answer("area2List", [("A131101", "上野・御徒町・湯島"), ("A131102", "浅草")]),
        UENO: answer("stationList", [(1157, "上野駅"), (1937, "御徒町駅")]),
        areas_of(27): answer("area1List", [("A2701", "大阪市")]),
        sub_areas_of("A2701"): answer("area2List", [("A270101", "梅田"), ("A270202", "難波")]),
    }


class Site:
    """Serves JSON lists by path (404 otherwise) and records the paths requested."""

    def __init__(self, lists: dict[str, object]) -> None:
        self.lists = lists
        self.requests: list[str] = []
        self.fail = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        self.requests.append(path)
        if self.fail:
            message = "down"
            raise httpx2.ConnectError(message, request=request)
        if path not in self.lists:
            return httpx2.Response(404, text="")
        return httpx2.Response(200, text=json.dumps(self.lists[path], ensure_ascii=False))


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


async def no_sleep(_seconds: float) -> None:
    return None


@asynccontextmanager
async def catalogue_for(
    site: Site, clock: Clock | None = None
) -> AsyncGenerator[tuple[LocationCatalogue, CatalogueStore]]:
    settings = Settings(cache_ttl=0, request_interval=1)
    store = CatalogueStore.open(None)
    client = TabelogClient(settings, transport=httpx2.MockTransport(site), sleep=no_sleep)
    async with client:
        yield LocationCatalogue(client, store, max_age=MAX_AGE, clock=clock or Clock()), store
    store.close()


def codes(locations: list[Location] | tuple[Location, ...]) -> list[str]:
    return [location.code for location in locations]


# --- listing from the JSON lists ----------------------------------------------


@pytest.mark.anyio
async def test_prefectures_areas() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, store):
        areas = await catalogue.children(Prefecture.TOKYO)
        ueno = store.get("A1311")

    assert site.requests == [TOKYO_AREAS]
    assert codes(areas) == ["A1301", "A1303", "A1311"]
    assert {area.kind for area in areas} == {LocationKind.AREA}
    assert ueno is not None
    assert (ueno.parent, ueno.name, ueno.confirmed_at) == ("tokyo", "上野・浅草・日暮里", clock.now)


@pytest.mark.anyio
async def test_areas_sub_areas_and_sub_areas_stations() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO)
        site.requests.clear()
        sub_areas = await catalogue.children(Prefecture.TOKYO, "A1311")
        stations = await catalogue.children(Prefecture.TOKYO, "A131101")
        ueno = store.get("A131101")

    assert site.requests == [UENO_AREA, UENO]
    assert codes(sub_areas) == ["A131101", "A131102"]
    assert codes(stations) == ["R1157", "R1937"]
    assert ueno is not None
    assert ueno.parent == "A1311"


@pytest.mark.anyio
async def test_station_under_its_sub_area() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        [ueno, _] = await catalogue.children(Prefecture.TOKYO, "A131101")
        stored = store.get("R1157")

    assert stored is not None
    assert stored.parent == "A131101"
    assert ueno.name == "上野駅"
    assert ueno.sub_area == Place(code="A131101", name="上野・御徒町・湯島")
    assert ueno.area == Place(code="A1311", name="上野・浅草・日暮里")


@pytest.mark.anyio
async def test_sub_area_filed_under_a_city_area() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, store):
        await catalogue.children(Prefecture.OSAKA, "A2701")
        namba = store.get("A270202")

    assert namba is not None
    assert namba.parent == "A2701"


@pytest.mark.anyio
async def test_station_has_no_children() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        await catalogue.children(Prefecture.TOKYO, "A131101")
        site.requests.clear()

        assert await catalogue.children(Prefecture.TOKYO, "R1157") == []
    assert site.requests == []


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["network", "not-found", "wrong-shape"])
async def test_access_errors_pass_through(failure: str) -> None:
    site = Site(tree())
    if failure == "network":
        site.fail = True
    elif failure == "not-found":
        del site.lists[TOKYO_AREAS]
    else:
        site.lists[TOKYO_AREAS] = {"areas": []}
    errors = {"network": NetworkError, "not-found": NotFoundError, "wrong-shape": ParseError}
    async with catalogue_for(site) as (catalogue, store):
        with pytest.raises(errors[failure]):
            await catalogue.children(Prefecture.TOKYO)

        assert store.in_prefecture(Prefecture.TOKYO) == []
        assert store.listed_at("tokyo") is None


@pytest.mark.anyio
async def test_fresh_list_served_from_the_catalogue_and_stale_list_refetched() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, _):
        await catalogue.children(Prefecture.TOKYO)
        clock.now += 2 * DAY
        await catalogue.children(Prefecture.TOKYO)
        assert site.requests == [TOKYO_AREAS]

        site.lists[TOKYO_AREAS] = answer("area1List", [("A1311", "上野・浅草・日暮里・新名")])
        clock.now += 29 * DAY
        areas = await catalogue.children(Prefecture.TOKYO)

    assert site.requests == [TOKYO_AREAS, TOKYO_AREAS]
    assert [(a.code, a.name) for a in areas] == [("A1311", "上野・浅草・日暮里・新名")]


@pytest.mark.anyio
async def test_location_gone_from_its_parents_list() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        await catalogue.children(Prefecture.TOKYO, "A131101")
        site.lists[UENO_AREA] = answer("area2List", [("A131102", "浅草")])
        clock.now += MAX_AGE

        sub_areas = await catalogue.children(Prefecture.TOKYO, "A1311")

        assert codes(sub_areas) == ["A131102"]
        assert store.get("A131101") is None
        assert store.get("R1157") is None


@pytest.mark.anyio
async def test_concurrent_lookups_send_one_request() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _), anyio.create_task_group() as group:
        for _ in range(3):
            group.start_soon(catalogue.children, Prefecture.TOKYO)

    assert site.requests == [TOKYO_AREAS]


@pytest.mark.anyio
async def test_unknown_parents() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        # An unknown area is looked for in its prefecture's list...
        assert codes(await catalogue.children(Prefecture.TOKYO, "A1303")) == ["A130301", "A130302"]
        assert site.requests == [TOKYO_AREAS, sub_areas_of("A1303")]
        # ...and refused when the list doesn't have it: an empty list proves nothing.
        with pytest.raises(NotFoundError, match="list its parent first"):
            await catalogue.children(Prefecture.TOKYO, "A1399")
        # An unknown sub-area is looked for under the area its code starts with...
        with pytest.raises(NotFoundError, match="list its parent first"):
            await catalogue.children(Prefecture.TOKYO, "A131199")
        assert site.requests[-1] == UENO_AREA
        # ...a station is never looked for, and another prefecture's code is refused.
        with pytest.raises(NotFoundError, match="list its parent first"):
            await catalogue.children(Prefecture.TOKYO, "R9999")
        with pytest.raises(NotFoundError, match="not in osaka"):
            await catalogue.children(Prefecture.OSAKA, "A1311")
    assert site.requests == [TOKYO_AREAS, sub_areas_of("A1303"), UENO_AREA]


@pytest.mark.anyio
async def test_a_sub_area_from_a_cold_catalogue() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        stations = await catalogue.children(Prefecture.TOKYO, "A131101")

    assert site.requests == [TOKYO_AREAS, UENO_AREA, UENO]
    assert stations[0].area == Place(code="A1311", name="上野・浅草・日暮里")


@pytest.mark.anyio
async def test_a_sub_area_under_an_unknown_area_code() -> None:
    site = Site(tree() | {stations_of("A270202"): answer("stationList", [])})
    async with catalogue_for(site) as (catalogue, _):
        with pytest.raises(NotFoundError, match="list its parent first"):
            await catalogue.children(Prefecture.OSAKA, "A270202")  # filed under A2701
        await catalogue.children(Prefecture.OSAKA, "A2701")

        assert await catalogue.children(Prefecture.OSAKA, "A270202") == []

    assert site.requests[:1] == [areas_of(27)]  # A2702 is not an area: never requested
    assert sub_areas_of("A2702") not in site.requests


# --- searches: check, confirm, evict, learn --------------------------------------------------


def query(**codes: str) -> SearchQuery:
    return SearchQuery.model_validate({"prefecture": "tokyo", **codes})


@pytest.mark.anyio
async def test_a_fresh_conflicting_pair_is_rejected_without_a_request() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, _):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        site.requests.clear()

        with pytest.raises(NotFoundError, match="A131101 is in A1311, not in A1302"):
            catalogue.check(query(area="A1302", sub_area="A131101"), "/tokyo/A1302/A131101/rstLst/")
        catalogue.check(query(area="A1311", sub_area="A131101"), "/tokyo/A1311/A131101/rstLst/")
        catalogue.check(query(area="A1330"), "/tokyo/A1330/rstLst/")  # unknown passes

        clock.now += MAX_AGE  # stale entries no longer reject
        catalogue.check(query(area="A1302", sub_area="A131101"), "/tokyo/A1302/A131101/rstLst/")
    assert site.requests == []


@pytest.mark.anyio
async def test_confirm_adds_unknown_codes_with_breadcrumb_names() -> None:
    clock = Clock()
    async with catalogue_for(Site({}), clock) as (catalogue, store):
        location = Location(
            prefecture=Prefecture.TOKYO,
            area=Place(code="A1302", name="東京・日本橋"),
            sub_area=Place(code="A130204", name="人形町・小伝馬町"),
        )
        results = SearchResults(path="/x/", total=0, restaurants=(), location=location)

        catalogue.confirm(query(area="A1302", sub_area="A130204"), results)
        clock.now += DAY
        catalogue.confirm(query(area="A1302"), SearchResults(path="/x/", total=3, restaurants=()))

        sub_area = store.get("A130204")
        area = store.get("A1302")
    assert sub_area is not None
    assert (sub_area.parent, sub_area.name, sub_area.kind) == (
        "A1302",
        "人形町・小伝馬町",
        LocationKind.SUB_AREA,
    )
    assert area is not None
    assert area.name == "東京・日本橋"  # kept: the second page named nothing
    assert area.confirmed_at == clock.now


@pytest.mark.anyio
async def test_evict_removes_the_deepest_code_and_what_is_under_it() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        await catalogue.children(Prefecture.TOKYO, "A131101")

        catalogue.evict(query(area="A1311", sub_area="A131101"))
        catalogue.evict(query())  # a prefecture-only search evicts nothing

        assert store.get("A1311") is not None
        assert store.get("A131101") is None
        assert store.get("R1157") is None


@pytest.mark.anyio
async def test_locate_and_from_settings() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        located = catalogue.locate(Prefecture.TOKYO, "A131101")

        assert located is not None
        assert located.area == Place(code="A1311", name="上野・浅草・日暮里")
        assert catalogue.locate(Prefecture.OSAKA, "A131101") is None
        assert catalogue.locate(Prefecture.TOKYO, "A9999") is None

        settings = Settings(catalogue_max_age=1)
        async with TabelogClient(settings) as client:
            built = LocationCatalogue.from_settings(client, store, settings)
            assert isinstance(built, LocationCatalogue)


@pytest.mark.anyio
async def test_learn_records_a_resolved_chain_and_names_it() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        resolved = Location(
            prefecture=Prefecture.TOKYO,
            area=Place(code="A1311"),
            sub_area=Place(code="A131101"),
            station=Place(code="R1157", name="上野駅"),
        )

        learnt = catalogue.learn(resolved)
        station = store.get("R1157")

    assert learnt.station == Place(code="R1157", name="上野駅")
    assert learnt.sub_area == Place(code="A131101", name="上野・御徒町・湯島")  # known name kept
    assert learnt.area == Place(code="A1311", name="上野・浅草・日暮里")
    assert station is not None
    assert station.parent == "A131101"


@pytest.mark.anyio
async def test_learn_leaves_cities_and_towns_alone() -> None:
    town = Location(
        prefecture=Prefecture.TOKYO,
        city=Place(code="C13114"),
        town=Place(code="C36655", name="本町(東京都 中野区)"),
    )
    async with catalogue_for(Site({})) as (catalogue, store):
        assert catalogue.learn(town) == town
        assert store.in_prefecture(Prefecture.TOKYO) == []
