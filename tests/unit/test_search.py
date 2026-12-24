from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

import httpx2
import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient, validate_path
from umai_mcp.tabelog.errors import (
    AmbiguousLocationError,
    ChallengeBlockedError,
    InvalidQueryError,
    NetworkError,
    NotFoundError,
    ParseError,
    UpstreamError,
)
from umai_mcp.tabelog.models import (
    Alternative,
    BudgetBand,
    CriteriaComparison,
    Genre,
    Location,
    LocationInput,
    LocationKind,
    Meal,
    Place,
    Prefecture,
    Radius,
    SearchCriteria,
    SearchQuery,
    SearchStatus,
    Sort,
)
from umai_mcp.tabelog.paths import parse_location_path
from umai_mcp.tabelog.resolver import REDIRECT_PATH, SUGGEST_PATH, LocationResolver
from umai_mcp.tabelog.restaurants import RestaurantMemory
from umai_mcp.tabelog.search import (
    SearchOutcome,
    last_page,
    list_page_path,
    needs_list_page,
    parse_budget,
    parse_location,
    parse_page,
    parse_query,
    parse_radius,
    run_search,
    search_restaurants,
    top_page_path,
)

STATION = {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1157"}
PATHS: list[tuple[dict[str, object], str]] = [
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
    # Pages: the segment follows the genre, before the query string.
    (
        {"prefecture": "tokyo", "area": "A1302", "genre": "udon", "page": 2},
        "/tokyo/A1302/rstLst/udon/2/",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "genre": "udon", "page": 1},
        "/tokyo/A1302/rstLst/udon/",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "page": 3, "sort": "ranking"},
        "/tokyo/A1302/rstLst/3/?Srt=D&SrtT=rt&sort_mode=1",
    ),
    ({"prefecture": "tokyo", "page": 60}, "/tokyo/rstLst/60/"),
    # Radius: LstRange after the sort parameters.
    (
        {**STATION, "radius": 300},
        "/tokyo/A1311/A131101/R1157/rstLst/?LstRange=SF",
    ),
    (
        {**STATION, "radius": 1000, "sort": "ranking"},
        "/tokyo/A1311/A131101/R1157/rstLst/?Srt=D&SrtT=rt&sort_mode=1&LstRange=SB",
    ),
    (
        {**STATION, "radius": 500, "genre": "yakitori", "page": 2},
        "/tokyo/A1311/A131101/R1157/rstLst/yakitori/2/?LstRange=SG",
    ),
    # Lunch: the segment comes first; a lunch search always carries its budget (no limit: 0).
    (
        {"prefecture": "tokyo", "area": "A1302", "genre": "udon", "meal": "lunch"},
        "/tokyo/A1302/rstLst/lunch/udon/?LstCos=0&LstCosT=0&RdoCosTp=1",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "meal": "lunch"},
        "/tokyo/A1302/rstLst/lunch/?LstCos=0&LstCosT=0&RdoCosTp=1",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "genre": "udon", "meal": "lunch", "page": 2},
        "/tokyo/A1302/rstLst/lunch/udon/2/?LstCos=0&LstCosT=0&RdoCosTp=1",
    ),
    (
        {
            "prefecture": "tokyo",
            "area": "A1302",
            "genre": "udon",
            "meal": "lunch",
            "sort": "ranking",
        },
        "/tokyo/A1302/rstLst/lunch/udon/?Srt=D&SrtT=rtl&sort_mode=1&LstCos=0&LstCosT=0&RdoCosTp=1",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "meal": "lunch", "sort": "review_count"},
        "/tokyo/A1302/rstLst/lunch/?Srt=D&SrtT=rvcn&LstCos=0&LstCosT=0&RdoCosTp=1",
    ),
    (
        {
            "prefecture": "tokyo",
            "area": "A1302",
            "meal": "lunch",
            "budget_min": 1000,
            "budget_max": 2000,
        },
        "/tokyo/A1302/rstLst/lunch/?LstCos=1&LstCosT=2&RdoCosTp=1",
    ),
    # Budgets: dinner unless at lunch; band numbers; after the sort, before the radius.
    (
        {"prefecture": "tokyo", "area": "A1302", "budget_max": 5000},
        "/tokyo/A1302/rstLst/?LstCos=0&LstCosT=5&RdoCosTp=2",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "budget_min": 8000, "budget_max": 100_000},
        "/tokyo/A1302/rstLst/?LstCos=7&LstCosT=16&RdoCosTp=2",
    ),
    (
        {"prefecture": "tokyo", "area": "A1302", "budget_min": 1000},
        "/tokyo/A1302/rstLst/?LstCos=1&LstCosT=0&RdoCosTp=2",
    ),
    (
        {**STATION, "radius": 1000, "sort": "ranking", "budget_max": 3000},
        (
            "/tokyo/A1311/A131101/R1157/rstLst/?Srt=D&SrtT=rt&sort_mode=1"
            "&LstCos=0&LstCosT=3&RdoCosTp=2&LstRange=SB"
        ),
    ),
]


@pytest.mark.parametrize(("fields", "expected"), PATHS)
def test_list_page_path(fields: dict[str, object], expected: str) -> None:
    path = list_page_path(parse_query(fields))

    assert path == expected
    validate_path(path)  # the client would accept it


