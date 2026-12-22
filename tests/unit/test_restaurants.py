"""Restaurant ids, URLs, the lookup of a bare id, and what is kept in memory."""

import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidQueryError,
    ParseError,
    RestaurantNotFoundError,
)
from umai_mcp.tabelog.models import (
    RestaurantDetails,
    RestaurantPage,
    RestaurantSummary,
    SearchStatus,
)
from umai_mcp.tabelog.restaurants import (
    KnownPage,
    RestaurantMemory,
    RestaurantRef,
    RestaurantReply,
    lookup_path,
    page_path,
    parse_restaurant,
)

PAGE = "/tokyo/A1303/A130302/13000001/"
URL = f"https://tabelog.com{PAGE}"


def summary(restaurant_id: str = "13000001", rating: float = 3.5) -> RestaurantSummary:
    return RestaurantSummary(
        id=restaurant_id,
        name=f"Restaurant {restaurant_id}",
        url=f"https://tabelog.com/tokyo/A1303/A130302/{restaurant_id}/",
        rating=rating,
        review_count=None,
        save_count=None,
        dinner_budget=None,
        lunch_budget=None,
        location=None,
        genres=(),
        closed_days=None,
        rank=None,
        awards=(),
    )


def known(name: str = "Restaurant") -> KnownPage:
    return KnownPage(path=PAGE, page=RestaurantPage(name=name, details=RestaurantDetails()))


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


# --- parse_restaurant ---------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("13000001", RestaurantRef(id="13000001")),
        (" 13000001 ", RestaurantRef(id="13000001")),
        (URL, RestaurantRef(id="13000001", path=PAGE)),
        (f"{URL}?lid=top", RestaurantRef(id="13000001", path=PAGE)),
        (f"https://tabelog.com{PAGE[:-1]}", RestaurantRef(id="13000001", path=PAGE)),
    ],
)
def test_parse_restaurant(value: str, expected: RestaurantRef) -> None:
    assert parse_restaurant(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "ueno",
        "",
        "1300",
        "13000001/../x",
        f"https://example.com{PAGE}",
        f"http://tabelog.com{PAGE}",
        "https://tabelog.com/tokyo/A1303/A130302/",
        "https://tabelog.com/tokyo/A1303/A130302/13000001/dtlmap/",
        "https://tabelog.com/tokio/A1303/A130302/13000001/",
        "https://tabelog.com/en/tokyo/A1303/A130302/13000001/",
    ],
)
def test_parse_restaurant_rejects(value: str) -> None:
    with pytest.raises(InvalidQueryError) as raised:
        parse_restaurant(value)

    assert raised.value.fields == ("restaurant",)


def test_page_path_is_rebuilt_from_its_parts() -> None:
    assert page_path("/osaka/A2701/A270202/27000001") == "/osaka/A2701/A270202/27000001/"
    assert page_path("/tokyo/A1303/") is None


# --- lookup_path --------------------------------------------------------------


def client_for(answer: httpx2.Response) -> tuple[TabelogClient, list[str]]:
    requests: list[str] = []

    def serve(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.raw_path.decode())
        return answer

    async def no_sleep(_seconds: float) -> None:
        return None

    client = TabelogClient(Settings(), transport=httpx2.MockTransport(serve), sleep=no_sleep)
    return client, requests


def redirect(target: str) -> httpx2.Response:
    return httpx2.Response(302, headers={"location": target})


@pytest.mark.anyio
async def test_a_bare_id_is_found_through_the_detail_address() -> None:
    client, requests = client_for(redirect(URL))

    async with client:
        path = await lookup_path(client, "13000001")

    assert path == PAGE
    assert requests == ["/tokyo/rstdtl/13000001/"]  # the page itself is not requested


@pytest.mark.anyio
async def test_an_unknown_id_is_a_missing_restaurant() -> None:
    client, _ = client_for(httpx2.Response(404, text=""))

    async with client:
        with pytest.raises(RestaurantNotFoundError):
            await lookup_path(client, "99999999")


@pytest.mark.anyio
async def test_a_challenged_lookup_is_blocked() -> None:
    challenge = httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")
    client, _ = client_for(challenge)

    async with client:
        with pytest.raises(ChallengeBlockedError):
            await lookup_path(client, "13000001")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "target",
    ["https://tabelog.com/tokyo/A1303/", "https://tabelog.com/tokyo/A1303/A130302/13009311/"],
)
async def test_a_redirect_to_another_page_is_a_parse_error(target: str) -> None:
    client, _ = client_for(redirect(target))

    async with client:
        with pytest.raises(ParseError, match="does not lead to a restaurant page"):
            await lookup_path(client, "13000001")


# --- RestaurantReply ----------------------------------------------------------


def test_a_complete_reply_has_details_and_a_partial_one_a_summary() -> None:
    complete = RestaurantReply(
        status=SearchStatus.COMPLETE,
        id="13000001",
        url=URL,
        name="Restaurant",
        details=RestaurantDetails(address="Address"),
    )
    partial = RestaurantReply(
        status=SearchStatus.PARTIAL, id="13000001", url=URL, name="Restaurant", summary=summary()
    )

    assert complete.details is not None
    assert partial.details is None


@pytest.mark.parametrize(
    "fields",
    [
        {"status": SearchStatus.COMPLETE},
        {"status": SearchStatus.PARTIAL, "details": RestaurantDetails()},
        {"status": SearchStatus.PARTIAL},
    ],
)
def test_a_reply_that_contradicts_its_status_is_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"contradicts|search summary"):
        RestaurantReply.model_validate({"id": "1", "url": URL, "name": "R", **fields})


# --- RestaurantMemory ---------------------------------------------------------


def test_a_summary_is_kept_until_the_ttl_has_passed() -> None:
    clock = Clock()
    memory = RestaurantMemory(100, clock=clock)
    memory.remember([summary()])

    clock.now = 99
    assert memory.summary("13000001") == summary()
    clock.now = 100
    assert memory.summary("13000001") is None


def test_a_later_search_replaces_the_summary() -> None:
    memory = RestaurantMemory(100)
    memory.remember([summary(rating=3.5)])
    memory.remember([summary(rating=4.0)])

    kept = memory.summary("13000001")

    assert kept is not None
    assert kept.rating == 4.0


def test_a_page_is_kept_by_id() -> None:
    memory = RestaurantMemory(100)

    assert memory.page("13000001") is None
    memory.keep("13000001", known())
    assert memory.page("13000001") == known()


def test_a_ttl_of_zero_keeps_nothing() -> None:
    memory = RestaurantMemory(0)
    memory.remember([summary()])
    memory.keep("13000001", known())

    assert memory.summary("13000001") is None
    assert memory.page("13000001") is None


def test_the_oldest_entries_go_first_past_the_limit() -> None:
    memory = RestaurantMemory(100, limit=2)
    memory.remember([summary("1000001"), summary("1000002"), summary("1000003")])

    assert memory.summary("1000001") is None
    assert memory.summary("1000002") is not None
    assert memory.summary("1000003") is not None


def test_the_memory_takes_its_ttl_from_the_settings() -> None:
    clock_free = RestaurantMemory.from_settings(Settings(restaurant_cache_ttl=0))

    clock_free.remember([summary()])

    assert clock_free.summary("13000001") is None
