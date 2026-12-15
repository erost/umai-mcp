"""The location catalogue on a real `TabelogClient` over a mock transport."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import InvalidQueryError, NetworkError, NotFoundError
from umai_mcp.tabelog.models import (
    Location,
    LocationKind,
    Place,
    Prefecture,
    SearchQuery,
    SearchResults,
)

SITE = "https://tabelog.com"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "html"
DAY = 86_400.0
MAX_AGE = 30 * DAY


def location_html(
    trail: list[tuple[str, str]], current: str, children: list[tuple[str, str]]
) -> str:
    crumbs = "".join(
        f'<li class="c-breadcrumbs__item"><a href="{SITE}{href}">{name}</a></li>'
        for href, name in trail
    )
    links = "".join(
        f'<li class="list-balloon__list-item"><a href="{SITE}{href}">{name}</a></li>'
        for href, name in children
    )
    return (
        "<html lang='ja'><head><title>グルメ</title></head><body>"
        '<div id="js-leftnavi-area-balloon"><ol class="c-breadcrumbs c-breadcrumbs--mappin">'
        f'{crumbs}<li class="c-breadcrumbs__item is-current"><span>{current}</span></li></ol>'
        f"<ul>{links}</ul></div></body></html>"
    )


TOKYO = ("/tokyo/", "東京都")
UENO_AREA = ("/tokyo/A1311/", "上野・浅草・日暮里")
UENO = ("/tokyo/A1311/A131101/", "上野・御徒町・湯島")
SHIBUYA_AREA = ("/tokyo/A1303/", "渋谷・恵比寿・代官山")


def tree() -> dict[str, str]:
    """A small Tokyo: three areas, a few sub-areas and stations."""
    return {
        "/tokyo/": location_html(
            [],
            "東京都",
            [
                ("/tokyo/A1301/", "銀座・新橋・有楽町"),
                ("/tokyo/A1303/", "渋谷・恵比寿・代官山"),
                ("/tokyo/A1311/", "上野・浅草・日暮里"),
            ],
        ),
        "/tokyo/A1301/": location_html(
            [TOKYO], "銀座・新橋・有楽町", [("/tokyo/A1301/A130101/", "銀座")]
        ),
        "/tokyo/A1303/": location_html(
            [TOKYO],
            "渋谷・恵比寿・代官山",
            [("/tokyo/A1303/A130301/", "渋谷"), ("/tokyo/A1303/A130302/", "恵比寿")],
        ),
        "/tokyo/A1303/A130302/": location_html(
            [TOKYO, SHIBUYA_AREA], "恵比寿", [("/tokyo/A1303/A130302/R9001/rstLst/", "恵比寿駅")]
        ),
        "/tokyo/A1311/": location_html(
            [TOKYO],
            "上野・浅草・日暮里",
            [("/tokyo/A1311/A131101/", "上野・御徒町・湯島"), ("/tokyo/A1311/A131102/", "浅草")],
        ),
        "/tokyo/A1311/A131101/": location_html(
            [TOKYO, UENO_AREA],
            "上野・御徒町・湯島",
            [
                ("/tokyo/A1311/A131101/R1157/rstLst/", "上野駅"),
                ("/tokyo/A1311/A131101/R1937/rstLst/", "御徒町駅"),
            ],
        ),
    }


class Site:
    """Serves pages by path (404 otherwise) and records the paths requested."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.requests: list[str] = []
        self.fail = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        self.requests.append(path)
        if self.fail:
            message = "down"
            raise httpx2.ConnectError(message, request=request)
        if path not in self.pages:
            return httpx2.Response(404, text="")
        return httpx2.Response(200, text=self.pages[path])


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


async def no_sleep(_seconds: float) -> None:
    return None


@asynccontextmanager
async def catalogue_for(
    site: Site, clock: Clock | None = None, budget: int = 5
) -> AsyncGenerator[tuple[LocationCatalogue, CatalogueStore]]:
    settings = Settings(cache_ttl=0, request_interval=1)
    store = CatalogueStore.open(None)
    client = TabelogClient(settings, transport=httpx2.MockTransport(site), sleep=no_sleep)
    async with client:
        yield (
            LocationCatalogue(
                client, store, max_age=MAX_AGE, fetch_budget=budget, clock=clock or Clock()
            ),
            store,
        )
    store.close()


def codes(locations: list[Location] | tuple[Location, ...]) -> list[str]:
    return [location.code for location in locations]


# --- 5.1 children ------------------------------------------------------------