TOP_PAGES = [
    ({"prefecture": "tokyo"}, "/tokyo/"),
    ({"prefecture": "tokyo", "area": "A1303"}, "/tokyo/A1303/"),
    ({"prefecture": "tokyo", "area": "A1303", "sub_area": "A130302"}, "/tokyo/A1303/A130302/"),
    ({"prefecture": "tokyo", "area": "A1302", "sub_area": "A130204"}, "/tokyo/A1302/A130204/"),
    # A sub-area filed under a city area keeps its own code after the city's.
    ({"prefecture": "osaka", "area": "A2701", "sub_area": "A270202"}, "/osaka/A2701/A270202/"),
    (
        {"prefecture": "tokyo", "area": "A1303", "sub_area": "A130302", "station": "R1528"},
        "/tokyo/A1303/A130302/R1528/",
    ),
    ({"prefecture": "tokyo", "city": "C13114"}, "/tokyo/C13114/"),
    ({"prefecture": "tokyo", "city": "C13114", "town": "C36655"}, "/tokyo/C13114/C36655/"),
]


@pytest.mark.parametrize(("fields", "expected"), TOP_PAGES)
@pytest.mark.parametrize(
    "criteria", [{}, {"genre": "yakitori"}, {"sort": "ranking"}], ids=["plain", "genre", "sort"]
)
def test_top_page_path_has_no_genre_sort_or_query(
    fields: dict[str, str], expected: str, criteria: dict[str, str]
) -> None:
    path = top_page_path(parse_query(fields | criteria))

    assert path == expected
    validate_path(path)


@pytest.mark.parametrize(
    ("criteria", "expected"),
    [
        ({}, False),
        ({"sort": "standard"}, False),
        ({"genre": "yakitori"}, True),
        ({"sort": "ranking"}, True),
        ({"sort": "new_open"}, True),
    ],
)
def test_needs_list_page_for_a_genre_or_another_sort(
    criteria: dict[str, str], *, expected: bool
) -> None:
    assert needs_list_page(parse_query({"prefecture": "tokyo"} | criteria)) is expected


@pytest.mark.parametrize("sort", list(Sort))
@pytest.mark.parametrize("genre", [None, *Genre])
def test_every_built_path_is_fetchable(sort: Sort, genre: Genre | None) -> None:
    query = SearchQuery(prefecture=Prefecture.KYOTO, area="A2601", genre=genre, sort=sort)

    validate_path(list_page_path(query))
    validate_path(top_page_path(query))


@pytest.mark.parametrize(
    ("criteria", "expected"),
    [
        ({}, "/tokyo/C13114/C36655/rstLst/"),
        ({"genre": "yakitori"}, "/tokyo/C13114/C36655/rstLst/yakitori/"),
        (
            {"genre": "yakitori", "sort": "ranking"},
            "/tokyo/C13114/C36655/rstLst/yakitori/?Srt=D&SrtT=rt&sort_mode=1",
        ),
    ],
)
def test_list_page_path_of_a_town(criteria: dict[str, str], expected: str) -> None:
    query = parse_query({"prefecture": "tokyo", "city": "C13114", "town": "C36655"} | criteria)

    assert list_page_path(query) == expected
    assert list_page_path(parse_query({"prefecture": "tokyo", "city": "C13114"} | criteria)) == (
        expected.replace("C36655/", "")
    )


@pytest.mark.parametrize(("fields", "path"), TOP_PAGES)
def test_parse_location_path_round_trips(fields: dict[str, str], path: str) -> None:
    where = parse_location_path(Prefecture(fields["prefecture"]), path)

    assert top_page_path(parse_query(where.model_dump(exclude_none=True))) == path


@pytest.mark.parametrize(
    "path",
    [
        "/tokyo/A1311/A131101/R1157/rstLst/",
        "/tokyo/A1311/rstLst/yakitori/",
        "/tokyo/A1311/?vs=1",
        "/en/tokyo/A1311/",
        "/osaka/A2701/",  # another prefecture
        "/tokyo/A2701/",  # an Osaka area under tokyo
        "/tokyo/A1311/C13114/",
        "/tokyo/C13114/C36655/C1/",
        "/tokyo/A131101/",
        "/tokyo/13000001/",
        "/tokyo",
        "tokyo/A1311/",
    ],
)
def test_parse_location_path_rejects(path: str) -> None:
    with pytest.raises(ParseError):
        parse_location_path(Prefecture.TOKYO, path)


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


SOLVER_URL = "http://solver:8191"
SOLVER_SETTINGS = {"solver_mode": "solve", "solver_url": SOLVER_URL}
CHALLENGE = (FIXTURES / "cloudflare_challenge.html").read_text()


def challenge() -> httpx2.Response:
    return httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text=CHALLENGE)


def unused_solver(_request: httpx2.Request) -> httpx2.Response:
    msg = "the solver must not be called"
    raise AssertionError(msg)  # pragma: no cover


def client_for(
    site: Callable[[httpx2.Request], httpx2.Response],
    solver: Callable[[httpx2.Request], httpx2.Response] | None = None,
) -> TabelogClient:
    """A client on a mock site, with a mock solver when `solver` is given."""
    settings = Settings.model_validate({"cache_ttl": 0, **(SOLVER_SETTINGS if solver else {})})
    return TabelogClient(
        settings,
        transport=httpx2.MockTransport(site),
        solver_transport=httpx2.MockTransport(solver) if solver else None,
        sleep=no_sleep,
    )


@pytest.mark.anyio
async def test_list_page_is_fetched_once_when_a_solver_is_configured() -> None:
    site = Site(fixture_response("ranking"))
    query = parse_query(ISSUE_EXAMPLE)

    async with client_for(site, unused_solver) as client:
        searched = await search_restaurants(client, query)

    assert [request.url.raw_path.decode() for request in site.requests] == [
        "/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1"
    ]
    assert searched.results.path == list_page_path(query)
    assert searched.results.total == 98
    assert len(searched.results.restaurants) == 5  # the fixture's first page
    assert searched.applied == SearchCriteria(genre=Genre.UDON, sort=Sort.RANKING)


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


