import pytest

from umai_mcp.tabelog.errors import NotFoundError, ParseError
from umai_mcp.tabelog.models import LocationKind, Page, Prefecture
from umai_mcp.tabelog.parsers.location_page import (
    ChildLink,
    parse_location_href,
    parse_location_page,
)

SITE = "https://tabelog.com"


def breadcrumb(*links: tuple[str, str], current: str) -> str:
    items = "".join(
        f'<li class="c-breadcrumbs__item"><a href="{SITE}{href}">{name}</a></li>'
        for href, name in [("/rstLst/", "全国"), *links]
    )
    return (
        '<ol class="list-balloon__breadcrumb c-breadcrumbs c-breadcrumbs--mappin">'
        f'{items}<li class="c-breadcrumbs__item is-current"><span>{current}</span></li></ol>'
    )


def picker(*links: tuple[str, str], item: str = "list-balloon__list-item") -> str:
    anchors = "".join(
        f'<li class="{item}"><a href="{SITE}{href}">{name}</a></li>' for href, name in links
    )
    return f'<div id="js-leftnavi-area-balloon"><ul>{anchors}</ul></div>'


def page(path: str, body: str, title: str = "上野のグルメ") -> Page:
    html = f"<html lang='ja'><head><title>{title}</title></head><body>{body}</body></html>"
    return Page(path=path, url=SITE + path, html=html, fetched_via="direct")


SUB_AREA_PAGE = page(
    "/tokyo/A1311/A131101/",
    breadcrumb(
        ("/tokyo/", "東京都"), ("/tokyo/A1311/", "上野・浅草・日暮里"), current="上野・御徒町・湯島"
    )
    + picker(
        ("/tokyo/A1311/A131101/R1157/rstLst/", "上野駅"),
        ("/tokyo/A1311/A131101/R1937/rstLst/", "御徒町駅"),
        ("/tokyo/A1311/A131101/R1157/rstLst/", "上野駅"),  # duplicates are dropped
        ("/tokyo/A1311/A131101/rstLst/?LstRange=SF", "300m[246件]"),  # a filter, not a child
        ("/tokyo/P002691/premiseLst/", "JR上野駅"),  # a facility
        ("/tokyo/A1304/A130401/R5172/rstLst/", "新宿駅"),  # another sub-area's station
    )
    # Shortcuts outside the picker are ignored.
    + '<ul><li class="list-balloon__list-item">'
    + f'<a href="{SITE}/tokyo/A1311/A131101/R9/rstLst/">x</a></li></ul>',
)


def test_sub_area_page_lists_its_stations() -> None:
    result = parse_location_page(SUB_AREA_PAGE)

    assert result.location.kind is LocationKind.SUB_AREA
    assert result.location.area is not None
    assert result.location.area.name == "上野・浅草・日暮里"
    assert result.location.name == "上野・御徒町・湯島"
    assert result.children == (
        ChildLink(kind=LocationKind.STATION, code="R1157", name="上野駅"),
        ChildLink(kind=LocationKind.STATION, code="R1937", name="御徒町駅"),
    )


def test_city_area_files_sub_areas_from_other_code_ranges() -> None:
    result = parse_location_page(
        page(
            "/osaka/A2701/",
            breadcrumb(("/osaka/", "大阪府"), current="大阪市")
            + picker(
                ("/osaka/A2701/A270101/", "大阪駅・梅田・新地"),
                ("/osaka/A2701/A270202/", "難波・日本橋・道頓堀"),
                ("/osaka/A2702/A270202/", "難波"),  # not under this page
                item="list-balloon__sub-list-item",
            ),
        )
    )

    assert [(child.code, child.kind) for child in result.children] == [
        ("A270101", LocationKind.SUB_AREA),
        ("A270202", LocationKind.SUB_AREA),
    ]


def test_prefecture_page_lists_areas_and_skips_deeper_shortcuts() -> None:
    result = parse_location_page(
        page(
            "/tokyo/",
            breadcrumb(current="東京都")
            + picker(
                ("/tokyo/A1301/", "銀座・新橋・有楽町"),
                ("/tokyo/A1303/A130302/", "恵比寿"),
                ("/tokyo/R4698/rstLst/", "渋谷駅"),
            ),
        )
    )

    assert result.location.kind is LocationKind.PREFECTURE
    assert result.children == (
        ChildLink(kind=LocationKind.AREA, code="A1301", name="銀座・新橋・有楽町"),
    )


def test_names_are_normalised() -> None:
    result = parse_location_page(
        page(
            "/tokyo/A1311/",
            breadcrumb(("/tokyo/", "東京都"), current="上野・浅草　日暮里")
            + picker(("/tokyo/A1311/A131199/", "ＯＢＰ・ｶﾞｰﾃﾞﾝ")),
        )
    )

    assert result.location.name == "上野・浅草 日暮里"
    assert result.children[0].name == "OBP・ガーデン"


def test_station_page_has_no_children() -> None:
    result = parse_location_page(
        page(
            "/tokyo/A1311/A131101/R1157/",
            breadcrumb(
                ("/tokyo/", "東京都"),
                ("/tokyo/A1311/", "上野・浅草・日暮里"),
                ("/tokyo/A1311/A131101/", "上野・御徒町・湯島"),
                current="上野駅",
            )
            + picker(("/tokyo/A1311/A131101/R1157/rstLst/?LstRange=SF", "300m")),
        )
    )

    assert result.location.kind is LocationKind.STATION
    assert result.location.sub_area is not None
    assert result.location.sub_area.name == "上野・御徒町・湯島"
    assert result.children == ()


def test_not_found_page() -> None:
    with pytest.raises(NotFoundError):
        parse_location_page(
            page("/tokyo/A1399/", "", title="お探しのページが見つかりません [食べログ]")
        )


def test_page_without_breadcrumb() -> None:
    with pytest.raises(ParseError):
        parse_location_page(page("/tokyo/A1311/", picker(("/tokyo/A1311/A131101/", "上野"))))


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/tokyo/", (Prefecture.TOKYO, ())),
        (
            f"{SITE}/tokyo/A1311/A131101/R1157/rstLst/?LstRange=SF",
            (Prefecture.TOKYO, ("A1311", "A131101", "R1157")),
        ),
        ("/tokyo/A1302/rstLst/udon/?Srt=D", (Prefecture.TOKYO, ("A1302",))),
        ("/rstLst/", None),
        ("/matome/", None),
        ("/tokyo/P002691/premiseLst/", None),
        ("/tokyo/A1311/A131101/13000123/", None),
        ("https://example.com/tokyo/", None),
    ],
)
def test_parse_location_href(
    href: str, expected: tuple[Prefecture, tuple[str, ...]] | None
) -> None:
    assert parse_location_href(href) == expected
