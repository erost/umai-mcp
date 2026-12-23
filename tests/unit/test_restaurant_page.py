from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import Page
from umai_mcp.tabelog.parsers.restaurant_page import parse_restaurant_page

FIXTURES = Path(__file__).parents[1] / "fixtures" / "html"
PATH = "/tokyo/A1303/A130302/13000001/"


def page(html: str) -> Page:
    return Page(path=PATH, url=f"https://tabelog.com{PATH}", html=html, fetched_via="solver")


def rows(*row: str, name: str = "テスト店") -> Page:
    """A minimal restaurant page: a name and one info table."""
    return page(
        f'<html><body><h2 class="display-name">{name}</h2>'
        f'<table class="rstinfo-table__table">{"".join(row)}</table></body></html>'
    )


def row(label: str, value: str) -> str:
    return f"<tr><th>{label}</th><td>{value}</td></tr>"


def test_fixture_snapshot(snapshot: SnapshotAssertion) -> None:
    parsed = parse_restaurant_page(page((FIXTURES / "restaurant_page.html").read_text()))
    assert parsed.model_dump() == snapshot


def test_values_are_the_pages_text_with_lines_kept() -> None:
    parsed = parse_restaurant_page(
        rows(
            row(
                "住所",
                '<p class="rstinfo-table__address"><a>東京都</a><a>港区</a>１－２－３</p>'
                " <a>大きな地図</a>",
            ),
            row("交通手段", "駅から<br>徒歩５分<br> 駅から 400m"),
            row("席数", "ＡＢ席"),
        )
    )
    assert parsed.name == "テスト店"
    assert parsed.details.address == "東京都港区1-2-3"
    assert parsed.details.access == "駅から\n徒歩5分\n駅から 400m"
    assert parsed.details.seats == "AB席"


def test_phone_comes_from_either_label() -> None:
    tel = '<strong class="rstinfo-table__tel-num">03-1111-2222</strong><input type="hidden">'
    assert (
        parse_restaurant_page(rows(row("予約・<br> お問い合わせ", tel))).details.phone
        == "03-1111-2222"
    )
    assert (
        parse_restaurant_page(rows(row("電話番号", "03-3333-4444"))).details.phone == "03-3333-4444"
    )


def test_budget_names_the_meal() -> None:

    def item(time: str, value: str) -> str:
        icon = f'<i class="c-rating-v3__time--{time}"></i>' if time else ""
        return f'<p class="rstinfo-table__budget-item">{icon}<em>{value}</em></p>'

    cell = item("dinner", "￥5,000～") + item("lunch", "-") + item("", "￥1,000～")
    assert (
        parse_restaurant_page(rows(row("予算", cell))).details.budget == "Dinner: ¥5,000~\n¥1,000~"
    )
    assert parse_restaurant_page(rows(row("予算", "3,000円"))).details.budget == "3,000円"


def test_closing_days_are_split_off_the_opening_hours() -> None:
    cell = (
        "月〜金<br>17:00 - 22:00<br>■ 営業時間<br>ラストオーダー21:00<br>■ 定休日<br>日曜日<br>祝日"
        '<p class="rstinfo-table__business-updated">お店が更新（1年前）</p>'
    )
    details = parse_restaurant_page(rows(row("営業時間", cell))).details
    assert details.opening_hours == "月〜金\n17:00 - 22:00\n■ 営業時間\nラストオーダー21:00"
    assert details.closed_days == "日曜日\n祝日"


def test_a_closing_days_row_is_read_and_a_hours_cell_without_them_has_none() -> None:
    parsed = parse_restaurant_page(rows(row("営業時間", "10:00 - 20:00"), row("定休日", "月曜日")))
    assert parsed.details.opening_hours == "10:00 - 20:00"
    assert parsed.details.closed_days == "月曜日"


@pytest.mark.parametrize("closed_first", [False, True])
def test_a_closing_days_row_beats_the_hours_cell_in_either_order(*, closed_first: bool) -> None:
    hours = row("営業時間", "10:00 - 20:00<br>■ 定休日<br>日曜日")
    closed = row("定休日", "月曜日")
    parsed = parse_restaurant_page(rows(*((closed, hours) if closed_first else (hours, closed))))
    assert parsed.details.opening_hours == "10:00 - 20:00"
    assert parsed.details.closed_days == "月曜日"


def test_rows_shown_as_missing_are_absent() -> None:
    parsed = parse_restaurant_page(
        rows(row("駐車場", "-"), row("個室", ""), row("オープン日", "2020年1月"), row("備考", "x"))
    )
    assert parsed.details.parking is None
    assert parsed.details.private_rooms is None
    assert parsed.details.opened == "2020年1月"
    assert parsed.details.model_dump(exclude_none=True) == {"opened": "2020年1月"}


def test_the_first_row_of_a_label_wins() -> None:
    assert (
        parse_restaurant_page(rows(row("席数", "10席"), row("席数", "20席"))).details.seats
        == "10席"
    )


@pytest.mark.parametrize(
    "html",
    [
        "<html><body><p>nothing here</p></body></html>",
        '<html><body><h2 class="display-name">店</h2></body></html>',
        (
            '<html><body><table class="rstinfo-table__table">'
            "<tr><th>住所</th><td>x</td></tr></table></body></html>"
        ),
    ],
)
def test_a_page_without_name_or_table_is_a_parse_error(html: str) -> None:
    with pytest.raises(ParseError, match="restaurant page"):
        parse_restaurant_page(page(html))