def restaurants(total: int, name: str) -> str:
    item = (
        '<div class="list-rst" data-rst-id="13000001">'
        f'<a class="list-rst__rst-name-target" href="{SITE_URL}/tokyo/A1311/A131101/13000001/">'
        f"{name}</a></div>"
    )
    return (
        f'<div class="c-page-count">全 {total} 件</div>'
        f'<div class="js-rstlist-info">{item if total else ""}</div>'
    )


def top_page(
    trail: list[tuple[str, str]],
    current: str,
    children: Sequence[tuple[str, str]] = (),
    total: int = 100,
) -> str:
    """A location's top page: the area picker and the location's restaurants."""
    links = "".join(
        f'<li class="list-balloon__list-item"><a href="{SITE_URL}{href}">{name}</a></li>'
        for href, name in children
    )
    return (
        "<html><head><title>グルメ</title></head><body>"
        f'<div id="js-leftnavi-area-balloon">{crumbs(trail, current)}<ul>{links}</ul></div>'
        f"{restaurants(total, 'Top Restaurant')}</body></html>"
    )


def list_page(trail: list[tuple[str, str]], current: str, total: int = 1) -> str:
    return (
        "<html><head><title>一覧</title></head><body>"
        f"{crumbs(trail, current)}{restaurants(total, 'Restaurant 1')}</body></html>"
    )


TOKYO = ("/tokyo/", "東京都")
UENO_AREA = ("/tokyo/A1311/", "上野・浅草・日暮里")
UENO = ("/tokyo/A1311/A131101/", "上野・御徒町・湯島")
UENO_STATION = "/tokyo/A1311/A131101/R1157/"
UENO_STATION_YAKITORI = "/tokyo/A1311/A131101/R1157/rstLst/yakitori/"
UENO_STATION_YAKITORI_RANKING = f"{UENO_STATION_YAKITORI}?Srt=D&SrtT=rt&sort_mode=1"
UENO_CODES = {"area": "A1311", "sub_area": "A131101", "station": "R1157"}


KNOWN_UENO = Location(
    prefecture=Prefecture.TOKYO, area=Place(code="A1311"), sub_area=Place(code="A131101")
)


def tokyo() -> dict[str, str | httpx2.Response | Exception]:
    return {
        "/tokyo/": top_page([], "東京都", [("/tokyo/A1311/", "上野・浅草・日暮里")], 139_000),
        "/tokyo/A1311/": top_page(
            [TOKYO], "上野・浅草・日暮里", [("/tokyo/A1311/A131101/", "上野・御徒町・湯島")]
        ),
        "/tokyo/A1311/A131101/": top_page(
            [TOKYO, UENO_AREA],
            "上野・御徒町・湯島",
            [("/tokyo/A1311/A131101/R1157/rstLst/", "上野駅")],
        ),
        UENO_STATION: top_page([TOKYO, UENO_AREA, UENO], "上野駅", total=1_676),
        UENO_STATION_YAKITORI: list_page([TOKYO, UENO_AREA, UENO], "上野駅", total=1),
        UENO_STATION_YAKITORI_RANKING: list_page([TOKYO, UENO_AREA, UENO], "上野駅", total=1),
        "/tokyo/A1330/": top_page([TOKYO], "新しいエリア"),
        "/tokyo/A1311/A131101/rstLst/tapioca/": list_page(
            [TOKYO, UENO_AREA], "上野・御徒町・湯島", 0
        ),
    }


class Pages:
    """Serves pages (or canned responses) by path, 404 otherwise, and records the paths."""

    def __init__(self, pages: Mapping[str, str | httpx2.Response | Exception]) -> None:
        self.pages = dict(pages)
        self.requests: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        self.requests.append(path)
        page = self.pages.get(path)
        if page is None:
            return httpx2.Response(404, text="")
        if isinstance(page, Exception):
            raise page
        if isinstance(page, httpx2.Response):
            return page
        return httpx2.Response(200, text=page)


@asynccontextmanager
async def searching(
    site: Pages, solver: Callable[[httpx2.Request], httpx2.Response] | None = None
) -> AsyncGenerator[tuple[TabelogClient, LocationCatalogue, LocationResolver]]:
    """A client, catalogue and resolver on `site`; with `solver`, a solver is configured."""
    store = CatalogueStore.open(None)
    async with client_for(site, solver) as client:
        yield (
            client,
            LocationCatalogue(client, store, max_age=30 * 86_400),
            LocationResolver(client, store, max_age=30 * 86_400),
        )
    store.close()


def suggest(text: str) -> str:
    """The suggestion path the resolver requests for `text`."""
    return f"{SUGGEST_PATH}?{urlencode({'area': text})}"


def suggestions(*entries: tuple[str, str, str]) -> httpx2.Response:
    """A suggestion answer listing (name, type, typeId) entries."""
    result = [
        {"name": n, "type": t, "typeId": i, "latitude": 0, "longitude": 0} for n, t, i in entries
    ]
    return httpx2.Response(200, json={"suggestResult": result})


def redirect_from(name: str, type_: str, type_id: str) -> str:
    """The search-form path the resolver reads a place's redirect from."""
    return f"{REDIRECT_PATH}?{urlencode({'sa': name, 'area_id': type_id, 'area_datatype': type_})}"


def to(path: str) -> httpx2.Response:
    return httpx2.Response(302, headers={"location": f"{SITE_URL}{path}rstLst/?vs=1"})


UENO_SUGGESTED = ("上野駅", "RailroadStation", "1157")
NAMES = {
    suggest("上野駅"): suggestions(UENO_SUGGESTED, ("上野御徒町駅", "RailroadStation", "1937")),
    redirect_from(*UENO_SUGGESTED): to("/tokyo/A1311/A131101/R1157/"),
}


def where(**fields: str) -> LocationInput:
    return parse_location({"prefecture": "tokyo", **fields})


