"""The genre catalogue: the crawl, the failures and their retry, the ages, resolution, listing."""

import html
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx2
import pytest
from mcp import Client
from structlog.testing import capture_logs

from umai_mcp.config import Settings
from umai_mcp.server import create_server
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import (
    GenreAmbiguousError,
    GenreCrawlError,
    GenreNotFoundError,
    GenresLoadingError,
    InvalidQueryError,
)
from umai_mcp.tabelog.genre_store import GenreStore
from umai_mcp.tabelog.genres import BROAD, GenreCatalogue
from umai_mcp.tabelog.models import PointCategory
from umai_mcp.tabelog.parsers.genre_list import ListedGenre

DAY = 86_400.0
MAX_AGE = 180 * DAY
INTERVAL = 1_800.0

TREE: dict[str, list[tuple[str, str]]] = {
    "RC": [("甲", "RC01"), ("乙", "RC02")],
    "MC": [],
    "SC": [],
    "BC": [],
    "YC": [],
    "ZZ": [("ジャンル他", "ZZ01")],
    "RC01": [("子", "RC0101"), ("丑", "RC0102")],
    "RC02": [("辰", "RC0201"), ("ジャンル他", "RC0299"), ("テストカナ", "RC0298")],
    "ZZ01": [],
    "RC0101": [("子", "RC010101"), ("寅", "RC010102")],
    "RC0102": [("卯", "RC010201")],
    "RC0201": [("辰", "RC020101")],
    "RC0299": [("ジャンル他", "RC029901")],
    "RC0298": [],
}
"""A site made of invented names: the lists, by the code of the node they are below."""
LIST_COUNT = len(TREE)
ENDPOINTS = {"list_category1": "Cat", "list_category2": "LstCat", "list_category3": "LstCatD"}


def list_xml(items: list[tuple[str, str]]) -> httpx2.Response:
    entries = ['<item name="すべて" optval="0" />']
    entries += [f'<item name="{html.escape(name)}" optval="{code}" />' for name, code in items]
    body = (
        '<?xml version="1.0" encoding="utf-8" ?>\n<items>\n' + "\n".join(entries) + "\n</items>\n"
    )
    return httpx2.Response(200, text=body)


class Site:
    """A MockTransport handler that serves the lists of `TREE`, and fails the ones asked."""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.failing: dict[str, Callable[[], httpx2.Response]] = {}
        self.on_request: Callable[[str], None] | None = None

    def keys(self) -> list[str]:
        return [key_of(path) for path in self.paths]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        self.paths.append(path)
        key = key_of(path)
        if self.on_request is not None:
            self.on_request(key)
        if key in self.failing:
            return self.failing[key]()
        return list_xml(TREE[key]) if key in TREE else httpx2.Response(404, text="")


def key_of(path: str) -> str:
    parts = urlsplit(path)
    return parse_qs(parts.query)[ENDPOINTS[parts.path.rsplit("/", 1)[1]]][0]


def challenge() -> httpx2.Response:
    return httpx2.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")


def unreachable() -> httpx2.Response:
    msg = "down"
    raise httpx2.ConnectError(msg)


def broken() -> httpx2.Response:
    return httpx2.Response(500, text="")


def not_a_list() -> httpx2.Response:
    return httpx2.Response(200, text="<html>nope</html>")


async def no_sleep(_seconds: float) -> None:
    return None


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class Jobs:
    """A `spawn` that keeps the crawl instead of running it, so a test decides when."""

    def __init__(self) -> None:
        self.waiting: list[Callable[[], Coroutine[Any, Any, None]]] = []

    def __call__(self, job: Callable[[], Coroutine[Any, Any, None]]) -> None:
        self.waiting.append(job)

    async def run_all(self) -> None:
        while self.waiting:
            await self.waiting.pop(0)()


