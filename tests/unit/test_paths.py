"""Location paths: links, breadcrumbs and redirects read back into codes."""

import pytest

from umai_mcp.tabelog.models import LocationKind, Place, Prefecture
from umai_mcp.tabelog.paths import kind_of, location_from_codes, parse_location_href

SITE = "https://tabelog.com"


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
        ("/tokio/A1311/", None),
        ("/tokyo/C13114/rstLst/", None),  # cities only when asked for
    ],
)
def test_parse_location_href(
    href: str, expected: tuple[Prefecture, tuple[str, ...]] | None
) -> None:
    assert parse_location_href(href) == expected


def test_city_and_town_links() -> None:
    assert parse_location_href(f"{SITE}/tokyo/C13114/C36655/", cities=True) == (
        Prefecture.TOKYO,
        ("C13114", "C36655"),
    )


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("A1311", LocationKind.AREA),
        ("A131101", LocationKind.SUB_AREA),
        ("R1157", LocationKind.STATION),
    ],
)
def test_kind_of(code: str, kind: LocationKind) -> None:
    assert kind_of(code) is kind


def test_location_from_codes() -> None:
    location = location_from_codes(Prefecture.TOKYO, ("C13114", "C36655"), {"C36655": "本町"})

    assert location.city == Place(code="C13114", name=None)
    assert location.town == Place(code="C36655", name="本町")
    assert location.kind is LocationKind.TOWN
