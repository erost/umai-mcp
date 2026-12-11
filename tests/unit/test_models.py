import pytest
from pydantic import ValidationError

from tabelog_mcp.tabelog.models import Genre, Prefecture, SearchQuery, Sort

# Design "Location hierarchy": slugs in prefecture-code order, verified on all 47 pages.
PREFECTURES_IN_CODE_ORDER = [
    "hokkaido",
    "aomori",
    "iwate",
    "miyagi",
    "akita",
    "yamagata",
    "fukushima",
    "ibaraki",
    "tochigi",
    "gunma",
    "saitama",
    "chiba",
    "tokyo",
    "kanagawa",
    "niigata",
    "toyama",
    "ishikawa",
    "fukui",
    "yamanashi",
    "nagano",
    "gifu",
    "shizuoka",
    "aichi",
    "mie",
    "shiga",
    "kyoto",
    "osaka",
    "hyogo",
    "nara",
    "wakayama",
    "tottori",
    "shimane",
    "okayama",
    "hiroshima",
    "yamaguchi",
    "tokushima",
    "kagawa",
    "ehime",
    "kochi",
    "fukuoka",
    "saga",
    "nagasaki",
    "kumamoto",
    "oita",
    "miyazaki",
    "kagoshima",
    "okinawa",
]


def test_prefecture_codes_are_01_to_47_in_order() -> None:
    codes = {prefecture.value: prefecture.code for prefecture in Prefecture}

    assert codes == {slug: f"{i:02d}" for i, slug in enumerate(PREFECTURES_IN_CODE_ORDER, start=1)}
    assert Prefecture.TOKYO.code == "13"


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