@pytest.mark.anyio
async def test_children_from_synthetic_fixtures() -> None:
    pages = {
        "/tokyo/": (FIXTURES / "location_prefecture.html").read_text(),
        "/tokyo/A1311/": (FIXTURES / "location_area.html").read_text(),
        "/tokyo/A1311/A131101/": (FIXTURES / "location_sub_area.html").read_text(),
    }
    async with catalogue_for(Site(pages)) as (catalogue, _):
        areas = await catalogue.children(Prefecture.TOKYO)
        sub_areas = await catalogue.children(Prefecture.TOKYO, "A1311")
        stations = await catalogue.children(Prefecture.TOKYO, "A131101")

    assert len(areas) == 31
    assert {area.kind for area in areas} == {LocationKind.AREA}
    assert codes(sub_areas)[0] == "A131101"
    assert len(stations) == 10
    first = stations[0]
    assert (first.kind, first.code) == (LocationKind.STATION, "R1157")
    assert first.area is not None
    assert first.area.code == "A1311"
    assert first.sub_area is not None
    assert first.sub_area.code == "A131101"


@pytest.mark.anyio
async def test_fresh_listing_sends_no_request_and_stale_listing_refetches() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, _):
        await catalogue.children(Prefecture.TOKYO)
        clock.now += 2 * DAY
        await catalogue.children(Prefecture.TOKYO)
        assert site.requests == ["/tokyo/"]

        clock.now += 29 * DAY
        await catalogue.children(Prefecture.TOKYO)

    assert site.requests == ["/tokyo/", "/tokyo/"]


@pytest.mark.anyio
async def test_vanished_child_is_evicted_with_its_descendants() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        await catalogue.children(Prefecture.TOKYO, "A131101")
        site.pages["/tokyo/A1311/"] = location_html(
            [TOKYO], "上野・浅草・日暮里", [("/tokyo/A1311/A131102/", "浅草")]
        )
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

    assert site.requests == ["/tokyo/"]


@pytest.mark.anyio
async def test_not_found_parent_is_evicted() -> None:
    site, clock = Site(tree()), Clock()
    async with catalogue_for(site, clock) as (catalogue, store):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        del site.pages["/tokyo/A1311/A131101/"]

        with pytest.raises(NotFoundError):
            await catalogue.children(Prefecture.TOKYO, "A131101")

        assert store.get("A131101") is None
        assert store.get("A131102") is not None


@pytest.mark.anyio
async def test_access_errors_pass_through_and_change_nothing() -> None:
    site = Site(tree())
    site.fail = True
    async with catalogue_for(site) as (catalogue, store):
        with pytest.raises(NetworkError):
            await catalogue.children(Prefecture.TOKYO)

        assert store.in_prefecture(Prefecture.TOKYO) == []
        assert store.listed_at("tokyo") is None


@pytest.mark.anyio
async def test_unknown_parents() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, _):
        # An unknown area can be fetched by its code alone...
        assert codes(await catalogue.children(Prefecture.TOKYO, "A1303")) == ["A130301", "A130302"]
        # ...an unknown sub-area cannot, and an area of another prefecture is refused.
        with pytest.raises(NotFoundError, match="list its parent first"):
            await catalogue.children(Prefecture.TOKYO, "A131199")
        with pytest.raises(NotFoundError, match="list its parent first"):
            await catalogue.children(Prefecture.OSAKA, "A1311")
        with pytest.raises(NotFoundError, match="not in osaka"):
            await catalogue.children(Prefecture.OSAKA, "A130301")


@pytest.mark.anyio
async def test_a_station_has_no_children() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        await catalogue.children(Prefecture.TOKYO, "A1311")
        await catalogue.children(Prefecture.TOKYO, "A131101")

        assert await catalogue.children(Prefecture.TOKYO, "R1157") == []
    assert len(site.requests) == 2


# --- 5.2 resolve ---------------------------------------------------------------


@pytest.mark.anyio
async def test_station_found_by_descending_from_a_cold_catalogue() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        resolution = await catalogue.resolve(Prefecture.TOKYO, "上野駅")

    assert site.requests == ["/tokyo/", "/tokyo/A1311/", "/tokyo/A1311/A131101/"]
    assert resolution.fetched == 3
    assert not resolution.incomplete
    best = resolution.matches[0]
    assert (best.kind, best.code, best.name) == (LocationKind.STATION, "R1157", "上野駅")
    assert best.area == Place(code="A1311", name="上野・浅草・日暮里")
    assert best.sub_area == Place(code="A131101", name="上野・御徒町・湯島")


