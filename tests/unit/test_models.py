import pytest
from pydantic import ValidationError

from umai_mcp.tabelog.models import (
    BudgetBand,
    CriteriaComparison,
    Genre,
    Location,
    LocationInput,
    LocationKind,
    Place,
    Prefecture,
    Radius,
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
        {"prefecture": "tokyo", "city": "C13114"},
        {"prefecture": "tokyo", "city": "C13114", "town": "C36655", "genre": "yakitori"},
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
        {"prefecture": "tokyo", "page": 0},
        {"prefecture": "tokyo", "page": 1.5},
        {"prefecture": "tokyo", "radius": 300},
        {"prefecture": "tokyo", "radius": 400},
        {"prefecture": "tokyo", "area": "A1303", "sub_area": "A130302", "radius": 300},
        {"prefecture": "tokyo", "area": "A1311", "station": "R1157"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "1157"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1234567"},
        {"prefecture": "tokyo", "town": "C36655"},
        {"prefecture": "tokyo", "area": "A1311", "city": "C13114"},
        {"prefecture": "tokyo", "city": "13114"},
        {"prefecture": "tokyo", "city": "C13114", "town": "C"},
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


def test_city_and_town_codes_are_in_the_path_but_not_the_area_tree() -> None:
    query = SearchQuery(prefecture=Prefecture.TOKYO, city="C13114", town="C36655")

    assert query.path_codes() == ("C13114", "C36655")
    assert query.location_codes() == ()


@pytest.mark.parametrize(
    "fields",
    [
        {"prefecture": "tokyo", "name": "上野駅"},
        {"prefecture": "tokyo", "name": "府中町", "kind": "sub_area"},
        {"prefecture": "tokyo", "area": "A1311", "sub_area": "A131101", "station": "R1157"},
        {"prefecture": "tokyo", "city": "C13114", "town": "C36655"},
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
        ({"prefecture": "tokyo", "name": "中野区", "city": "C13114"}, "not both"),
        ({"prefecture": "tokyo", "area": "A1311", "kind": "area"}, "give a name with it"),
        ({"prefecture": "tokyo", "kind": "station"}, "give a name with it"),
        ({"prefecture": "tokyo", "name": "上野", "kind": "ward"}, "kind"),
        ({"prefecture": "tokyo", "town": "C36655"}, "a town needs a city"),
        ({"prefecture": "tokyo", "area": "A1311", "city": "C13114"}, "can't be combined"),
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


def test_city_and_town_are_the_deepest_levels() -> None:
    city = Location(prefecture=Prefecture.TOKYO, city=Place(code="C13114", name="中野区"))
    town = Location(
        prefecture=Prefecture.TOKYO,
        city=Place(code="C13114", name="中野区"),
        town=Place(code="C36655", name="本町"),
    )

    assert (city.kind, city.code, city.name) == (LocationKind.CITY, "C13114", "中野区")
    assert (town.kind, town.code, town.name) == (LocationKind.TOWN, "C36655", "本町")
    assert town.model_dump()["prefecture_name"] == "東京都"


def test_location_kinds_in_order() -> None:
    assert [kind.value for kind in LocationKind] == [
        "prefecture",
        "area",
        "sub_area",
        "city",
        "town",
        "station",
    ]


def test_800_m_is_a_radius_with_no_code_and_means_no_radius() -> None:
    station = {"area": "A1311", "sub_area": "A131101", "station": "R1157"}
    assert Radius.M800.code is None
    assert (
        SearchQuery.model_validate({"prefecture": "tokyo", **station, "radius": 800}).radius is None
    )
    # The default is accepted wherever a radius is not: it is the same as asking for none.
    assert SearchQuery.model_validate({"prefecture": "tokyo", "radius": 800}).radius is None


def test_every_other_radius_has_its_range_code() -> None:
    assert {radius.value: radius.code for radius in Radius} == {
        300: "SF",
        500: "SG",
        800: None,
        1000: "SB",
        3000: "SC",
        5000: "SD",
        10000: "SE",
    }


def test_budget_bands_are_numbered_from_1_to_16_in_order() -> None:
    assert [band.number for band in BudgetBand] == list(range(1, 17))
    assert [int(band) for band in BudgetBand][:8] == [
        1000,
        2000,
        3000,
        4000,
        5000,
        6000,
        8000,
        10000,
    ]
    assert BudgetBand.Y100000.number == 16
