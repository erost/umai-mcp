from pathlib import Path

import pytest
from selectolax.lexbor import LexborHTMLParser
from syrupy.assertion import SnapshotAssertion

from umai_mcp.tabelog.errors import NotFoundError, ParseError
from umai_mcp.tabelog.models import LocationKind, Page, Place
from umai_mcp.tabelog.parsers.restaurant_list import parse_restaurant_list

FIXTURES = Path(__file__).parents[1] / "fixtures" / "html"
PATH = "/tokyo/A1302/rstLst/udon/"


def page(html: str, path: str = PATH) -> Page:
    return Page(path=path, url=f"https://tabelog.com{path}", html=html, fetched_via="solver")


FIXTURE_PATHS = {
    "small": "/tokyo/A1302/A130204/rstLst/pizza/",
    "no_match": "/tokyo/A1302/A130204/rstLst/tapioca/",
    "padded": "/tokyo/A1303/A130302/R1528/rstLst/tonkatsu/",
}


def fixture(name: str) -> Page:
    path = FIXTURE_PATHS.get(name, PATH)
    return page((FIXTURES / f"restaurant_list_{name}.html").read_text(), path)


def item(body: str, rst_id: str = "13000001") -> str:
    """A minimal restaurant list item, as the site marks it up."""
    return (
        f'<div class="list-rst" data-rst-id="{rst_id}">'
        '<a class="list-rst__rst-name-target" '
        f'href="https://tabelog.com/tokyo/A1302/A130201/{rst_id}/">店</a>{body}</div>'
    )


def list_page(total: str, *items: str) -> Page:
    return page(
        "<html lang='ja'><head><title>一覧 | 食べログ</title></head><body>"
        f'<div class="c-page-count">全 {total} 件</div>'
        f'<div class="js-rstlist-info">{"".join(items)}</div></body></html>'
    )


@pytest.mark.parametrize("name", ["ranking", "standard", "small", "no_match", "padded"])
def test_snapshot(name: str, snapshot: SnapshotAssertion) -> None:
    assert parse_restaurant_list(fixture(name)).model_dump() == snapshot


TOP_PAGE_PATH = "/tokyo/A1303/A130302/R1528/"


def top_page() -> Page:
    """A station's top page: restaurants in the default order, no `rstLst/`."""
    return page((FIXTURES / "restaurant_top_page_station.html").read_text(), TOP_PAGE_PATH)


def test_top_page_snapshot(snapshot: SnapshotAssertion) -> None:
    assert parse_restaurant_list(top_page()).model_dump() == snapshot


def test_top_page_lists_the_location() -> None:
    results = parse_restaurant_list(top_page())

    assert results.total == 1500
    assert len(results.restaurants) == 20
    assert all(
        r.id and r.name and r.url.startswith("https://tabelog.com/") for r in results.restaurants
    )
    assert {r.rank for r in results.restaurants} == {None}
    assert results.location is not None
    assert results.location.station is not None
    assert results.location.station.code == "R1528"


def test_ranking_page() -> None:
    results = parse_restaurant_list(fixture("ranking"))

    assert results.path == PATH
    assert results.total == 98
    assert [r.rank for r in results.restaurants] == [1, 2, 3, 4, 5]
    first = results.restaurants[0]
    assert (first.id, first.name) == ("13000001", "Restaurant 1")
    assert first.url == "https://tabelog.com/tokyo/A1302/A130201/13000001/"
    assert first.rating is not None
    assert first.review_count is not None


def test_promoted_entry_is_skipped() -> None:
    html = (FIXTURES / "restaurant_list_ranking.html").read_text()
    listed = LexborHTMLParser(html).css(".js-rstlist-info .list-rst")

    assert len(listed) == 6  # 5 restaurants and one promoted entry without an id
    assert len(parse_restaurant_list(page(html)).restaurants) == 5


def test_standard_order_has_no_ranks() -> None:
    results = parse_restaurant_list(fixture("standard"))

    assert results.total == 98
    assert len(results.restaurants) == 5
    assert {r.rank for r in results.restaurants} == {None}


def test_no_match_ignores_suggestions() -> None:
    html = (FIXTURES / "restaurant_list_no_match.html").read_text()
    suggestions = LexborHTMLParser(html).css(".js-rstlist-info .list-rst[data-rst-id]")
    results = parse_restaurant_list(page(html))

    assert suggestions  # the page does list restaurants...
    assert results.total == 0
    assert results.restaurants == ()  # ...but none of them match


def test_not_found_page() -> None:
    with pytest.raises(NotFoundError) as caught:
        parse_restaurant_list(fixture("not_found"))

    assert caught.value.path == PATH


def test_missing_budget_is_none() -> None:
    results = parse_restaurant_list(fixture("small"))

    no_budget = results.restaurants[15]  # lists neither a dinner nor a lunch budget
    assert (no_budget.dinner_budget, no_budget.lunch_budget) == (None, None)


def test_challenge_page_is_a_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_restaurant_list(page((FIXTURES / "cloudflare_challenge.html").read_text()))


def test_positive_total_without_items_is_a_parse_error() -> None:
    with pytest.raises(ParseError, match="reports 98 restaurants but lists none"):
        parse_restaurant_list(list_page("98"))


def test_item_without_link_is_a_parse_error() -> None:
    broken = '<div class="list-rst" data-rst-id="13000001"><span>店</span></div>'

    with pytest.raises(ParseError, match="no name or link"):
        parse_restaurant_list(list_page("1", broken))