@pytest.mark.anyio
async def test_yakitori_around_a_station_by_name() -> None:
    site = Pages(tokyo() | NAMES)
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(name="上野駅"), genre=Genre.YAKITORI
        )

    assert site.requests == [
        suggest("上野駅"),
        redirect_from(*UENO_SUGGESTED),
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
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(**UENO_CODES), genre=Genre.YAKITORI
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
    async with searching(site) as (client, catalogue, resolver):
        catalogue.learn(KNOWN_UENO)  # as a resolved name records it
        site.requests.clear()

        with pytest.raises(NotFoundError, match="A131101 is in A1311"):
            await run_search(client, catalogue, resolver, where(area="A1302", sub_area="A131101"))

    assert site.requests == []


@pytest.mark.anyio
async def test_an_unknown_location_goes_to_the_site_and_is_added() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(client, catalogue, resolver, where(area="A1330"))

        assert site.requests == ["/tokyo/A1330/"]
        assert outcome.location.name == "新しいエリア"
        assert catalogue.locate(Prefecture.TOKYO, "A1330") is not None


@pytest.mark.anyio
async def test_zero_results_keep_and_confirm_the_location() -> None:
    site = Pages(tokyo())
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client,
            catalogue,
            resolver,
            where(area="A1311", sub_area="A131101"),
            genre=Genre.TAPIOCA,
        )

        assert outcome.total == 0
        assert catalogue.locate(Prefecture.TOKYO, "A131101") is not None


@pytest.mark.anyio
async def test_not_found_evicts_the_location() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        catalogue.learn(KNOWN_UENO)  # as a resolved name records it
        del site.pages["/tokyo/A1311/A131101/"]  # the site no longer has it

        with pytest.raises(NotFoundError):
            await run_search(client, catalogue, resolver, where(area="A1311", sub_area="A131101"))

        assert catalogue.locate(Prefecture.TOKYO, "A131101") is None
        assert catalogue.locate(Prefecture.TOKYO, "A1311") is not None


@pytest.mark.anyio
async def test_a_prefecture_only_search() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(client, catalogue, resolver, where())

    assert site.requests == ["/tokyo/"]
    assert outcome.total == 139_000
    assert outcome.location.kind is LocationKind.PREFECTURE
    assert outcome.location.name == "東京都"


@pytest.mark.anyio
async def test_a_name_with_codes_is_an_invalid_query() -> None:
    with pytest.raises(InvalidQueryError, match="not both"):
        where(name="上野駅", area="A1311")


@pytest.mark.anyio
async def test_a_name_not_found() -> None:
    site = Pages(tokyo() | {suggest("上野"): suggestions(UENO_SUGGESTED)})
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(NotFoundError, match="no place in tokyo is named 上野") as caught:
            await run_search(client, catalogue, resolver, where(name="上野"))

    assert caught.value.alternatives == (Alternative(name="上野駅", kind=LocationKind.STATION),)
    assert site.requests == [suggest("上野")]  # no restaurant page


@pytest.mark.anyio
async def test_an_ambiguous_name_fetches_no_restaurant_page() -> None:
    towns = [(f"本町(東京都 区{n})", "Town", f"9000{n}") for n in range(1, 5)]
    site = Pages(tokyo() | {suggest("本町"): suggestions(*towns)})
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(AmbiguousLocationError) as caught:
            await run_search(client, catalogue, resolver, where(name="本町"))

    assert [a.name for a in caught.value.alternatives] == [name for name, _, _ in towns]
    assert site.requests == [suggest("本町")]


@pytest.mark.anyio
async def test_kind_narrows_the_name() -> None:
    fuchu = [
        ("府中町", "Area2", "A340105"),
        ("府中町", "AddressMaster", "34302"),
        ("府中町(広島県 府中市)", "Town", "39999"),
    ]
    sub_area = "/hiroshima/A3401/A340105/"
    pages = {
        suggest("府中町"): suggestions(*fuchu),
        redirect_from(*fuchu[0]): to(sub_area),
        sub_area: top_page([("/hiroshima/", "広島県"), ("/hiroshima/A3401/", "広島市")], "府中町"),
    }
    site = Pages(pages)
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(
            client,
            catalogue,
            resolver,
            parse_location({"prefecture": "hiroshima", "name": "府中町", "kind": "sub_area"}),
        )

    assert site.requests == [suggest("府中町"), redirect_from(*fuchu[0]), sub_area]
    assert (outcome.location.kind, outcome.location.code) == (LocationKind.SUB_AREA, "A340105")


@pytest.mark.anyio
async def test_a_match_outside_the_prefecture_is_not_found() -> None:
    honmachi = ("本町駅", "RailroadStation", "9135")
    pages = {
        suggest("本町駅"): suggestions(honmachi),
        redirect_from(*honmachi): to("/osaka/A2701/A270101/R9135/"),
    }
    site = Pages(pages)
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(NotFoundError):
            await run_search(client, catalogue, resolver, where(name="本町駅"))

    assert site.requests == [suggest("本町駅"), redirect_from(*honmachi)]


NAKANO = ("中野区", "AddressMaster", "13114")
NAKANO_HONMACHI = ("本町(東京都 中野区)", "Town", "36655")
CITY_PAGES = {
    suggest("中野区"): suggestions(NAKANO),
    suggest("本町"): suggestions(("本町駅", "RailroadStation", "9135"), NAKANO_HONMACHI),
    redirect_from(*NAKANO): to("/tokyo/C13114/"),
    redirect_from(*NAKANO_HONMACHI): to("/tokyo/C13114/C36655/"),
    "/tokyo/C13114/": top_page([TOKYO], "中野区", total=2_779),
    "/tokyo/C13114/C36655/": top_page(
        [TOKYO, ("/tokyo/C13114/rstLst/", "中野区")], "本町", total=231
    ),
}


