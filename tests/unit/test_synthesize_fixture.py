import pytest
from selectolax.lexbor import LexborHTMLParser
from synthesize_fixture import (
    MAP_CENTRE,
    MAP_SPREAD,
    Options,
    synthesize,
    synthesize_genre_list,
    synthesize_map,
)

from umai_mcp.tabelog.models import Location, Page, Place, SearchResults
from umai_mcp.tabelog.parsers.breadcrumb import read_breadcrumb
from umai_mcp.tabelog.parsers.genre_list import parse_genre_list
from umai_mcp.tabelog.parsers.point_map import parse_point_map
from umai_mcp.tabelog.parsers.restaurant_list import parse_restaurant_list
from umai_mcp.tabelog.parsers.restaurant_page import parse_restaurant_page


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


REAL_PAGE = (
    "<html><head><title>本物の店 - 恵比寿/フレンチ | 食べログ</title></head><body>"
    '<h2 class="display-name">本物の店</h2><div class="rstinfo-table">'
    '<table class="rstinfo-table__table">'
    "<tr><th>店名</th><td>本物の店 (Real Shop)</td></tr>"
    "<tr><th>予約・<br>お問い合わせ</th><td>"
    '<strong class="rstinfo-table__tel-num">03-9999-8888</strong></td></tr>'
    '<tr><th>住所</th><td><p class="rstinfo-table__address"><a>東京都</a>架空区山田9-9-9</p>'
    '<img src="https://maps.example/key=SECRET"></td></tr>'
    "<tr><th>交通手段</th><td>架空駅から777m</td></tr>"
    "<tr><th>営業時間</th><td>月〜金<br>17:30 - 22:00<br>■ 定休日<br>"
    "不定休（本物ビルに準ずる）</td></tr>"
    '<tr><th>予算</th><td><p class="rstinfo-table__budget-item">'
    '<i class="c-rating-v3__time--dinner"></i><em>￥5,000～</em></p></td></tr>'
    "<tr><th>席数</th><td>15席</td></tr>"
    "<tr><th>個室</th><td>有<p>本物の個室の説明</p></td></tr>"
    "<tr><th>ホームページ</th><td>https://real-shop.example/</td></tr>"
    "<tr><th>受賞・選出歴</th><td>本物の賞</td></tr>"
    "</table></div></body></html>"
)


def test_restaurant_page_keeps_what_the_parser_reads_with_generated_values() -> None:
    fixture = synthesize(REAL_PAGE, Options())
    for real in ("本物", "Real Shop", "9999-8888", "山田", "架空", "SECRET", "real-shop", "受賞"):
        assert real not in fixture
    parsed = parse_restaurant_page(
        Page(path="/tokyo/A1303/A130302/13000001/", url="u", html=fixture, fetched_via="solver")
    )
    details = parsed.details
    assert parsed.name == "Restaurant 1"
    assert details.phone == "03-0000-0000"
    assert details.address == "東京都テスト区1-2-3 テストビル"
    assert details.access is not None
    assert "架空" not in details.access
    assert details.opening_hours == "月〜金\n17:30 - 22:00"
    assert details.closed_days == "不定休"
    assert details.budget == "Dinner: ¥5,000~"
    assert details.private_rooms == "有\n備考"
    assert details.website == "https://example.com/restaurant-1"
    assert details.seats is not None
    assert details.seats.endswith("席")


def test_restaurant_page_keeps_short_closing_days_and_the_name_format() -> None:
    page = REAL_PAGE.replace("不定休（本物ビルに準ずる）", "月・火")
    fixture = synthesize(page, Options(name="Shop {n}"))
    parsed = parse_restaurant_page(Page(path="/p/", url="u", html=fixture, fetched_via="solver"))
    assert parsed.name == "Shop 1"
    assert parsed.details.closed_days == "月・火"


# --- map answers (search-around-point) ------------------------------------------

