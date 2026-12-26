from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Page
from umai_mcp.tabelog.parsers.genre_list import SELECTORS, parse_genre_list

FIXTURES = Path(__file__).parents[1] / "fixtures" / "xml"
PATH = "/xml/list_category3?LstCatD=ZZ0101&type=search"


def page(xml: str) -> Page:
    return Page(path=PATH, url=f"https://tabelog.com{PATH}", html=xml, fetched_via="direct")


def items(*entries: str) -> Page:
    return page(
        '<?xml version="1.0" encoding="utf-8" ?>\n<items>\n' + "\n".join(entries) + "\n</items>\n"
    )


def test_snapshot(snapshot: SnapshotAssertion) -> None:
    xml = (FIXTURES / "genre_list_level2.xml").read_text()

    assert [genre.model_dump() for genre in parse_genre_list(page(xml))] == snapshot


def test_the_selectors_are_the_elements_read() -> None:
    assert SELECTORS == ("items", "item")


def test_the_all_entry_is_not_a_genre() -> None:
    result = parse_genre_list(
        items('<item name="すべて" optval="0" />', '<item name="ジャンル1" optval="GENRE1" />')
    )

    assert [(genre.name, genre.code) for genre in result] == [("ジャンル1", "GENRE1")]


def test_names_are_normalised() -> None:
    result = parse_genre_list(items('<item name="ﾃｽﾄ　１" optval="GENRE1" />'))

    assert result[0].name == "テスト 1"


def test_a_list_with_only_the_all_entry_is_empty_not_an_error() -> None:
    assert parse_genre_list(items('<item name="すべて" optval="0" />')) == ()


@pytest.mark.parametrize(
    "xml",
    [
        "<html><body>Just a moment</body></html>",
        "",
        "<markers><srchinfo cnt='3'/></markers>",
    ],
)
def test_anything_that_is_not_a_category_list_is_a_parse_error(xml: str) -> None:
    with pytest.raises(ParseError):
        parse_genre_list(page(xml))


@pytest.mark.parametrize(
    "entry",
    [
        '<item name="" optval="GENRE1" />',
        '<item name="ジャンル1" optval="" />',
        '<item name="ジャンル1" />',
        '<item name="ジャンル1" optval="A&amp;B=1" />',  # a code goes into the next list's path
        '<item name="ジャンル1" optval="../x" />',
    ],
)
def test_an_item_without_a_name_or_with_an_unsafe_code_is_a_parse_error(entry: str) -> None:
    with pytest.raises(ParseError):
        parse_genre_list(items(entry))


def test_no_fixture_holds_a_real_genre_name() -> None:
    # The names and codes of the tree are tabelog.com's data: fixtures generate them.
    for fixture in FIXTURES.glob("genre_list*.xml"):
        text = fixture.read_text()
        assert "ジャンル" in text
        assert all(word not in text for word in ("寿司", "ラーメン", "居酒屋", "RC0"))