@pytest.mark.anyio
async def test_ward_without_genre() -> None:
    site = Pages(CITY_PAGES)
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(client, catalogue, resolver, where(name="中野区"))

    assert site.requests[-1] == "/tokyo/C13114/"
    assert outcome.status is SearchStatus.COMPLETE
    assert outcome.total == 2_779
    assert (outcome.location.kind, outcome.location.code, outcome.location.name) == (
        LocationKind.CITY,
        "C13114",
        "中野区",
    )


@pytest.mark.anyio
async def test_town_with_a_genre_and_no_solver() -> None:
    site = Pages(CITY_PAGES)
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(name="本町(東京都 中野区)"), genre=Genre.YAKITORI
        )

    assert site.requests == [
        suggest("本町"),  # the base name: tabelog.com suggests nothing for a qualified one
        redirect_from(*NAKANO_HONMACHI),
        "/tokyo/C13114/C36655/",
    ]
    assert outcome.status is SearchStatus.PARTIAL
    assert outcome.location_name == "本町(東京都 中野区)"
    assert outcome.location.town == Place(code="C36655", name="本町")
    assert outcome.location.city == Place(code="C13114", name="中野区")


def test_a_kind_without_a_name_is_an_invalid_query() -> None:
    with pytest.raises(InvalidQueryError, match="give a name with it") as caught:
        where(area="A1311", kind="area")

    assert caught.value.fields == ("area", "kind")


# --- page choice and fallback (search-without-solver design D1, D2) -------------

PLAIN = SearchCriteria()
YAKITORI_RANKING = SearchCriteria(genre=Genre.YAKITORI, sort=Sort.RANKING)


def failing_solver(_request: httpx2.Request) -> httpx2.Response:
    msg = "solver down"
    raise httpx2.ConnectError(msg)


def challenged_again(_request: httpx2.Request) -> httpx2.Response:
    solution: dict[str, object] = {
        "url": SITE_URL,
        "status": 200,
        "response": CHALLENGE,
        "cookies": [],
        "userAgent": "UA",
    }
    return httpx2.Response(200, json={"status": "ok", "message": "", "solution": solution})


def degraded(logs: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    return [entry for entry in logs if entry["event"] == "search.degraded"]


@pytest.mark.anyio
async def test_station_without_genre_uses_the_top_page() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        with capture_logs() as logs:
            outcome = await run_search(client, catalogue, resolver, where(**UENO_CODES))

    assert site.requests == [UENO_STATION]
    assert outcome.path == UENO_STATION
    assert outcome.total == 1_676
    assert outcome.status is SearchStatus.COMPLETE
    assert (outcome.criteria.requested, outcome.criteria.applied) == (PLAIN, PLAIN)
    assert degraded(logs) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ({}, "/tokyo/"),
        ({"area": "A1311"}, "/tokyo/A1311/"),
        ({"area": "A1311", "sub_area": "A131101"}, "/tokyo/A1311/A131101/"),
    ],
)
async def test_top_page_at_every_depth(codes: dict[str, str], expected: str) -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(client, catalogue, resolver, where(**codes))

    assert site.requests == [expected]
    assert outcome.status is SearchStatus.COMPLETE


@pytest.mark.anyio
async def test_genre_and_ranking_without_a_solver_use_the_top_page() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        with capture_logs() as logs:
            outcome = await run_search(
                client,
                catalogue,
                resolver,
                where(**UENO_CODES),
                genre=Genre.YAKITORI,
                sort=Sort.RANKING,
            )

    assert site.requests == [UENO_STATION]  # no rstLst page
    assert outcome.status is SearchStatus.PARTIAL
    assert outcome.criteria.requested == YAKITORI_RANKING
    assert outcome.criteria.applied == PLAIN
    assert outcome.total == 1_676  # the location's restaurants, not yakitori's
    [warning] = degraded(logs)
    assert warning["log_level"] == "warning"
    assert (warning["cause"], warning["path"]) == ("solver_off", UENO_STATION)
    assert (warning["genre"], warning["sort"]) == ("yakitori", "ranking")


@pytest.mark.anyio
async def test_sort_only_without_a_solver_uses_the_top_page() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(area="A1311"), sort=Sort.REVIEW_COUNT
        )

    assert site.requests == ["/tokyo/A1311/"]
    assert outcome.status is SearchStatus.PARTIAL


@pytest.mark.anyio
async def test_complete_search_with_a_working_solver() -> None:
    site = Pages(tokyo())
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client,
            catalogue,
            resolver,
            where(**UENO_CODES),
            genre=Genre.YAKITORI,
            sort=Sort.RANKING,
        )

    assert site.requests == [UENO_STATION_YAKITORI_RANKING]
    assert outcome.status is SearchStatus.COMPLETE
    assert outcome.criteria.requested == outcome.criteria.applied == YAKITORI_RANKING


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("solver", "cause"),
    [(failing_solver, "solver_failed"), (challenged_again, "still_challenged")],
    ids=["solver-fails", "still-challenged"],
)
async def test_a_failed_solve_falls_back_to_the_top_page(
    solver: Callable[[httpx2.Request], httpx2.Response], cause: str
) -> None:
    site = Pages(tokyo() | {UENO_STATION_YAKITORI: challenge()})
    async with searching(site, solver) as (client, catalogue, resolver):
        with capture_logs() as logs:
            outcome = await run_search(
                client, catalogue, resolver, where(**UENO_CODES), genre=Genre.YAKITORI
            )

    assert site.requests == [UENO_STATION_YAKITORI, UENO_STATION]
    assert outcome.status is SearchStatus.PARTIAL
    assert outcome.path == UENO_STATION
    assert [r.name for r in outcome.restaurants] == ["Top Restaurant"]
    assert [entry["cause"] for entry in degraded(logs)] == [cause]
    assert "cause" not in outcome.model_dump()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx2.Response(404, text=""), NotFoundError),
        (httpx2.Response(503, text=""), UpstreamError),
        (httpx2.ConnectError("down"), NetworkError),
    ],
    ids=["not-found", "server-error", "network"],
)
async def test_other_list_page_errors_do_not_fall_back(
    response: httpx2.Response | Exception, error: type[Exception]
) -> None:
    site = Pages(tokyo() | {UENO_STATION_YAKITORI: response})
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        with pytest.raises(error):
            await run_search(client, catalogue, resolver, where(**UENO_CODES), genre=Genre.YAKITORI)

    assert site.requests == [UENO_STATION_YAKITORI]


