"""Exact name resolution, against synthetic suggestions and a mock site.

The fixtures keep the real shapes with generated names; each test names the
`location-catalogue` scenario it stands for.
"""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Alternative, LocationKind, Prefecture
from umai_mcp.tabelog.resolver import (
    MAX_REDIRECTS,
    REDIRECT_PATH,
    SUGGEST_PATH,
    Ambiguous,
    LocationResolver,
    NotFound,
    Resolved,
)

SUGGESTIONS = json.loads((Path(__file__).parents[1] / "fixtures/json/suggestions.json").read_text())
ANSWERS = {
    "テスト1駅": "station",
    "テスト1": "station",
    "テスト2駅": "same_station_in_prefectures",
    "町1": "city_and_towns",
    "区2": "ward",
    "町2": "kinds",
    "テスト3駅": "two_lines",
    "テスト4": "no_exact",
    "テスト5駅": "many",
}
"""Suggestion answers by query text; any other text gets nothing."""
REDIRECTS = {
    "9001": "/tokyo/A1307/A130704/R2744/",
    "9002": "/tokyo/A1326/A132602/R8855/",
    "9006": "/osaka/A2701/A270101/R9006/",
    "90001": "/tokyo/C13114/C36655/",
    "90004": "/tokyo/C13999/C36999/",
    "13999": "/tokyo/C13114/",
    "A349999": "/hiroshima/A3401/A340105/",
    "34999": "/hiroshima/C34302/",
    "90006": "/hiroshima/C34207/C99999/",
    "9008": "/tokyo/A1311/A131102/R9008/",
    "9009": "/tokyo/A1311/A131102/R9009/",
}
"""Where each suggested place's search-form redirect leads, by id."""
MAX_AGE = 1000.0


class Site:
    """Answers suggestions and redirects like tabelog.com, and records them."""

    def __init__(self) -> None:
        self.suggested: list[str] = []
        self.redirected: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        url = urlsplit(str(request.url))
        params = {key: values[0] for key, values in parse_qs(url.query).items()}
        if url.path == SUGGEST_PATH:
            self.suggested.append(params["area"])
            answer = ANSWERS.get(params["area"])
            return httpx2.Response(
                200, json=SUGGESTIONS[answer] if answer else {"suggestResult": []}
            )
        assert url.path == REDIRECT_PATH
        self.redirected.append(params["area_id"])
        target = REDIRECTS[params["area_id"]]
        return httpx2.Response(
            302, headers={"location": f"https://tabelog.com{target}rstLst/?vs=1"}
        )


class Clock:
    def __init__(self) -> None:
        self.now = 10_000.0

    def __call__(self) -> float:
        return self.now


async def no_sleep(_seconds: float) -> None:
    return None


@asynccontextmanager
async def resolving(site: Site, clock: Clock | None = None) -> AsyncGenerator[LocationResolver]:
    store = CatalogueStore.open(None)
    client = TabelogClient(
        Settings(cache_ttl=0), transport=httpx2.MockTransport(site), sleep=no_sleep
    )
    async with client:
        yield LocationResolver(client, store, max_age=MAX_AGE, clock=clock or Clock())
    store.close()


def names(result: Ambiguous | NotFound) -> list[tuple[str, LocationKind]]:
    return [(alternative.name, alternative.kind) for alternative in result.alternatives]


TOKYO, HIROSHIMA = Prefecture.TOKYO, Prefecture.HIROSHIMA


@pytest.mark.anyio
async def test_station_resolved_by_name() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(TOKYO, "テスト1駅")

    assert result == Resolved(
        path="/tokyo/A1307/A130704/R2744/", kind=LocationKind.STATION, name="テスト1駅"
    )
    assert (site.suggested, site.redirected) == (["テスト1駅"], ["9001"])


@pytest.mark.anyio
async def test_same_name_in_several_prefectures() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(TOKYO, "テスト2駅")

    assert isinstance(result, Resolved)
    assert result.path == "/tokyo/A1326/A132602/R8855/"
    assert site.redirected == ["9002"]  # the other prefectures' stations aren't redirected