class Rig:
    def __init__(self, *, spawn: bool = True, interval: float = INTERVAL) -> None:
        self.site = Site()
        self.clock = Clock()
        self.jobs = Jobs()
        self.store = GenreStore.open(None)
        self.client = TabelogClient(
            Settings(), transport=httpx2.MockTransport(self.site), sleep=no_sleep
        )
        self.genres = GenreCatalogue(
            self.client,
            self.store,
            max_age=MAX_AGE,
            retry_interval=interval,
            clock=self.clock,
            spawn=self.jobs if spawn else None,
        )

    def stored(self, key: str, *, age: float = 0.0) -> None:
        """Put the list of `key` in the store as fetched `age` seconds ago."""
        depth = 0 if key in BROAD else (1 if len(key) == 4 else 2)
        items = [ListedGenre(name=name, code=code) for name, code in TREE[key]]
        self.store.replace_list(key, depth, items, self.clock.now - age)

    def stored_all(self, *, age: float = 0.0) -> None:
        for key in TREE:
            self.stored(key, age=age)


@pytest.fixture
async def rig() -> AsyncIterator[Rig]:
    made = Rig()
    yield made
    made.store.close()


# --- the crawl ---------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_crawl_reads_the_lists_level_by_level(rig: Rig) -> None:
    await rig.genres.crawl()

    keys = rig.site.keys()
    assert keys[:6] == list(BROAD)
    assert keys[6:9] == ["RC01", "RC02", "ZZ01"]
    assert sorted(keys[9:]) == ["RC0101", "RC0102", "RC0201", "RC0298", "RC0299"]
    assert len(keys) == LIST_COUNT
    assert rig.genres.is_complete()
    assert rig.genres.progress().lists_stored == LIST_COUNT


@pytest.mark.anyio
async def test_the_request_paths_are_the_sites_lists(rig: Rig) -> None:
    await rig.genres.crawl()

    assert rig.site.paths[0] == "/xml/list_category1?Cat=RC&type=search"
    assert "/xml/list_category2?LstCat=RC01&type=search" in rig.site.paths
    assert "/xml/list_category3?LstCatD=RC0101&type=search" in rig.site.paths


@pytest.mark.anyio
async def test_each_list_is_saved_as_it_is_fetched(rig: Rig) -> None:
    stored_when_asked: dict[str, bool] = {}

    def watch(key: str) -> None:
        stored_when_asked[key] = rig.store.fetched_at("RC") is not None

    rig.site.on_request = watch
    await rig.genres.crawl()

    assert stored_when_asked["RC"] is False
    assert stored_when_asked["MC"] is True  # the first list was saved before the second was asked


@pytest.mark.anyio
async def test_a_name_is_found_before_the_crawl_ends(rig: Rig) -> None:
    for key in (*BROAD, "RC01", "RC02", "ZZ01"):
        rig.stored(key)

    assert rig.genres.resolve("甲").codes == ("RC", "RC01")
    assert not rig.genres.is_complete()
    with pytest.raises(GenresLoadingError) as loading:
        rig.genres.resolve("卯")  # in a list that is not fetched yet
    assert loading.value.progress.lists_stored == 9
    assert loading.value.progress.lists_known == LIST_COUNT


@pytest.mark.anyio
async def test_a_crawl_after_an_interruption_fetches_only_the_missing_lists(rig: Rig) -> None:
    for key in (*BROAD, "RC01", "RC02", "ZZ01", "RC0101"):
        rig.stored(key)

    await rig.genres.crawl()

    assert sorted(rig.site.keys()) == ["RC0102", "RC0201", "RC0298", "RC0299"]
    assert rig.genres.is_complete()


@pytest.mark.anyio
async def test_a_complete_fresh_tree_sends_nothing(rig: Rig) -> None:
    rig.stored_all()

    await rig.genres.crawl()
    rig.genres.touch()

    assert rig.site.paths == []
    assert rig.jobs.waiting == []


# --- the modes: when a crawl starts ---------------------------------------------------


