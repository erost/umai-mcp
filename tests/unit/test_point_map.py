from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Page
from umai_mcp.tabelog.parsers.point_map import SELECTORS, parse_point_map

FIXTURES = Path(__file__).parents[1] / "fixtures" / "xml"
PATH = "/xml/rstmap?maxLat=35.005&minLat=34.995&maxLon=139.0075&minLon=138.9925&lst=20&pg=1"


def page(xml: str) -> Page:
    return Page(path=PATH, url=f"https://tabelog.com{PATH}", html=xml, fetched_via="direct")


def marker(**values: str) -> str:
    """A marker as the map answers it, with parts the parser ignores."""
    attributes = {
        "id": "13000001",
        "rsturl": "/tokyo/A1314/A131401/13000001/",
        "rstname": "Restaurant 1",
        "rstcat": "ラーメン、居酒屋",
        "rvwcnt": "1,234",
        "score": "3.45",
        "price_range1": "￥1,000～￥1,999",
        "price_range2": "￥3,000～￥3,999",
        "station_name": "テスト1駅",
        "lat": "35.001",
        "lng": "139.002",
        "image_url": "https://tblg.k-img.com/1.jpg",
        "pickup_title": "ignored",
    } | values
    return "<marker " + " ".join(f'{name}="{value}"' for name, value in attributes.items()) + " />"


def answer(count: int, *markers: str) -> Page:
    return page(
        '<?xml version="1.0" encoding="utf-8" ?>\n<markers>\n'
        f'<srchinfo cnt="{count}" nextpg="" prevpg="" />\n' + "\n".join(markers) + "\n</markers>\n"
    )


def test_snapshot(snapshot: SnapshotAssertion) -> None:
    xml = (FIXTURES / "point_map_standard.xml").read_text()

    assert parse_point_map(page(xml)).model_dump() == snapshot


def test_the_selectors_are_the_elements_read() -> None:
    assert SELECTORS == ("markers", "srchinfo", "marker")


def test_a_marker_is_read_with_its_position() -> None:
    result = parse_point_map(answer(265, marker()))

    assert (result.path, result.total) == (PATH, 265)
    [read] = result.markers
    assert (read.latitude, read.longitude) == (35.001, 139.002)
    summary = read.summary
    assert summary.id == "13000001"
    assert summary.url == "https://tabelog.com/tokyo/A1314/A131401/13000001/"
    assert summary.genres == ("ラーメン", "居酒屋")
    assert summary.review_count == 1234
    assert summary.rating == 3.45
    assert summary.location == "テスト1駅"


def test_the_second_price_band_is_dinner_and_the_first_lunch() -> None:
    [read] = parse_point_map(answer(1, marker())).markers

    assert read.summary.dinner_budget == "¥3,000~¥3,999"
    assert read.summary.lunch_budget == "¥1,000~¥1,999"


def test_missing_values_are_absent() -> None:
    [read] = parse_point_map(
        answer(1, marker(price_range1="－", price_range2="-", score="0.0", rvwcnt="0", rstcat=""))
    ).markers

    summary = read.summary
    assert (summary.lunch_budget, summary.dinner_budget, summary.rating) == (None, None, None)
    assert summary.review_count == 0  # no reviews is a value, an unrated score is not
    assert summary.genres == ()


def test_what_the_map_does_not_give_is_absent() -> None:
    [read] = parse_point_map(answer(1, marker(station_name=""))).markers

    summary = read.summary
    assert summary.location is None
    assert (summary.save_count, summary.closed_days, summary.rank, summary.awards) == (
        None,
        None,
        None,
        (),
    )


def test_a_marker_that_omits_attributes_is_read_with_them_absent() -> None:
    xml = (
        '<markers><srchinfo cnt="1" />'
        '<marker id="1" rsturl="/tokyo/A1314/A131401/1/" rstname="店" lat="35.0" lng="139.0" />'
        "</markers>"
    )

    [read] = parse_point_map(page(xml)).markers

    summary = read.summary
    assert (summary.rating, summary.review_count, summary.location) == (None, None, None)
    assert (summary.dinner_budget, summary.lunch_budget, summary.genres) == (None, None, ())


def test_an_empty_area_has_no_markers() -> None:
    result = parse_point_map(answer(0))

    assert (result.total, result.markers) == (0, ())


@pytest.mark.parametrize(
    "xml",
    [
        "<html lang='ja'><body>メンテナンス中</body></html>",
        "",
        '<markers><marker id="1" /></markers>',
        '<markers><srchinfo nextpg="" /></markers>',
        '<markers><srchinfo cnt="many" /></markers>',
    ],
)
def test_an_answer_that_is_not_the_map_is_a_parse_error(xml: str) -> None:
    with pytest.raises(ParseError):
        parse_point_map(page(xml))


@pytest.mark.parametrize(
    "broken",
    [
        {"rstname": ""},
        {"rsturl": "https://elsewhere.example/1/"},
        {"rsturl": ""},
        {"id": ""},
        {"lat": "north"},
        {"lng": ""},
    ],
)
def test_a_marker_without_its_essentials_is_a_parse_error(broken: dict[str, str]) -> None:
    with pytest.raises(ParseError):
        parse_point_map(answer(1, marker(**broken)))


def test_no_restaurants_but_markers_is_a_parse_error() -> None:
    with pytest.raises(ParseError, match="lists some"):
        parse_point_map(answer(0, marker()))