@pytest.mark.anyio
async def test_city_and_town_by_name() -> None:
    site = Site()
    async with resolving(site) as resolver:
        city = await resolver.resolve(TOKYO, "区2")
        town = await resolver.resolve(TOKYO, "町1(東京都 区1)")

    assert city == Resolved(path="/tokyo/C13114/", kind=LocationKind.CITY, name="区2")
    assert town == Resolved(
        path="/tokyo/C13114/C36655/", kind=LocationKind.TOWN, name="町1(東京都 区1)"
    )
    # tabelog.com suggests nothing for a qualified name: its base name is asked for.
    assert site.suggested == ["区2", "町1"]


@pytest.mark.anyio
async def test_qualifier_naming_another_prefecture() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(HIROSHIMA, "町2")

    assert isinstance(result, Ambiguous)
    listed = [name for name, _ in names(result)]
    assert "町2(東京都 市4)" not in listed
    assert "町2（大阪府 市5）" not in listed
    assert sorted(site.redirected) == ["34999", "90006", "A349999"]


@pytest.mark.anyio
async def test_match_outside_the_prefecture() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(TOKYO, "町1駅")

    assert isinstance(result, NotFound)
    assert "町1駅" not in [name for name, _ in names(result)]  # known to be in Osaka


@pytest.mark.anyio
async def test_full_width_and_half_width_brackets() -> None:
    site = Site()
    async with resolving(site) as resolver:
        half = await resolver.resolve(TOKYO, "町1(東京都 区1)")
        full = await resolver.resolve(TOKYO, "町1（東京都　区1）")

    assert isinstance(half, Resolved)
    assert full == half


@pytest.mark.anyio
async def test_kind_narrows_an_ambiguous_name() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(HIROSHIMA, "町2", LocationKind.SUB_AREA)

    assert result == Resolved(
        path="/hiroshima/A3401/A340105/", kind=LocationKind.SUB_AREA, name="町2"
    )
    assert site.redirected == ["A349999"]


@pytest.mark.anyio
async def test_kind_does_not_complete_names() -> None:
    async with resolving(Site()) as resolver:
        result = await resolver.resolve(TOKYO, "テスト1", LocationKind.STATION)

    assert isinstance(result, NotFound)
    assert names(result) == [("テスト1駅", LocationKind.STATION)]


@pytest.mark.anyio
async def test_several_towns_with_one_name() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(TOKYO, "町1")

    assert isinstance(result, Ambiguous)
    assert names(result) == [
        ("町1(東京都 区1)", LocationKind.TOWN),
        ("町1(東京都 市1)", LocationKind.TOWN),
        ("町1(東京都 市2)", LocationKind.TOWN),
        ("町1(東京都 区2)", LocationKind.TOWN),
    ]
    assert site.redirected == []  # more than MAX_REDIRECTS matches


@pytest.mark.anyio
async def test_same_station_name_twice_in_the_prefecture() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(TOKYO, "テスト3駅")

    assert isinstance(result, Ambiguous)
    assert names(result) == [
        ("テスト3駅（ＴＸ線）", LocationKind.STATION),
        ("テスト3駅（東武・都営・メトロ）", LocationKind.STATION),
    ]
    assert len(site.redirected) == 2


@pytest.mark.anyio
async def test_ambiguous_across_kinds() -> None:
    async with resolving(Site()) as resolver:
        result = await resolver.resolve(HIROSHIMA, "町2")

    assert isinstance(result, Ambiguous)
    assert [kind for _, kind in names(result)] == [
        LocationKind.SUB_AREA,
        LocationKind.CITY,
        LocationKind.TOWN,
    ]


@pytest.mark.anyio
async def test_nothing_suggested() -> None:
    async with resolving(Site()) as resolver:
        assert await resolver.resolve(TOKYO, "ほげほげ") == NotFound(alternatives=())


@pytest.mark.anyio
async def test_no_exact_match_among_suggestions() -> None:
    async with resolving(Site()) as resolver:
        result = await resolver.resolve(TOKYO, "テスト4")

    assert isinstance(result, NotFound)
    # Unknown types (a landmark) are neither matched nor listed.
    assert names(result) == [
        ("テスト4駅", LocationKind.STATION),
        ("テスト4・テスト4東", LocationKind.AREA),
    ]


