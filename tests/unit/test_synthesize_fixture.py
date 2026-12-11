import pytest
from selectolax.lexbor import LexborHTMLParser
from synthesize_fixture import Options, synthesize

from tabelog_mcp.tabelog.models import Page, SearchResults
from tabelog_mcp.tabelog.parsers.restaurant_list import parse_restaurant_list


def item(rst_id: str, name: str, area: str = "人形町駅 250m / ピザ", rating: str = "3.61") -> str:
    """A list item shaped like the site's, with parts the parser ignores."""
    return (
        f'<div class="list-rst" data-rst-id="{rst_id}" id="rst-{rst_id}">'
        f'<img src="https://tblg.k-img.com/{rst_id}.jpg">'
        f'<a class="list-rst__rst-name-target" href="https://tabelog.com/tokyo/A1302/A130204/{rst_id}/"'
        f' target="_blank">{name}</a>'
        f'<div class="list-rst__area-genre">{area}</div>'
        f'<span class="list-rst__rating-val">{rating}</span>'
        f'<a class="list-rst__rvw-count-target" href="https://tabelog.com/tokyo/A1302/A130204/{rst_id}/dtlrvwlst/">'
        '<em class="list-rst__rvw-count-num">1,234</em></a>'
        '<li class="c-rating-v3"><i class="c-rating-v3__time--dinner"></i>'
        '<span class="c-rating-v3__val">￥3,000～￥3,999</span></li>'
        '<span class="list-rst__holiday-text">日曜日</span>'
        f'<p class="list-rst__pr">{name}の自慢のピザ</p>'
        "</div>"
    )


PROMOTED = '<div class="list-rst"><a href="https://tabelog.com/ad/">広告の店</a></div>'


def raw_page(*items: str, count: str = "1~3 件を表示 / 全 3 件") -> str:
    return (
        "<html lang='ja'><head><title>人形町のピザ | 食べログ</title>"
        "<script>track()</script></head>"
        "<body><nav>人形町 ピザ ナポリ</nav>"
        f'<div class="list-controll"><div class="c-page-count">{count}</div></div>'
        f'<div class="js-rstlist-info">{"".join(items)}</div>'
        "<footer>© Kakaku.com</footer></body></html>"
    )


REAL = raw_page(
    item("13000123", "ナポリの窯 人形町店"),
    PROMOTED,
    item("13000456", "ピッツェリア 小伝馬町", area="ピザ、イタリアン", rating="-"),
    item("13000789", "窯焼きピザ 浜町", area="浜町駅 80m / ピザ"),
)
REAL_VALUES = (
    "ナポリの窯",
    "ピッツェリア",
    "窯焼きピザ",
    "広告の店",
    "人形町駅",
    "浜町駅",
    "13000123",
    "13000456",
    "13000789",
    "k-img",
    "track()",
    "Kakaku",
    "<nav",
    "自慢",
)


def parsed(html: str) -> SearchResults:
    return parse_restaurant_list(
        Page(path="/tokyo/", url="https://tabelog.com/tokyo/", html=html, fetched_via="solver")
    )


def test_no_real_value_survives() -> None:
    fixture = synthesize(REAL, Options())

    assert [value for value in REAL_VALUES if value in fixture] == []


def test_restaurants_are_renamed_and_renumbered() -> None:
    results = parsed(synthesize(REAL, Options()))

    assert [(r.id, r.name, r.url) for r in results.restaurants] == [
        ("13000001", "Restaurant 1", "https://tabelog.com/tokyo/A1302/A130204/13000001/"),
        ("13000002", "Restaurant 2", "https://tabelog.com/tokyo/A1302/A130204/13000002/"),
        ("13000003", "Restaurant 3", "https://tabelog.com/tokyo/A1302/A130204/13000003/"),
    ]


def test_only_the_name_link_keeps_its_href() -> None:
    tree = LexborHTMLParser(synthesize(REAL, Options()))

    assert [node.attributes.get("class") for node in tree.css("[href]")] == [
        "list-rst__rst-name-target"
    ] * 3
    assert tree.css("[id], [target], img, script, nav, footer, .list-rst__pr") == []


def test_categorical_values_are_kept_and_numbers_replaced() -> None:
    first, second, third = parsed(synthesize(REAL, Options())).restaurants

    assert first.location is not None
    assert first.location.startswith("Station 1 ")
    assert first.genres == ("ピザ",)
    assert (second.location, second.genres) == (None, ("ピザ", "イタリアン"))
    assert second.rating is None  # "-" stays missing
    assert first.rating is not None
    assert 3.0 <= first.rating <= 4.5
    assert first.review_count is not None
    assert first.review_count != 1234
    assert (first.dinner_budget, first.closed_days) == ("¥3,000~¥3,999", "日曜日")
    assert third.location is not None
    assert third.location.startswith("Station 3 ")


def test_promoted_entry_is_kept_empty() -> None:
    tree = LexborHTMLParser(synthesize(REAL, Options()))

    listed = tree.css(".js-rstlist-info .list-rst")
    assert len(listed) == 4
    assert [node.text(strip=True) for node in listed if "data-rst-id" not in node.attributes] == [
        ""
    ]


def test_items_and_total_options() -> None:
    fixture = synthesize(REAL, Options(items=2, total=1234))
    results = parsed(fixture)

    assert [r.name for r in results.restaurants] == ["Restaurant 1", "Restaurant 2"]
    assert results.total == 1234
    assert "1~2 件を表示 / 全 1,234 件" in fixture


def test_name_format_option() -> None:
    results = parsed(synthesize(REAL, Options(name="ピザ店 {n}")))

    assert results.restaurants[0].name == "ピザ店 1"


def test_output_is_reproducible_per_seed() -> None:
    assert synthesize(REAL, Options(seed=1)) == synthesize(REAL, Options(seed=1))
    assert synthesize(REAL, Options(seed=1)) != synthesize(REAL, Options(seed=2))


@pytest.mark.parametrize(
    "raw",
    [
        (
            "<html lang='ja'><head><title>お探しのページが見つかりません [食べログ]</title></head>"
            "<body><p>トップへ戻る</p></body></html>"
        ),
        raw_page(count="全 0 件"),
    ],
)
def test_pages_without_restaurants_keep_title_and_count(raw: str) -> None:
    fixture = synthesize(raw, Options())

    assert "<title>" in fixture
    assert "トップへ戻る" not in fixture
