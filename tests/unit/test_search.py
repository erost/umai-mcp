from pathlib import Path

import httpx2
import pytest

from tabelog_mcp.config import Settings
from tabelog_mcp.tabelog.client import TabelogClient, validate_path
from tabelog_mcp.tabelog.errors import ChallengeBlockedError, InvalidQueryError, NotFoundError
from tabelog_mcp.tabelog.models import Genre, Prefecture, SearchQuery, Sort
from tabelog_mcp.tabelog.search import build_search_path, parse_query, search_restaurants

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


@pytest.mark.anyio
async def test_soft_not_found_page_raises_not_found() -> None:
    site = Site(fixture_response("not_found"))

    async with client_for(site) as client:
        with pytest.raises(NotFoundError):
            await search_restaurants(client, parse_query({"prefecture": "tokyo", "area": "A1399"}))


@pytest.mark.anyio
async def test_http_404_raises_not_found() -> None:
    site = Site(httpx2.Response(404, text="<html lang='ja'></html>"))
    query = parse_query({"prefecture": "tokyo", "area": "A1302", "sub_area": "A131101"})

    async with client_for(site) as client:
        with pytest.raises(NotFoundError):
            await search_restaurants(client, query)


@pytest.mark.anyio
async def test_access_errors_pass_through() -> None:
    challenge = (FIXTURES / "cloudflare_challenge.html").read_text()
    site = Site(httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text=challenge))

    async with client_for(site) as client:
        with pytest.raises(ChallengeBlockedError):
            await search_restaurants(client, parse_query(ISSUE_EXAMPLE))


@pytest.mark.anyio
async def test_invalid_query_sends_no_request() -> None:
    site = Site(fixture_response("ranking"))

    async with client_for(site) as client:
        with pytest.raises(InvalidQueryError):
            await search_restaurants(client, parse_query({"prefecture": "osaka", "area": "A1302"}))

    assert site.requests == []