@pytest.mark.anyio
async def test_a_touch_starts_one_crawl_at_a_time(rig: Rig) -> None:
    rig.genres.touch()
    rig.genres.touch()

    assert len(rig.jobs.waiting) == 1
    await rig.jobs.run_all()
    assert rig.genres.is_complete()
    rig.genres.touch()  # nothing is due any more
    assert rig.jobs.waiting == []


@pytest.mark.anyio
async def test_a_crawl_that_hits_a_bug_is_logged_and_does_not_end_the_server(rig: Rig) -> None:
    rig.genres.touch()
    rig.store.close()  # the crawl then fails with something that is not a tabelog error

    with capture_logs() as logs:
        await rig.jobs.run_all()

    assert any(log["event"] == "genres.crawl_error" for log in logs)
    rig.store = GenreStore.open(None)  # for the fixture to close


@pytest.mark.anyio
async def test_without_a_spawn_nothing_starts_by_itself() -> None:
    rig = Rig(spawn=False)

    rig.genres.touch()

    assert rig.site.paths == []
    rig.store.close()


# --- failures --------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_failed_list_is_skipped_logged_and_the_crawl_goes_on(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge

    with capture_logs() as logs:
        await rig.genres.crawl()

    keys = rig.site.keys()
    assert "RC02" in keys
    assert "RC0201" in keys  # the lists below the others were fetched
    assert "RC0101" not in keys  # the lists below the failed one are not known
    assert rig.store.fetched_at("RC01") is None
    assert not rig.genres.is_complete()
    failures = [log for log in logs if log["event"] == "genres.list_failed"]
    assert [(f["list"], f["code"]) for f in failures] == [("RC01", "tabelog_blocked")]
    summary = [log for log in logs if log["event"] == "genres.crawl_failed_lists"]
    assert summary[0]["failed"] == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("failing", "code"),
    [
        (challenge, "tabelog_blocked"),
        (unreachable, "tabelog_unreachable"),
        (broken, "tabelog_unavailable"),
        (not_a_list, "tabelog_unavailable"),
    ],
)
async def test_the_kind_of_a_failure_is_reported_for_a_name_in_the_failed_list(
    rig: Rig, failing: Callable[[], httpx2.Response], code: str
) -> None:
    rig.site.failing["RC"] = failing
    await rig.genres.crawl()  # the broad list RC fails: nothing below it is known

    with pytest.raises(GenreCrawlError) as error:
        rig.genres.resolve("甲")
    assert error.value.code == code


