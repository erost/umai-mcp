import pytest
from pydantic import ValidationError

from umai_mcp.tabelog.models import (
    CriteriaComparison,
    Genre,
    Location,
    LocationInput,
    LocationKind,
    Place,
    Prefecture,
    SearchCriteria,
    SearchQuery,
    SearchStatus,
    Sort,
)


def test_prefecture_codes_are_01_to_47_each_used_once() -> None:
    codes = [prefecture.code for prefecture in Prefecture]

    assert sorted(codes) == [f"{i:02d}" for i in range(1, 48)]


def test_prefecture_japanese_names_are_unique_and_official() -> None:
    names = [prefecture.ja_name for prefecture in Prefecture]

    assert len(set(names)) == 47
    assert all(name.endswith(("都", "道", "府", "県")) for name in names)
    assert Prefecture.TOKYO.ja_name == "東京都"
    assert Prefecture.HOKKAIDO.ja_name == "北海道"
    assert Prefecture.OSAKA.ja_name == "大阪府"


def test_prefecture_is_looked_up_by_slug() -> None:
    assert Prefecture("tokyo") is Prefecture.TOKYO
    assert Prefecture.TOKYO == "tokyo"
    assert str(Prefecture.TOKYO) == "tokyo"
    assert SearchQuery.model_validate({"prefecture": "osaka"}).prefecture is Prefecture.OSAKA


@pytest.mark.parametrize(
    "fields",
    [
        {"prefecture": "tokyo", "area": "A1302", "sub_area": "A130204", "genre": "udon"},
        # Osaka city files Namba (A2702xx) under A2701: no area-prefix rule.
        {"prefecture": "osaka", "area": "A2701", "sub_area": "A270202"},
        {"prefecture": "hokkaido", "area": "A0101", "sub_area": "A010302"},
        {"prefecture": "okinawa", "area": "A4701", "sort": "ranking"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1157"},
        {"prefecture": "hokkaido", "area": "A0101", "sub_area": "A010101", "station": "R250"},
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
        {"prefecture": "tokyo", "area": "A1311", "station": "R1157"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "1157"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1234567"},
    ],
)
def test_invalid_queries(fields: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        SearchQuery.model_validate(fields)


def test_location_codes_from_the_top_down() -> None:
    query = SearchQuery(
        prefecture=Prefecture.TOKYO, area="A1311", sub_area="A131101", station="R1157"
    )

    assert query.location_codes() == (
        (LocationKind.AREA, "A1311"),
        (LocationKind.SUB_AREA, "A131101"),
        (LocationKind.STATION, "R1157"),
    )
    assert SearchQuery(prefecture=Prefecture.TOKYO).location_codes() == ()


@pytest.mark.parametrize(
    "fields",
    [
        {"prefecture": "tokyo", "name": "上野駅"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1157"},
        {"prefecture": "tokyo"},
    ],
)
def test_location_input_takes_a_name_or_codes(fields: dict[str, str]) -> None:
    assert LocationInput.model_validate(fields).prefecture is Prefecture.TOKYO


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"prefecture": "tokyo", "name": "上野駅", "area": "A1311"}, "not both"),
        ({"prefecture": "tokyo", "name": "  "}, "at least 1 character"),
        (
            {"prefecture": "tokyo", "area": "A1311", "station": "R1157"},
            "a station needs a sub-area",
        ),
        ({"prefecture": "tokio", "name": "上野駅"}, "prefecture"),
    ],
)
def test_location_input_rejects(fields: dict[str, str], reason: str) -> None:
    with pytest.raises(ValidationError, match=reason):
        LocationInput.model_validate(fields)


def test_location_describes_its_deepest_level() -> None:
    station = Location(
        prefecture=Prefecture.TOKYO,
        area=Place(code="A1311", name="上野・浅草・日暮里"),
        sub_area=Place(code="A131101", name="上野・御徒町・湯島"),
        station=Place(code="R1157", name="上野駅"),
    )
    prefecture = Location(prefecture=Prefecture.TOKYO)

    assert (station.kind, station.code, station.name) == (LocationKind.STATION, "R1157", "上野駅")
    assert (prefecture.kind, prefecture.code, prefecture.name) == (
        LocationKind.PREFECTURE,
        "tokyo",
        "東京都",
    )
    dumped = station.model_dump(mode="json")
    assert dumped["kind"] == "station"
    assert dumped["prefecture_name"] == "東京都"
    assert dumped["sub_area"] == {"code": "A131101", "name": "上野・御徒町・湯島"}


YAKITORI_RANKING = SearchCriteria(genre=Genre.YAKITORI, sort=Sort.RANKING)


def test_equal_criteria_are_complete() -> None:
    comparison = CriteriaComparison(requested=YAKITORI_RANKING, applied=YAKITORI_RANKING)

    assert comparison.status is SearchStatus.COMPLETE


@pytest.mark.parametrize(
    "applied",
    [SearchCriteria(), SearchCriteria(genre=Genre.YAKITORI), SearchCriteria(sort=Sort.RANKING)],
)
def test_different_criteria_are_partial(applied: SearchCriteria) -> None:
    comparison = CriteriaComparison(requested=YAKITORI_RANKING, applied=applied)

    assert comparison.status is SearchStatus.PARTIAL


def test_criteria_default_to_no_genre_and_standard_sort() -> None:
    assert SearchCriteria() == SearchCriteria(genre=None, sort=Sort.STANDARD)


def test_criteria_models_are_frozen() -> None:
    comparison = CriteriaComparison(requested=SearchCriteria(), applied=SearchCriteria())

    with pytest.raises(ValidationError):
        comparison.applied = YAKITORI_RANKING
    with pytest.raises(ValidationError):
        YAKITORI_RANKING.genre = None
