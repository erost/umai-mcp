import pytest
from pydantic import ValidationError

from tabelog_mcp.tabelog.models import Genre, Prefecture, SearchQuery, Sort


def test_prefecture_codes_are_01_to_47_each_used_once() -> None:
    codes = [prefecture.code for prefecture in Prefecture]

    assert sorted(codes) == [f"{i:02d}" for i in range(1, 48)]


# Design "Location hierarchy": codes verified on the prefecture pages.
@pytest.mark.parametrize(
    ("prefecture", "code"),
    [
        (Prefecture.HOKKAIDO, "01"),
        (Prefecture.TOKYO, "13"),
        (Prefecture.KYOTO, "26"),
        (Prefecture.OSAKA, "27"),
        (Prefecture.FUKUOKA, "40"),
        (Prefecture.OKINAWA, "47"),
    ],
)
def test_prefecture_code(prefecture: Prefecture, code: str) -> None:
    assert prefecture.code == code


def test_prefecture_is_looked_up_by_slug() -> None:
    assert Prefecture("tokyo") is Prefecture.TOKYO
    assert Prefecture.TOKYO == "tokyo"
    assert str(Prefecture.TOKYO) == "tokyo"
    assert SearchQuery.model_validate({"prefecture": "osaka"}).prefecture is Prefecture.OSAKA


def test_genres_are_the_46_slugs_seen_on_the_site() -> None:
    assert len(Genre) == 46
    assert {"udon", "ramen", "sushi", "izakaya", "pizza"} <= {genre.value for genre in Genre}


def test_defaults() -> None:
    query = SearchQuery(prefecture=Prefecture.TOKYO)

    assert (query.area, query.sub_area, query.genre, query.sort) == (
        None,
        None,
        None,
        Sort.STANDARD,
    )


@pytest.mark.parametrize(
    "fields",
    [
        {"prefecture": "tokyo", "area": "A1302", "sub_area": "A130204", "genre": "udon"},
        # Osaka city files Namba (A2702xx) under A2701: no area-prefix rule.
        {"prefecture": "osaka", "area": "A2701", "sub_area": "A270202"},
        {"prefecture": "hokkaido", "area": "A0101", "sub_area": "A010302"},
        {"prefecture": "okinawa", "area": "A4701", "sort": "ranking"},
    ],
)
def test_valid_queries(fields: dict[str, str]) -> None:
    query = SearchQuery.model_validate(fields)

    assert query.prefecture == fields["prefecture"]


@pytest.mark.parametrize(
    "fields",
    [
        {"prefecture": "tokio"},
        {"prefecture": "Tokyo/../en"},
        {"prefecture": "Tokyo"},
        {"prefecture": "tokyo", "area": "1302"},
        {"prefecture": "tokyo", "area": "A13020"},
        {"prefecture": "tokyo", "area": "A1302/"},
        {"prefecture": "tokyo", "area": "A1302", "sub_area": "A13020"},
        {"prefecture": "tokyo", "sub_area": "A130204"},
        {"prefecture": "osaka", "area": "A1302"},
        {"prefecture": "tokyo", "area": "A1302", "sub_area": "A270202"},
        {"prefecture": "tokyo", "genre": "lunch"},
        {"prefecture": "tokyo", "genre": "cond04-00-00"},
        {"prefecture": "tokyo", "genre": "pizza/2"},
        {"prefecture": "tokyo", "genre": "RC0123"},
        {"prefecture": "tokyo", "sort": "rt"},
        {"prefecture": "tokyo", "page": "2"},
    ],
)
def test_invalid_queries(fields: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        SearchQuery.model_validate(fields)


def test_query_is_frozen() -> None:
    query = SearchQuery(prefecture=Prefecture.TOKYO)

    with pytest.raises(ValidationError):
        query.area = "A1302"