@pytest.mark.anyio
async def test_nothing_retries_on_its_own(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge
    await rig.genres.crawl()
    sent = len(rig.site.paths)

    rig.clock.now += 30 * DAY  # no genre use, whatever passes

    assert len(rig.site.paths) == sent
    assert rig.jobs.waiting == []


@pytest.mark.anyio
async def test_a_failed_list_is_not_tried_again_within_the_interval(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge
    await rig.genres.crawl()
    rig.clock.now += 600

    rig.genres.touch()

    assert rig.jobs.waiting == []


@pytest.mark.anyio
async def test_only_the_failed_list_is_tried_again_after_the_interval(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge
    await rig.genres.crawl()
    rig.site.paths.clear()
    del rig.site.failing["RC01"]
    rig.clock.now += INTERVAL + 1

    rig.genres.touch()
    await rig.jobs.run_all()

    # the failed list, then the lists below it that were never known: no stored list again
    assert rig.site.keys() == ["RC01", "RC0101", "RC0102"]
    assert rig.genres.is_complete()


@pytest.mark.anyio
async def test_only_the_lists_that_are_due_are_tried(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge
    await rig.genres.crawl()  # RC01 fails now
    rig.clock.now += 20 * 60
    rig.stored("ZZ01", age=MAX_AGE + 1)  # a stale list that then fails to refresh, 20 minutes on
    rig.site.failing["ZZ01"] = challenge
    rig.genres.touch()
    await rig.jobs.run_all()
    rig.clock.now += 15 * 60  # RC01 failed 35 minutes ago, ZZ01 15 minutes ago
    rig.site.paths.clear()
    del rig.site.failing["RC01"]
    del rig.site.failing["ZZ01"]

    rig.genres.touch()
    await rig.jobs.run_all()

    assert rig.site.keys()[0] == "RC01"
    assert "ZZ01" not in rig.site.keys()  # noqa: SIM118 - `keys` is the keys of the paths asked


@pytest.mark.anyio
async def test_a_start_has_no_failures_and_crawls_what_is_missing(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge
    await rig.genres.crawl()
    del rig.site.failing["RC01"]
    rig.site.paths.clear()

    next_process = GenreCatalogue(  # the same store, none of the failures remembered
        rig.client,
        rig.store,
        max_age=MAX_AGE,
        retry_interval=INTERVAL,
        clock=rig.clock,
        spawn=rig.jobs,
    )
    next_process.touch()
    await rig.jobs.run_all()

    assert rig.site.keys()[0] == "RC01"  # at once, with no wait for the interval
    assert next_process.is_complete()


@pytest.mark.anyio
async def test_nothing_stored_and_the_first_crawl_failed_is_not_complete_nor_not_found(
    rig: Rig,
) -> None:
    for key in BROAD:
        rig.site.failing[key] = challenge
    await rig.genres.crawl()

    assert not rig.genres.is_complete()
    with pytest.raises(GenreCrawlError) as error:
        rig.genres.resolve("甲")
    assert error.value.code == "tabelog_blocked"
    with pytest.raises(GenreCrawlError):
        rig.genres.list_genres()


@pytest.mark.anyio
async def test_a_name_is_loading_while_a_crawl_runs_even_after_a_failure(rig: Rig) -> None:
    rig.site.failing["RC01"] = challenge
    await rig.genres.crawl()
    rig.clock.now += INTERVAL + 1

    with pytest.raises(GenresLoadingError):
        rig.genres.resolve("卯")  # a crawl is about to retry: the name may still come

    assert len(rig.jobs.waiting) == 1


# --- ages -----------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_stale_list_is_used_and_refreshed_in_the_background(rig: Rig) -> None:
    rig.stored_all(age=MAX_AGE + 1)

    found = rig.genres.resolve("甲")

    assert found.stale
    assert found.codes == ("RC", "RC01")
    assert len(rig.jobs.waiting) == 1
    await rig.jobs.run_all()
    assert sorted(rig.site.keys()) == sorted(TREE)  # every stale list is fetched again
    assert not rig.genres.resolve("甲").stale


@pytest.mark.anyio
async def test_a_fresh_list_is_not_stale_and_use_does_not_renew_it(rig: Rig) -> None:
    rig.stored_all(age=MAX_AGE - 10)

    assert not rig.genres.resolve("甲").stale
    rig.clock.now += 20
    assert rig.genres.resolve("甲").stale  # use did not renew it


@pytest.mark.anyio
async def test_a_stale_list_is_replaced_only_when_the_new_one_is_read(rig: Rig) -> None:
    rig.stored_all(age=MAX_AGE + 1)
    rig.site.failing["RC"] = broken

    rig.genres.touch()
    await rig.jobs.run_all()

    assert [item.name for item in rig.store.items("RC")] == ["甲", "乙"]  # the old list stays
    assert rig.genres.resolve("乙").stale


@pytest.mark.anyio
async def test_a_stale_list_that_failed_to_refresh_waits_for_the_interval(rig: Rig) -> None:
    rig.stored_all(age=MAX_AGE + 1)
    rig.site.failing["RC"] = broken
    rig.genres.touch()
    await rig.jobs.run_all()
    rig.site.paths.clear()
    rig.clock.now += 600

    found = rig.genres.resolve("甲")  # still used from the stored list

    assert found.stale
    assert rig.jobs.waiting == []
    assert rig.site.paths == []
    rig.clock.now += 40 * 60
    rig.genres.touch()
    assert len(rig.jobs.waiting) == 1  # after the interval it is tried again


# --- resolution -------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_name_down_one_branch_is_one_genre_the_shallowest(rig: Rig) -> None:
    rig.stored_all()

    found = rig.genres.resolve("子")  # level 2 under 甲, and level 3 under itself

    assert found.codes == ("RC", "RC01", "RC0101")
    assert found.category is PointCategory.RESTAURANT


@pytest.mark.anyio
async def test_codes_run_from_the_broad_category_down_to_the_genre(rig: Rig) -> None:
    rig.stored_all()

    assert rig.genres.resolve("卯").codes == ("RC", "RC01", "RC0102", "RC010201")
    assert rig.genres.resolve("寅").codes == ("RC", "RC01", "RC0101", "RC010102")
    assert rig.genres.resolve("乙").codes == ("RC", "RC02")


@pytest.mark.anyio
async def test_names_are_matched_after_nfkc_normalisation(rig: Rig) -> None:
    rig.stored_all()

    assert rig.genres.resolve("ﾃｽﾄｶﾅ").name == "テストカナ"  # half-width katakana
    assert rig.genres.resolve("  甲 ").name == "甲"


@pytest.mark.anyio
async def test_a_genre_outside_the_category_is_invalid_and_starts_no_crawl(rig: Rig) -> None:
    for key in (*BROAD, "RC01", "RC02", "ZZ01"):
        rig.stored(key)  # lists below them are still to fetch: a crawl is due

    with pytest.raises(InvalidQueryError) as error:
        rig.genres.resolve("甲", PointCategory.RAMEN)

    assert error.value.fields == ("genre",)
    assert rig.jobs.waiting == []
    assert rig.genres.resolve("甲", PointCategory.RESTAURANT).codes == ("RC", "RC01")
    assert len(rig.jobs.waiting) == 1  # a valid use starts it


@pytest.mark.anyio
async def test_a_name_in_two_branches_is_ambiguous(rig: Rig) -> None:
    rig.stored_all()

    with pytest.raises(GenreAmbiguousError) as error:
        rig.genres.resolve("ジャンル他")

    parents = {(alt.name, alt.parent) for alt in error.value.alternatives}
    assert parents == {("ジャンル他", "乙"), ("ジャンル他", "other")}


@pytest.mark.anyio
async def test_a_name_not_in_a_complete_tree_is_not_found(rig: Rig) -> None:
    rig.stored_all()

    with pytest.raises(GenreNotFoundError):
        rig.genres.resolve("存在しない")


@pytest.mark.anyio
@pytest.mark.parametrize("value", [None, 5, "", "   ", ["甲"]])
async def test_a_value_that_is_not_a_name_is_an_invalid_genre(rig: Rig, value: object) -> None:
    rig.stored_all()

    with pytest.raises(InvalidQueryError) as error:
        rig.genres.resolve(value)

    assert error.value.fields == ("genre",)


@pytest.mark.anyio
async def test_a_stored_list_whose_parent_is_gone_is_not_a_genre(rig: Rig) -> None:
    rig.stored_all()
    rig.store.replace_list("RC01", 1, [], rig.clock.now)  # a refresh dropped 子 and 丑

    with pytest.raises(GenreNotFoundError):
        rig.genres.resolve("卯")  # its list is left behind with no parent: not reachable


# --- listing ----------------------------------------------------------------------------


@pytest.mark.anyio
async def test_list_genres_gives_each_genre_with_its_parent_and_no_codes(rig: Rig) -> None:
    rig.stored_all()

    result = rig.genres.list_genres()

    entries = [(entry.name, entry.parent) for entry in result.genres]
    assert entries == [
        ("甲", "restaurant"),
        ("子", "甲"),
        ("寅", "子"),
        ("丑", "甲"),
        ("卯", "丑"),
        ("乙", "restaurant"),
        ("辰", "乙"),
        ("ジャンル他", "乙"),
        ("テストカナ", "乙"),
        ("ジャンル他", "other"),
    ]
    assert result.complete
    assert "RC0101" not in result.model_dump_json()
    assert rig.site.paths == []  # it reads the store only


@pytest.mark.anyio
async def test_a_name_in_two_branches_is_listed_for_each_with_its_own_parent(rig: Rig) -> None:
    rig.stored_all()

    names = [(e.name, e.parent) for e in rig.genres.list_genres().genres if e.name == "ジャンル他"]

    assert names == [("ジャンル他", "乙"), ("ジャンル他", "other")]


@pytest.mark.anyio
async def test_a_deeper_repeat_does_not_hide_the_shallowest(rig: Rig) -> None:
    # 寅 is reached first at level 3 under 子, but is also a level-1 name elsewhere: the
    # shallowest wins, wherever the depth-first walk meets it.
    rig.stored_all()
    first_level = [ListedGenre(name="甲", code="RC01"), ListedGenre(name="寅", code="RC03")]
    rig.store.replace_list("RC", 0, first_level, rig.clock.now)

    entries = [(e.name, e.parent) for e in rig.genres.list_genres().genres if e.name == "寅"]

    assert entries == [("寅", "restaurant")]


@pytest.mark.anyio
async def test_listing_during_the_crawl_says_how_far_it_got(rig: Rig) -> None:
    for key in (*BROAD, "RC01"):
        rig.stored(key)

    result = rig.genres.list_genres()

    assert not result.complete
    assert result.progress.lists_stored == 7
    assert result.progress.lists_known == 11
    assert {e.name for e in result.genres} == {"甲", "乙", "ジャンル他", "子", "丑"}


@pytest.mark.anyio
async def test_listing_with_nothing_stored_starts_the_crawl_and_is_loading(rig: Rig) -> None:
    with pytest.raises(GenresLoadingError) as error:
        rig.genres.list_genres()

    assert error.value.progress.lists_stored == 0
    assert len(rig.jobs.waiting) == 1


# --- the server's lifespan ------------------------------------------------------------------


def served_by(site: Site) -> Callable[[Settings], TabelogClient]:
    def make(settings: Settings) -> TabelogClient:
        return TabelogClient(settings, transport=httpx2.MockTransport(site), sleep=no_sleep)

    return make


@pytest.mark.anyio
async def test_startup_mode_crawls_in_the_background_while_tools_answer() -> None:
    site = Site()

    async with Client(create_server(Settings(genre_mode="startup"), served_by(site))) as client:
        result = await client.call_tool("list_genres", {})
        for _ in range(200):  # the crawl is a background task of the lifespan
            content = result.structured_content
            if not result.is_error and content is not None and content["complete"]:
                break
            await anyio.sleep(0.01)
            result = await client.call_tool("list_genres", {})
        assert result.structured_content is not None
        assert result.structured_content["complete"] is True

    assert len(site.paths) == LIST_COUNT


@pytest.mark.anyio
async def test_lazy_mode_sends_nothing_at_start_and_starts_at_the_first_use() -> None:
    site = Site()

    async with Client(create_server(Settings(genre_mode="lazy"), served_by(site))) as client:
        assert site.paths == []
        first = await client.call_tool("list_genres", {})
        assert first.is_error
        assert "genres_loading" in str(first.content[0])
        result = first
        for _ in range(200):
            if not result.is_error:
                break
            await anyio.sleep(0.01)
            result = await client.call_tool("list_genres", {})
        assert not result.is_error

    assert len(site.paths) >= len(BROAD)


@pytest.mark.anyio
async def test_a_crawl_in_progress_ends_with_the_server() -> None:
    site = Site()
    started = anyio.Event()
    release = anyio.Event()

    class Slow(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            started.set()
            await release.wait()  # the first list never answers
            return httpx2.Response(200, text=site(request).text)

    def make(settings: Settings) -> TabelogClient:
        return TabelogClient(settings, transport=Slow(), sleep=no_sleep)

    with anyio.fail_after(5):
        async with Client(create_server(Settings(genre_mode="startup"), make)):
            await started.wait()
        # leaving the server cancelled the crawl: this line is reached, with no hang
    release.set()