@pytest.mark.anyio
@pytest.mark.parametrize("solver", [None, failing_solver], ids=["solver-off", "solver-fails"])
async def test_a_challenged_top_page_ends_the_search(
    solver: Callable[[httpx2.Request], httpx2.Response] | None,
) -> None:
    site = Pages({UENO_STATION_YAKITORI: challenge(), UENO_STATION: challenge()})
    async with searching(site, solver) as (client, catalogue, resolver):
        with pytest.raises(ChallengeBlockedError):
            await run_search(client, catalogue, resolver, where(**UENO_CODES), genre=Genre.YAKITORI)

    expected = [UENO_STATION] if solver is None else [UENO_STATION_YAKITORI, UENO_STATION]
    assert site.requests == expected


@pytest.mark.anyio
async def test_the_top_page_confirms_the_location() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        assert catalogue.locate(Prefecture.TOKYO, "R1157") is None

        await run_search(client, catalogue, resolver, where(**UENO_CODES))

        assert catalogue.locate(Prefecture.TOKYO, "R1157") is not None


@pytest.mark.parametrize("status", list(SearchStatus))
def test_outcome_status_must_follow_the_criteria(status: SearchStatus) -> None:
    criteria = CriteriaComparison(requested=YAKITORI_RANKING, applied=PLAIN)
    fields = {
        "path": "/tokyo/",
        "location": Location(prefecture=Prefecture.TOKYO),
        "location_name": None,
        "other_matches": (),
        "total": 0,
        "restaurants": (),
        "page": 1,
        "last_page": 1,
        "status": status,
        "criteria": criteria,
    }

    if status is SearchStatus.PARTIAL:
        assert SearchOutcome.model_validate(fields).status is SearchStatus.PARTIAL
    else:
        with pytest.raises(ValidationError, match="contradicts the criteria"):
            SearchOutcome.model_validate(fields)


# --- run_search: the restaurants it keeps -----------------------------------------


@pytest.mark.anyio
async def test_a_search_keeps_its_restaurants_without_fetching_them() -> None:
    site = Pages(tokyo())
    memory = RestaurantMemory(100)
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        await run_search(
            client, catalogue, resolver, where(**UENO_CODES), genre=Genre.YAKITORI, memory=memory
        )

    kept = memory.summary("13000001")
    assert kept is not None
    assert kept.name == "Restaurant 1"
    assert site.requests == [UENO_STATION_YAKITORI]  # no restaurant page


@pytest.mark.anyio
async def test_a_failed_search_keeps_nothing() -> None:
    site = Pages({})
    memory = RestaurantMemory(100)
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        with pytest.raises(NotFoundError):
            await run_search(
                client,
                catalogue,
                resolver,
                where(**UENO_CODES),
                genre=Genre.YAKITORI,
                memory=memory,
            )

    assert memory.summary("13000001") is None


# --- pages and the station radius (search-pagination-radius) ----------------------

UENO_LIST = "/tokyo/A1311/A131101/R1157/rstLst/"
UENO_PAGE_2 = f"{UENO_LIST}2/"
UENO_300M = f"{UENO_LIST}?LstRange=SF"
TRAIL: list[tuple[str, str]] = [TOKYO, UENO_AREA, UENO]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, False),
        ({"page": 1}, False),
        ({"page": 2}, True),
        ({**STATION, "radius": 300}, True),
    ],
)
def test_needs_list_page_for_a_page_or_a_radius(fields: dict[str, object], expected: bool) -> None:  # noqa: FBT001
    assert needs_list_page(parse_query({"prefecture": "tokyo"} | fields)) is expected


@pytest.mark.parametrize(
    ("fields", "blamed"),
    [
        ({"page": 0}, ("page",)),
        ({"page": 1.5}, ("page",)),
        ({"radius": 300}, ("radius",)),
        ({"area": "A1311", "radius": 300}, ("radius",)),
        (STATION | {"radius": 400}, ("radius",)),
    ],
)
def test_page_and_radius_are_validated_with_their_names(
    fields: dict[str, object], blamed: tuple[str, ...]
) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_query({"prefecture": "tokyo"} | fields)

    assert caught.value.fields == blamed


@pytest.mark.parametrize(("value", "expected"), [(1, 1), (60, 60), (2.0, 2)])
def test_parse_page(value: object, expected: int) -> None:
    assert parse_page(value, 60) == expected


@pytest.mark.parametrize("value", [0, -1, 61, 1.5, "2", None, True])
def test_parse_page_rejects_what_is_not_a_page(value: object) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_page(value, 60)

    assert caught.value.fields == ("page",)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (800, Radius.M800),
        (800.0, Radius.M800),
        (300, Radius.M300),
        (10_000, Radius.M10000),
    ],
)
def test_parse_radius(value: object, expected: Radius | None) -> None:
    assert parse_radius(value) is expected


@pytest.mark.parametrize("value", [0, 400, -300, 300.5, "300", True])
def test_parse_radius_rejects_other_distances(value: object) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_radius(value)

    assert caught.value.fields == ("radius",)


