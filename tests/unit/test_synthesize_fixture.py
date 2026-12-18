import pytest
from selectolax.lexbor import LexborHTMLParser
from synthesize_fixture import Options, synthesize

from umai_mcp.tabelog.models import Location, Page, Place, SearchResults
from umai_mcp.tabelog.parsers.breadcrumb import read_breadcrumb
from umai_mcp.tabelog.parsers.restaurant_list import parse_restaurant_list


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


LOCATION_RAW = (
    "<html lang='ja'><head><title>上野・御徒町・湯島のグルメ | 食べログ</title>"
    '<link rel="canonical" href="https://tabelog.com/tokyo/A1311/A131101/"></head><body>'
    '<div id="js-leftnavi-area-balloon" data-x="1">'
    '<ol class="c-breadcrumbs c-breadcrumbs--mappin">'
    '<li class="c-breadcrumbs__item"><a href="https://tabelog.com/rstLst/">全国</a></li>'
    '<li class="c-breadcrumbs__item"><a href="https://tabelog.com/tokyo/">東京都</a></li>'
    '<li class="c-breadcrumbs__item"><a href="https://tabelog.com/tokyo/A1311/">上野・浅草・日暮里</a></li>'
    '<li class="c-breadcrumbs__item is-current"><span>上野・御徒町・湯島</span></li></ol>'
    '<ul><li class="list-balloon__list-item">'
    '<a href="https://tabelog.com/tokyo/A1311/A131101/R1157/rstLst/">上野駅</a></li>'
    '<li class="list-balloon__list-item">'
    '<a href="https://tabelog.com/tokyo/A1311/A131101/R1937/rstLst/">御徒町駅</a></li>'
    '<li class="list-balloon__sub-list-item">'
    '<a href="https://tabelog.com/tokyo/P002691/premiseLst/">JR上野駅</a></li>'
    '<li class="list-balloon__list-item">'
    '<a href="https://tabelog.com/tokyo/C13106/rstLst/">台東区</a></li></ul></div>'
    '<div id="rst-13000123">広告</div></body></html>'
)
LOCATION_REAL_VALUES = ("上野", "御徒町", "JR", "台東区", "P002691", "C13106", "13000123", "data-x")


def location(fixture: str, path: str = "/tokyo/A1311/A131101/") -> Location | None:
    return read_breadcrumb(LexborHTMLParser(fixture), path)


def test_location_names_are_generated_and_codes_kept() -> None:
    fixture = synthesize(LOCATION_RAW, Options())
    result = location(fixture)

    assert [value for value in LOCATION_REAL_VALUES if value in fixture] == []
    assert "<title>テストページ | 食べログ</title>" in fixture
    assert result is not None
    assert result.area == Place(code="A1311", name="エリア1・エリア1東")
    assert result.name == "地区1・地区1北"
    assert result.prefecture_name == "東京都"
    assert "全国" in fixture


def test_the_area_picker_is_dropped() -> None:
    fixture = synthesize(LOCATION_RAW, Options())

    assert "js-leftnavi-area-balloon" not in fixture
    assert "R1157" not in fixture
    assert "list-balloon" not in fixture


def test_city_and_town_breadcrumbs_keep_their_codes() -> None:
    raw = (
        "<html lang='ja'><head><title>本町のグルメ | 食べログ</title>"
        '<link rel="canonical" href="https://tabelog.com/tokyo/C13114/C36655/"></head><body>'
        '<ol class="c-breadcrumbs c-breadcrumbs--mappin">'
        '<li class="c-breadcrumbs__item"><a href="https://tabelog.com/tokyo/">東京都</a></li>'
        '<li class="c-breadcrumbs__item"><a href="https://tabelog.com/tokyo/C13114/rstLst/">中野区</a></li>'
        '<li class="c-breadcrumbs__item is-current"><span>本町</span></li></ol></body></html>'
    )

    fixture = synthesize(raw, Options())
    result = location(fixture, "/tokyo/C13114/C36655/")

    assert "中野区" not in fixture
    assert "本町" not in fixture
    assert result is not None
    assert result.city == Place(code="C13114", name="市町2")
    assert result.town == Place(code="C36655", name="市町1")  # the current item is named first


def test_top_page_keeps_restaurants_and_location() -> None:
    """A location's top page lists restaurants and carries the location breadcrumb."""
    raw = LOCATION_RAW.replace(
        '<div id="rst-13000123">広告</div>',
        '<div class="list-controll"><div class="c-page-count">1~2 件を表示 / 全 2 件</div></div>'
        f'<div class="js-rstlist-info">{item("13000123", "上野の焼鳥")}'
        f"{item('13000456', '御徒町の焼鳥')}</div>",
    )

    fixture = synthesize(raw, Options())
    results = parse_restaurant_list(
        Page(path="/tokyo/A1311/A131101/", url="", html=fixture, fetched_via="direct")
    )

    assert [value for value in (*LOCATION_REAL_VALUES, "焼鳥") if value in fixture] == []
    assert [r.name for r in results.restaurants] == ["Restaurant 1", "Restaurant 2"]
    assert results.location is not None
    assert results.location.name == "地区1・地区1北"


def test_own_location_falls_back_to_view_tabs() -> None:
    raw = LOCATION_RAW.replace(
        '<link rel="canonical" href="https://tabelog.com/tokyo/A1311/A131101/">',
        "",
    ).replace(
        "</body>",
        '<ul><li class="navi-rstlst__tab">'
        '<a href="https://tabelog.com/tokyo/A1311/A131101/rstLst/">ランキング</a></li></ul></body>',
    )

    fixture = synthesize(raw, Options())

    assert "地区1・地区1北" in fixture


def test_unknown_own_location_gets_a_generic_name() -> None:
    raw = LOCATION_RAW.replace(
        '<link rel="canonical" href="https://tabelog.com/tokyo/A1311/A131101/">', ""
    )

    assert "現在地" in synthesize(raw, Options())