REAL_MAP = (
    '<?xml version="1.0" encoding="utf-8" ?>\n<markers>\n'
    '<srchinfo cnt="265" nextpg="次の20件" prevpg="" />\n'
    '<marker id="13150230" holiday="" icon="/images/map/x.png" lat="35.655361948724725" '
    'lng="139.74218967414012" rsturl="/tokyo/A1314/A131401/13150230/" '
    'rvwlst_url="/tokyo/A1314/A131401/13150230/dtlrvwlst/" rstname="本物の店" '
    'rstcat="インド料理、バル" rvwcnt="274" score="3.45" price_range2="￥3,000～￥3,999" '
    'price_range1="￥1,000～￥1,999" station_name="赤羽橋、麻布十番" '
    'image_url="https://tblg.k-img.com/real.jpg" pickup_user="本物のユーザー" />\n'
    '<marker id="13000002" lat="35.66" lng="139.75" rsturl="/tokyo/A1314/A131401/13000002/" '
    'rstname="別の店" rstcat="居酒屋" rvwcnt="0" score="0.0" price_range1="－" '
    'price_range2="－" station_name="本物駅" />\n'
    "</markers>\n"
)


def test_a_map_answer_keeps_what_the_parser_reads_with_generated_values() -> None:
    fixture = synthesize_map(REAL_MAP, Options())

    for real in (
        "本物",
        "13150230",
        "35.6553",
        "139.7421",
        "赤羽橋",
        "pickup",
        "image_url",
        "icon",
    ):
        assert real not in fixture
    result = parse_point_map(
        Page(path="/xml/rstmap?x", url="https://tabelog.com/x", html=fixture, fetched_via="direct")
    )
    assert result.total == 265
    first, second = result.markers
    assert (first.summary.name, first.summary.id) == ("Restaurant 1", "13000001")
    assert first.summary.url == "https://tabelog.com/tokyo/A1314/A131401/13000001/"
    assert first.summary.genres == ("インド料理", "バル")
    assert first.summary.dinner_budget == "¥3,000~¥3,999"
    assert first.summary.location == "テスト1駅"
    assert (second.summary.rating, second.summary.lunch_budget) == (None, None)  # kept as missing
    for marker in result.markers:
        assert abs(marker.latitude - MAP_CENTRE[0]) <= MAP_SPREAD[0]
        assert abs(marker.longitude - MAP_CENTRE[1]) <= MAP_SPREAD[1]


def test_map_options_and_seed() -> None:
    first = synthesize_map(REAL_MAP, Options(items=1, total=7, name="Shop {n}"))

    assert 'cnt="7"' in first
    assert first.count("<marker ") == 1
    assert 'rstname="Shop 1"' in first
    assert synthesize_map(REAL_MAP, Options(seed=1)) == synthesize_map(REAL_MAP, Options(seed=1))
    assert synthesize_map(REAL_MAP, Options(seed=1)) != synthesize_map(REAL_MAP, Options(seed=2))


def test_an_answer_with_no_count_is_synthesized_as_empty() -> None:
    assert 'cnt="0"' in synthesize_map("<markers></markers>", Options())


REAL_GENRES = """<?xml version="1.0" encoding="utf-8" ?>
<items>
<item name="すべて" optval="0" />
<item name="本物の寿司" optval="RC010201" />
<item name="本物の回転寿司" optval="RC010202" />
</items>
"""


def test_a_genre_list_keeps_what_the_parser_reads_with_generated_names_and_codes() -> None:
    fixture = synthesize_genre_list(REAL_GENRES, Options())

    for real in ("本物", "寿司", "RC01"):
        assert real not in fixture
    genres = parse_genre_list(
        Page(
            path="/xml/list_category3?x",
            url="https://tabelog.com/x",
            html=fixture,
            fetched_via="direct",
        )
    )
    assert [(g.name, g.code) for g in genres] == [("ジャンル1", "GENRE1"), ("ジャンル2", "GENRE2")]
    assert 'name="すべて" optval="0"' in fixture  # the form's own "all" entry is kept


def test_a_genre_list_can_be_cut_short() -> None:
    fixture = synthesize_genre_list(REAL_GENRES, Options(items=2))

    assert fixture.count("<item ") == 2