def test_sparse_item() -> None:
    sparse = item(
        '<span class="list-rst__rating-val">-</span>'
        '<em class="list-rst__rvw-count-num">1,234</em>'
        '<div class="list-rst__area-genre">うどん、そば</div>'
        '<span class="list-rst__rank-no">x</span>'
        '<span class="list-rst__holiday-text"> - </span>'
    )
    (restaurant,) = parse_restaurant_list(list_page("1,234", sparse)).restaurants

    assert restaurant.rating is None
    assert restaurant.review_count == 1234
    assert restaurant.save_count is None
    assert (restaurant.location, restaurant.genres) == (None, ("うどん", "そば"))
    assert restaurant.rank is None
    assert restaurant.closed_days is None
    assert restaurant.awards == ()


def test_total_with_thousands_separator() -> None:
    assert parse_restaurant_list(list_page("139,753", item(""))).total == 139753


def test_breadcrumb_names_the_searched_location() -> None:
    results = parse_restaurant_list(fixture("small"))

    assert results.location is not None
    assert results.location.prefecture_name == "東京都"
    assert results.location.area is not None
    assert results.location.area.code == "A1302"
    assert results.location.sub_area is not None
    assert (results.location.sub_area.code, results.location.sub_area.name) == (
        "A130204",
        "地区1・地区1北",
    )


def test_page_without_breadcrumb_has_no_location() -> None:
    results = parse_restaurant_list(list_page("1", item("")))

    assert results.location is None


def crumb_page(path: str, crumbs: list[tuple[str, str]], current: str) -> Page:
    """A top page as tabelog.com shapes it in the city tree: same breadcrumb as the area tree."""
    links = "".join(
        f'<li class="c-breadcrumbs__item"><a href="https://tabelog.com{href}">{name}</a></li>'
        for href, name in crumbs
    )
    html = (
        "<html><head><title>グルメ</title></head><body>"
        f'<ol class="c-breadcrumbs c-breadcrumbs--mappin">{links}'
        f'<li class="c-breadcrumbs__item is-current">{current}</li></ol>'
        '<div class="c-page-count">全 0 件</div><div class="js-rstlist-info"></div>'
        "</body></html>"
    )
    return Page(path=path, url=f"https://tabelog.com{path}", html=html, fetched_via="direct")


NATIONWIDE = ("/rstLst/", "全国")
TOKYO = ("/tokyo/", "東京都")


def test_a_city_page_names_its_city() -> None:
    results = parse_restaurant_list(crumb_page("/tokyo/C13114/", [NATIONWIDE, TOKYO], "区1"))

    assert results.location is not None
    assert (results.location.kind, results.location.code) == (LocationKind.CITY, "C13114")
    assert results.location.name == "区1"
    assert results.location.area is None


def test_a_town_page_names_its_town_and_city() -> None:
    page = crumb_page(
        "/tokyo/C13114/C36655/", [NATIONWIDE, TOKYO, ("/tokyo/C13114/rstLst/", "区1")], "町1"
    )

    location = parse_restaurant_list(page).location

    assert location is not None
    assert location.city == Place(code="C13114", name="区1")
    assert location.town == Place(code="C36655", name="町1")
    assert location.kind is LocationKind.TOWN


# --- the page's range (list-page-beyond-range) -------------------------------------


def ranged_page(count: str, listed: int) -> Page:
    """A list page whose count says `count` and that lists `listed` restaurants."""
    items = "".join(item("", f"1300{n:04d}") for n in range(1, listed + 1))
    return page(
        "<html lang='ja'><head><title>一覧 | 食べログ</title></head><body>"
        f'<div class="c-page-count">{count}</div>'
        f'<div class="js-rstlist-info">{items}</div></body></html>'
    )


@pytest.mark.parametrize(
    ("count", "listed", "kept"),
    [
        ("1~5 件を表示 / 全 5 件", 15, 5),  # others follow the matches
        ("1~20 件を表示 / 全 98 件", 20, 20),  # a full page is unchanged
        ("41~53 件を表示 / 全 53 件", 13, 13),  # a later page
        ("21~40 件を表示 / 全 40 件", 12, 12),  # a range wider than the page lists
        ("全 15 件", 15, 15),  # no range shown
        ("5~1 件を表示 / 全 15 件", 15, 15),  # a range that runs backwards
        ("0~3 件を表示 / 全 15 件", 15, 15),  # a range that starts before 1
        ("1~5 件を表示 / 全 5 件".replace("~", "～"), 15, 5),  # full-width tilde
        ("1~1,000 件を表示 / 全 1,200 件", 7, 7),  # thousands separator
    ],
)
def test_restaurants_are_limited_to_the_pages_range(count: str, listed: int, kept: int) -> None:
    results = parse_restaurant_list(ranged_page(count, listed))

    assert len(results.restaurants) == kept
    assert [r.id for r in results.restaurants] == [f"1300{n:04d}" for n in range(1, kept + 1)]


def test_the_range_does_not_change_the_total_or_the_order() -> None:
    results = parse_restaurant_list(ranged_page("1~3 件を表示 / 全 3 件", 8))

    assert results.total == 3
    assert [r.id for r in results.restaurants] == ["13000001", "13000002", "13000003"]


def test_a_padded_list_page_keeps_only_the_matches() -> None:
    results = parse_restaurant_list(fixture("padded"))
    listed = LexborHTMLParser(fixture("padded").html).css(".js-rstlist-info .list-rst[data-rst-id]")

    assert len(listed) == 15  # the page lists ten restaurants after its five matches
    assert results.total == 5
    assert [r.id for r in results.restaurants] == [f"1300000{n}" for n in range(1, 6)]
    assert all("とんかつ" in r.genres for r in results.restaurants)