@pytest.mark.parametrize(
    ("total", "max_page", "expected"),
    [(0, 60, 1), (1, 60, 1), (20, 60, 1), (21, 60, 2), (95, 60, 5), (139_000, 60, 60), (95, 3, 3)],
)
def test_last_page(total: int, max_page: int, expected: int) -> None:
    assert last_page(total, max_page) == expected


def paged(total: int) -> dict[str, str | httpx2.Response | Exception]:
    return tokyo() | {UENO_PAGE_2: list_page(TRAIL, "上野駅", total=total)}


@pytest.mark.anyio
async def test_page_2_is_the_list_page_alone() -> None:
    site = Pages(paged(95))
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(client, catalogue, resolver, where(**UENO_CODES), page=2)

    assert site.requests == [UENO_PAGE_2]
    assert (outcome.page, outcome.last_page, outcome.total) == (2, 5, 95)
    assert outcome.status is SearchStatus.COMPLETE


@pytest.mark.anyio
async def test_the_first_page_and_the_last_page_of_a_plain_search() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        default = await run_search(client, catalogue, resolver, where(**UENO_CODES))
        capped = await run_search(client, catalogue, resolver, where(**UENO_CODES), max_page=10)
        uncapped = await run_search(client, catalogue, resolver, where(**UENO_CODES), max_page=99)

    assert (default.page, default.last_page) == (1, 60)  # 1,676 restaurants: 84 pages, capped
    assert capped.last_page == 10
    assert uncapped.last_page == 84


@pytest.mark.anyio
@pytest.mark.parametrize("solver", [None, failing_solver], ids=["solver-off", "solver-fails"])
async def test_a_challenged_page_2_fails_and_never_falls_back(
    solver: Callable[[httpx2.Request], httpx2.Response] | None,
) -> None:
    site = Pages(tokyo() | {UENO_PAGE_2: challenge()})
    async with searching(site, solver) as (client, catalogue, resolver):
        with pytest.raises(ChallengeBlockedError):
            await run_search(client, catalogue, resolver, where(**UENO_CODES), page=2)

    assert site.requests == [UENO_PAGE_2]  # not the top page, nothing else


@pytest.mark.anyio
@pytest.mark.parametrize(
    "answer",
    [httpx2.Response(404, text=""), list_page(TRAIL, "上野駅", total=0)],
    ids=["not-found", "no-restaurants"],
)
async def test_a_page_that_does_not_exist_is_an_invalid_page_and_keeps_the_location(
    answer: str | httpx2.Response,
) -> None:
    site = Pages(tokyo() | {f"{UENO_LIST}9/": answer})
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        await run_search(client, catalogue, resolver, where(**UENO_CODES))
        with pytest.raises(InvalidQueryError) as caught:
            await run_search(client, catalogue, resolver, where(**UENO_CODES), page=9)

        assert catalogue.locate(Prefecture.TOKYO, "R1157") is not None

    assert caught.value.fields == ("page",)


@pytest.mark.anyio
async def test_a_radius_without_a_solver_is_partial_and_uses_the_top_page() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        with capture_logs() as logs:
            outcome = await run_search(
                client, catalogue, resolver, where(**UENO_CODES), radius=Radius.M300
            )

    assert site.requests == [UENO_STATION]
    assert outcome.status is SearchStatus.PARTIAL
    assert outcome.criteria.requested.radius is Radius.M300
    assert outcome.criteria.applied.radius is None
    assert [entry["radius"] for entry in degraded(logs)] == [300]


@pytest.mark.anyio
async def test_a_radius_with_a_solver_is_applied() -> None:
    site = Pages(tokyo() | {UENO_300M: list_page(TRAIL, "上野駅", total=40)})
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(**UENO_CODES), radius=Radius.M300
        )

    assert site.requests == [UENO_300M]
    assert outcome.status is SearchStatus.COMPLETE
    assert outcome.criteria.applied.radius is Radius.M300
    assert outcome.model_dump(mode="json")["criteria"]["applied"]["radius"] == 300


@pytest.mark.anyio
async def test_a_radius_for_a_name_that_is_not_a_station_is_an_invalid_query() -> None:
    site = Pages(tokyo() | CITY_PAGES)
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(InvalidQueryError) as caught:
            await run_search(client, catalogue, resolver, where(name="中野区"), radius=Radius.M300)

    assert caught.value.fields == ("radius",)
    assert "/tokyo/C13114/" not in site.requests


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["city", "sub_area", "area", "town"])
async def test_a_radius_with_a_name_of_another_kind_fails_before_any_request(kind: str) -> None:
    site = Pages(tokyo() | CITY_PAGES)
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(InvalidQueryError) as caught:
            await run_search(
                client, catalogue, resolver, where(name="中野区", kind=kind), radius=Radius.M300
            )

    assert caught.value.fields == ("radius",)
    assert site.requests == []


@pytest.mark.anyio
async def test_the_default_radius_with_a_name_of_another_kind_is_a_plain_search() -> None:
    site = Pages(tokyo() | CITY_PAGES)
    async with searching(site) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(name="中野区", kind="city"), radius=Radius.M800
        )

    assert site.requests[-1] == "/tokyo/C13114/"
    assert outcome.status is SearchStatus.COMPLETE
    assert outcome.criteria.requested.radius is None


@pytest.mark.anyio
@pytest.mark.parametrize("kind", [None, "station"])
async def test_a_radius_with_a_station_name_is_searched(kind: str | None) -> None:
    fields = {"name": "上野駅"} | ({"kind": kind} if kind else {})
    site = Pages(tokyo() | NAMES | {UENO_300M: list_page(TRAIL, "上野駅", total=40)})
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(client, catalogue, resolver, where(**fields), radius=Radius.M300)

    assert site.requests[-1] == UENO_300M
    assert outcome.criteria.applied.radius is Radius.M300