@pytest.mark.anyio
async def test_many_candidates_are_ambiguous_without_redirects() -> None:
    site = Site()
    async with resolving(site) as resolver:
        result = await resolver.resolve(TOKYO, "テスト5駅")

    assert isinstance(result, Ambiguous)
    assert len(result.alternatives) == 5 > MAX_REDIRECTS
    assert (site.suggested, site.redirected) == (["テスト5駅"], [])


@pytest.mark.anyio
async def test_unexpected_suggestion_answer_is_a_parse_error() -> None:
    def site(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"result": []})

    store = CatalogueStore.open(None)
    client = TabelogClient(Settings(), transport=httpx2.MockTransport(site), sleep=no_sleep)
    async with client:
        resolver = LocationResolver(client, store, max_age=MAX_AGE)
        with pytest.raises(ParseError, match="unexpected location suggestions"):
            await resolver.resolve(TOKYO, "テスト1駅")
    store.close()


def test_alternatives_carry_tabelogs_spelling() -> None:
    alternative = Alternative(name="町1（東京都 区2）", kind=LocationKind.TOWN)

    assert alternative.model_dump(mode="json") == {"name": "町1（東京都 区2）", "kind": "town"}


# --- the cache (design D5) ------------------------------------------------------


@pytest.mark.anyio
async def test_repeat_lookup_sends_no_request() -> None:
    site = Site()
    async with resolving(site) as resolver:
        first = await resolver.resolve(TOKYO, "テスト1駅")
        second = await resolver.resolve(TOKYO, "テスト1駅")

    assert second == first
    assert (len(site.suggested), len(site.redirected)) == (1, 1)


@pytest.mark.anyio
async def test_a_qualified_name_resolved_twice_sends_one_suggestion_request() -> None:
    site = Site()
    async with resolving(site) as resolver:
        first = await resolver.resolve(TOKYO, "町1(東京都 区9)")
        second = await resolver.resolve(TOKYO, "町1(東京都 区9)")

    assert isinstance(first, NotFound)
    assert second == first
    assert site.suggested == ["町1"]


@pytest.mark.anyio
async def test_a_stale_suggestion_row_is_pruned_on_the_next_fetch() -> None:
    site, clock = Site(), Clock()
    store = CatalogueStore.open(None)
    client = TabelogClient(
        Settings(cache_ttl=0), transport=httpx2.MockTransport(site), sleep=no_sleep
    )
    async with client:
        resolver = LocationResolver(client, store, max_age=MAX_AGE, clock=clock)
        await resolver.resolve(TOKYO, "テスト1駅")
        clock.now += MAX_AGE
        await resolver.resolve(TOKYO, "テスト2駅")

    assert store.suggestions("テスト1駅") is None
    assert store.suggestions("テスト2駅") is not None
    store.close()


@pytest.mark.anyio
async def test_alternative_sent_back_with_its_kind() -> None:
    site = Site()
    async with resolving(site) as resolver:
        ambiguous = await resolver.resolve(TOKYO, "町1")
        assert isinstance(ambiguous, Ambiguous)
        chosen = ambiguous.alternatives[3]
        site.suggested.clear()

        result = await resolver.resolve(TOKYO, chosen.name, chosen.kind)

    assert result == Resolved(
        path="/tokyo/C13999/C36999/", kind=LocationKind.TOWN, name="町1(東京都 区2)"
    )
    assert (site.suggested, site.redirected) == ([], ["90004"])


@pytest.mark.anyio
async def test_a_stale_entry_is_fetched_again() -> None:
    site, clock = Site(), Clock()
    async with resolving(site, clock) as resolver:
        await resolver.resolve(TOKYO, "テスト1駅")
        clock.now += MAX_AGE
        await resolver.resolve(TOKYO, "テスト1駅")

    assert (len(site.suggested), len(site.redirected)) == (2, 2)


@pytest.mark.anyio
async def test_a_place_known_only_elsewhere_asks_for_suggestions() -> None:
    site = Site()
    async with resolving(site) as resolver:
        await resolver.resolve(TOKYO, "町1")  # learns 町1駅, without its path
        site.suggested.clear()

        result = await resolver.resolve(TOKYO, "町1駅")

    # The cached place is in Osaka; tabelog.com is asked before giving up.
    assert isinstance(result, NotFound)
    assert site.suggested == ["町1駅"]
