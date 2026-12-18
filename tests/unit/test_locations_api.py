"""The JSON location list readers, against synthetic answers (real codes, generated names)."""

import json
import re
from pathlib import Path
from typing import cast

import pytest

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.locations_api import (
    ListedLocation,
    list_request,
    read_areas,
    read_stations,
    read_sub_areas,
)
from umai_mcp.tabelog.models import LocationKind, Prefecture

FIXTURES: dict[str, object] = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "json" / "locations.json").read_text()
)
GENERATED = re.compile(r"^(エリア(\d+)・エリア\2東|地区(\d+)・地区\3北|テスト\d+駅)$")


def test_a_prefectures_areas() -> None:
    areas = read_areas("/list", FIXTURES["areas"])

    assert len(areas) == 31
    assert areas[10] == ListedLocation(
        kind=LocationKind.AREA, code="A1311", name="エリア11・エリア11東"
    )


def test_an_areas_sub_areas() -> None:
    sub_areas = read_sub_areas("/list", FIXTURES["sub_areas"])

    assert [s.code for s in sub_areas] == [f"A1311{n:02d}" for n in range(1, 7)]
    assert {s.kind for s in sub_areas} == {LocationKind.SUB_AREA}


def test_a_city_areas_sub_areas_keep_their_codes() -> None:
    codes = [s.code for s in read_sub_areas("/list", FIXTURES["city_sub_areas"])]

    assert "A270202" in codes


def test_station_codes_get_their_r() -> None:
    stations = read_stations("/list", FIXTURES["stations"])

    assert stations[0] == ListedLocation(kind=LocationKind.STATION, code="R1157", name="テスト1駅")
    assert all(s.code.startswith("R") for s in stations)


def test_an_empty_list() -> None:
    assert read_sub_areas("/list", FIXTURES["empty"]) == ()


def test_names_are_normalised() -> None:
    data = {"area2List": [{"name": "上野・御徒町　湯島", "code": "A131101"}]}

    assert read_sub_areas("/list", data)[0].name == "上野・御徒町 湯島"


@pytest.mark.parametrize(
    ("reader", "data"),
    [
        (read_areas, {"area1List": [{"name": "x", "code": "A131101"}]}),  # a sub-area code
        (read_areas, {"areaList": []}),  # wrong key
        (read_areas, []),
        (read_sub_areas, {"area2List": [{"name": "", "code": "A131101"}]}),
        (read_sub_areas, {"area2List": [{"code": "A131101"}]}),
        (read_stations, {"stationList": [{"name": "x駅", "code": "1157"}]}),  # a string
        (read_stations, {"stationList": [{"name": "x駅", "code": 0}]}),
        (read_stations, {"stationList": None}),
    ],
)
def test_a_wrong_shape_is_a_parse_error(reader: object, data: object) -> None:
    assert callable(reader)
    with pytest.raises(ParseError, match="unexpected location list") as caught:
        reader("/web-api/v1/x", data)

    assert caught.value.path == "/web-api/v1/x"


@pytest.mark.parametrize(
    ("parent", "path", "reader"),
    [
        (None, "/web-api/v1/area1-list?prefectureId=13", read_areas),
        ("A1311", "/web-api/v1/area2-list?area1Code=A1311", read_sub_areas),
        ("A131101", "/web-api/v1/station-list?area2Code=A131101", read_stations),
    ],
)
def test_list_request(parent: str | None, path: str, reader: object) -> None:
    assert list_request(Prefecture.TOKYO, parent) == (path, reader)


def test_list_request_by_prefecture_id() -> None:
    request = list_request(Prefecture.HOKKAIDO, None)

    assert request is not None
    assert request[0].endswith("prefectureId=1")


def test_a_station_has_no_list() -> None:
    assert list_request(Prefecture.TOKYO, "R1157") is None


def test_no_fixture_holds_a_real_answer() -> None:
    raw = cast("dict[str, dict[str, object]]", FIXTURES)
    lists = [
        cast("list[dict[str, object]]", v)
        for a in raw.values()
        for v in a.values()
        if isinstance(v, list)
    ]
    names = [str(entry["name"]) for entries in lists for entry in entries]

    assert names
    assert all(GENERATED.match(name) for name in names), names