@pytest.mark.anyio
async def test_a_known_name_costs_nothing() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        await catalogue.resolve(Prefecture.TOKYO, "上野駅")
        site.requests.clear()

        resolution = await catalogue.resolve(Prefecture.TOKYO, "上野駅")

    assert site.requests == []
    assert resolution.fetched == 0
    assert resolution.matches[0].code == "R1157"


@pytest.mark.anyio
async def test_the_branch_named_like_the_query_is_searched_first() -> None:
    site = Site(tree())
    async with catalogue_for(site) as (catalogue, _):
        resolution = await catalogue.resolve(Prefecture.TOKYO, "恵比寿駅")

    assert site.requests == ["/tokyo/", "/tokyo/A1303/", "/tokyo/A1303/A130302/"]
    assert resolution.matches[0].code == "R9001"


@pytest.mark.anyio
async def test_full_width_and_half_width_are_the_same() -> None:
    pages = tree()
    pages["/tokyo/A1301/"] = location_html(
        [TOKYO], "銀座・新橋・有楽町", [("/tokyo/A1301/A130199/", "ＯＢＰ")]
    )
    async with catalogue_for(Site(pages)) as (catalogue, _):
        await catalogue.children(Prefecture.TOKYO, "A1301")

        full = await catalogue.resolve(Prefecture.TOKYO, "ＯＢＰ")
        half = await catalogue.resolve(Prefecture.TOKYO, "OBP")

    assert codes(full.matches) == codes(half.matches) == ["A130199"]
    assert full.name == half.name == "OBP"


@pytest.mark.anyio
async def test_budget_exhausted_returns_no_match_marked_incomplete() -> None:
    site = Site(tree())
    async with catalogue_for(site, budget=2) as (catalogue, _):
        resolution = await catalogue.resolve(Prefecture.TOKYO, "どこにもない駅")

    assert len(site.requests) == 2
    assert resolution.matches == ()
    assert resolution.incomplete
    assert resolution.fetched == 2


@pytest.mark.anyio
async def test_a_complete_search_without_match_is_not_incomplete() -> None:
    async with catalogue_for(Site(tree()), budget=20) as (catalogue, _):
        resolution = await catalogue.resolve(Prefecture.TOKYO, "どこにもない")

    assert resolution.matches == ()
    assert not resolution.incomplete


@pytest.mark.anyio
async def test_closest_matches_are_returned_when_the_budget_runs_out() -> None:
    async with catalogue_for(Site(tree()), budget=1) as (catalogue, _):
        resolution = await catalogue.resolve(Prefecture.TOKYO, "上野駅")

    # Only /tokyo/ was fetched: its 上野 area is the closest match so far.
    assert codes(resolution.matches) == ["A1311"]
    assert resolution.incomplete


@pytest.mark.anyio
async def test_ranking_exact_before_prefix_and_kind_preference() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, _):
        await catalogue.resolve(Prefecture.TOKYO, "上野駅")

        ueno = await catalogue.resolve(Prefecture.TOKYO, "上野")
        stations = await catalogue.resolve(Prefecture.TOKYO, "上野", LocationKind.STATION)

    # 上野駅 without 駅 is exactly 上野; then the prefix matches, broadest first.
    assert codes(ueno.matches) == ["R1157", "A1311", "A131101"]
    assert codes(stations.matches) == ["R1157"]


@pytest.mark.anyio
async def test_an_empty_name_is_an_invalid_query() -> None:
    async with catalogue_for(Site(tree())) as (catalogue, _):
        with pytest.raises(InvalidQueryError):
            await catalogue.resolve(Prefecture.TOKYO, " 　")


@pytest.mark.anyio
async def test_a_branch_gone_during_resolution_is_skipped() -> None:
    pages = tree()
    del pages["/tokyo/A1311/"]
    site = Site(pages)
    async with catalogue_for(site) as (catalogue, store):
        resolution = await catalogue.resolve(Prefecture.TOKYO, "上野駅")

        assert store.get("A1311") is None
    assert "/tokyo/A1311/" in site.requests
    assert resolution.matches == ()


# --- 5.3 check, confirm, evict --------------------------------------------------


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

        settings = Settings(catalogue_fetch_budget=1)
        async with TabelogClient(settings) as client:
            built = LocationCatalogue.from_settings(client, store, settings)
            assert isinstance(built, LocationCatalogue)
