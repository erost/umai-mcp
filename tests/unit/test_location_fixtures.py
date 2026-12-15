"""Snapshot tests on the synthetic location page fixtures (real structure, generated names)."""

from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from umai_mcp.tabelog.models import LocationKind, Page
from umai_mcp.tabelog.parsers.location_page import parse_location_page

FIXTURES = Path(__file__).parents[1] / "fixtures" / "html"
PATHS = {
    "prefecture": "/tokyo/",
    "area": "/tokyo/A1311/",
    "sub_area": "/tokyo/A1311/A131101/",
    "area_city": "/osaka/A2701/",
}


def fixture(name: str) -> Page:
    path = PATHS[name]
    html = (FIXTURES / f"location_{name}.html").read_text()
    return Page(path=path, url=f"https://tabelog.com{path}", html=html, fetched_via="direct")


@pytest.mark.parametrize("name", PATHS)
def test_snapshot(name: str, snapshot: SnapshotAssertion) -> None:
    assert parse_location_page(fixture(name)).model_dump(mode="json") == snapshot


def test_prefecture_lists_its_areas_only() -> None:
    result = parse_location_page(fixture("prefecture"))

    assert len(result.children) == 31
    assert {child.kind for child in result.children} == {LocationKind.AREA}
    assert all(child.code.startswith("A13") for child in result.children)


def test_sub_area_lists_its_stations() -> None:
    result = parse_location_page(fixture("sub_area"))

    assert result.location.kind is LocationKind.SUB_AREA
    assert [child.code for child in result.children][:2] == ["R1157", "R1937"]
    assert len(result.children) == 10
    assert all(child.name.endswith("駅") for child in result.children)


def test_city_area_holds_sub_areas_from_other_code_ranges() -> None:
    codes = [child.code for child in parse_location_page(fixture("area_city")).children]

    assert len(codes) == 27
    assert "A270202" in codes
    assert "A270402" in codes
