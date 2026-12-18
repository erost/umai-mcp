"""tabelog.com's JSON location lists: which list a level needs, and what it says.

Pure: no I/O. `LocationCatalogue` fetches the lists through `TabelogClient.fetch_json`
(`location-apis` design D1). Three lists, checked 2026-12-16:

- `area1-list?prefectureId=13` -> `{"area1List": [{"name", "code": "A1301"}, …]}`
- `area2-list?area1Code=A1311` -> `{"area2List": [{"name", "code": "A131101"}, …]}`
- `station-list?area2Code=A131101` -> `{"stationList": [{"name", "code": 1157}, …]}`

An unknown code gets an empty list, not an error.
"""

from collections.abc import Callable
from typing import Annotated
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from umai_mcp.tabelog.errors import ParseError
from umai_mcp.tabelog.models import LocationKind, Prefecture
from umai_mcp.tabelog.paths import kind_of
from umai_mcp.tabelog.text import normalize_text

AREAS_PATH = "/web-api/v1/area1-list"
SUB_AREAS_PATH = "/web-api/v1/area2-list"
STATIONS_PATH = "/web-api/v1/station-list"

type _Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ListedLocation(BaseModel):
    """A location as its parent's list gives it."""

    model_config = ConfigDict(frozen=True)

    kind: LocationKind
    code: str
    name: str
    """NFKC-normalised Japanese name."""


class _Area(BaseModel):
    name: _Name
    code: Annotated[str, StringConstraints(pattern=r"^A\d{4}$")]


class _SubArea(BaseModel):
    name: _Name
    code: Annotated[str, StringConstraints(pattern=r"^A\d{6}$")]


class _Station(BaseModel):
    name: _Name
    code: Annotated[int, Field(strict=True, gt=0)]


class _Areas(BaseModel):
    entries: list[_Area] = Field(alias="area1List")


class _SubAreas(BaseModel):
    entries: list[_SubArea] = Field(alias="area2List")


class _Stations(BaseModel):
    entries: list[_Station] = Field(alias="stationList")


type Reader = Callable[[str, object], tuple[ListedLocation, ...]]


def list_request(prefecture: Prefecture, parent: str | None) -> tuple[str, Reader] | None:
    """Return the list path for the children of `parent`, and the reader for its answer.

    `None` (the prefecture) lists areas, an area its sub-areas, a sub-area its
    stations. A station has no children: `None`, and nothing to fetch.
    """
    if parent is None:
        return f"{AREAS_PATH}?{urlencode({'prefectureId': int(prefecture.code)})}", read_areas
    match kind_of(parent):
        case LocationKind.AREA:
            return f"{SUB_AREAS_PATH}?{urlencode({'area1Code': parent})}", read_sub_areas
        case LocationKind.SUB_AREA:
            return f"{STATIONS_PATH}?{urlencode({'area2Code': parent})}", read_stations
        case _:
            return None


def read_areas(path: str, data: object) -> tuple[ListedLocation, ...]:
    """Read a prefecture's areas from an `area1-list` answer."""
    entries = _validate(_Areas, path, data).entries
    return tuple(_listed(LocationKind.AREA, e.code, e.name) for e in entries)


def read_sub_areas(path: str, data: object) -> tuple[ListedLocation, ...]:
    """Read an area's sub-areas from an `area2-list` answer."""
    entries = _validate(_SubAreas, path, data).entries
    return tuple(_listed(LocationKind.SUB_AREA, e.code, e.name) for e in entries)


def read_stations(path: str, data: object) -> tuple[ListedLocation, ...]:
    """Read a sub-area's stations from a `station-list` answer; codes get their `R`."""
    entries = _validate(_Stations, path, data).entries
    return tuple(_listed(LocationKind.STATION, f"R{e.code}", e.name) for e in entries)


def _validate[T: BaseModel](model: type[T], path: str, data: object) -> T:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        msg = f"unexpected location list ({where}: {first['msg']})"
        raise ParseError(path, msg) from error


def _listed(kind: LocationKind, code: str, name: str) -> ListedLocation:
    return ListedLocation(kind=kind, code=code, name=normalize_text(name))