# --- meal and budget (search-meal-budget) ------------------------------------------


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"meal": "lunch"}, True),
        ({"budget_max": 5000}, True),
        ({"budget_min": 1000}, True),
    ],
)
def test_needs_list_page_for_a_meal_or_a_budget(fields: dict[str, object], expected: bool) -> None:  # noqa: FBT001
    assert needs_list_page(parse_query({"prefecture": "tokyo"} | fields)) is expected


@pytest.mark.parametrize(
    ("fields", "blamed"),
    [
        ({"meal": "dinner"}, ("meal",)),
        ({"genre": "lunch"}, ("genre",)),
        ({"budget_max": 4500}, ("budget_max",)),
        ({"budget_min": 0}, ("budget_min",)),
        ({"budget_min": 5000, "budget_max": 3000}, ("budget_min", "budget_max")),
        (
            {"area": "A1311", "budget_min": 5000, "budget_max": 3000},
            ("budget_min", "budget_max"),
        ),
    ],
)
def test_meal_and_budget_are_validated_with_their_names(
    fields: dict[str, object], blamed: tuple[str, ...]
) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_query({"prefecture": "tokyo"} | fields)

    assert caught.value.fields == blamed


def test_an_equal_budget_range_is_valid() -> None:
    query = parse_query({"prefecture": "tokyo", "budget_min": 3000, "budget_max": 3000})

    assert query.budget_min is query.budget_max


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (1000, BudgetBand.Y1000),
        (5000.0, BudgetBand.Y5000),
        (100_000, BudgetBand.Y100000),
    ],
)
def test_parse_budget(value: object, expected: BudgetBand | None) -> None:
    assert parse_budget(value, "budget_max") is expected


@pytest.mark.parametrize("value", [0, 4500, -1000, 1000.5, "2000", True, 120_000])
def test_parse_budget_rejects_what_is_not_a_band_and_names_the_argument(value: object) -> None:
    with pytest.raises(InvalidQueryError) as caught:
        parse_budget(value, "budget_min")

    assert caught.value.fields == ("budget_min",)
    assert "1000, 2000, 3000" in str(caught.value)


UENO_LUNCH = f"{UENO_LIST}lunch/?LstCos=0&LstCosT=0&RdoCosTp=1"
UENO_LUNCH_BUDGET = f"{UENO_LIST}lunch/?LstCos=1&LstCosT=2&RdoCosTp=1"


@pytest.mark.anyio
async def test_a_lunch_budget_search_with_a_solver_is_applied() -> None:
    site = Pages(tokyo() | {UENO_LUNCH_BUDGET: list_page(TRAIL, "上野駅", total=30)})
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client,
            catalogue,
            resolver,
            where(**UENO_CODES),
            meal=Meal.LUNCH,
            budget_min=BudgetBand.Y1000,
            budget_max=BudgetBand.Y2000,
        )

    assert site.requests == [UENO_LUNCH_BUDGET]
    assert outcome.status is SearchStatus.COMPLETE
    applied = outcome.model_dump(mode="json")["criteria"]["applied"]
    assert (applied["meal"], applied["budget_min"], applied["budget_max"]) == ("lunch", 1000, 2000)


@pytest.mark.anyio
async def test_a_lunch_search_without_a_budget_asks_for_no_limit() -> None:
    site = Pages(tokyo() | {UENO_LUNCH: list_page(TRAIL, "上野駅", total=30)})
    async with searching(site, unused_solver) as (client, catalogue, resolver):
        outcome = await run_search(
            client, catalogue, resolver, where(**UENO_CODES), meal=Meal.LUNCH
        )

    assert site.requests == [UENO_LUNCH]
    assert outcome.criteria.applied.budget_max is None


@pytest.mark.anyio
@pytest.mark.parametrize("solver", [None, failing_solver], ids=["solver-off", "solver-fails"])
async def test_meal_and_budget_that_cannot_be_applied_make_the_search_partial(
    solver: Callable[[httpx2.Request], httpx2.Response] | None,
) -> None:
    site = Pages(tokyo() | {UENO_LUNCH_BUDGET: challenge()})
    async with searching(site, solver) as (client, catalogue, resolver):
        with capture_logs() as logs:
            outcome = await run_search(
                client,
                catalogue,
                resolver,
                where(**UENO_CODES),
                meal=Meal.LUNCH,
                budget_min=BudgetBand.Y1000,
                budget_max=BudgetBand.Y2000,
            )

    assert site.requests[-1] == UENO_STATION
    assert outcome.status is SearchStatus.PARTIAL
    requested = outcome.criteria.requested
    assert (requested.meal, requested.budget_max) == (Meal.LUNCH, BudgetBand.Y2000)
    assert outcome.criteria.applied.meal is None
    assert outcome.criteria.applied.budget_min is None
    entry = degraded(logs)[0]
    assert (entry["meal"], entry["budget_min"], entry["budget_max"]) == ("lunch", 1000, 2000)


@pytest.mark.anyio
async def test_a_budget_the_wrong_way_round_fails_before_any_request() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(InvalidQueryError) as caught:
            await run_search(
                client,
                catalogue,
                resolver,
                where(**UENO_CODES),
                budget_min=BudgetBand.Y5000,
                budget_max=BudgetBand.Y3000,
            )

    assert caught.value.fields == ("budget_min", "budget_max")
    assert site.requests == []


@pytest.mark.anyio
async def test_a_budget_the_wrong_way_round_fails_before_a_name_is_looked_up() -> None:
    site = Pages(tokyo())
    async with searching(site) as (client, catalogue, resolver):
        with pytest.raises(InvalidQueryError) as caught:
            await run_search(
                client,
                catalogue,
                resolver,
                where(name="上野駅"),
                budget_min=BudgetBand.Y5000,
                budget_max=BudgetBand.Y3000,
            )

    assert caught.value.fields == ("budget_min", "budget_max")
    assert site.requests == []
