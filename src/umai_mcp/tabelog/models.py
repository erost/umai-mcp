"""Pydantic domain models for Tabelog data (restaurants, reviews, ...)."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, computed_field, model_validator

type FetchedVia = Literal["direct", "solver"]


class Page(BaseModel):
    """A fetched tabelog.com page, the input of every parser."""

    model_config = ConfigDict(frozen=True)

    path: str
    """The requested path, e.g. `/tokyo/A1301/A130101/13002251/`."""

    url: str
    """The final URL after redirects."""

    html: str
    fetched_via: FetchedVia
    """`direct` from tabelog.com, or `solver` through the solver."""


class Prefecture(StrEnum):
    """The 47 prefectures, as Tabelog's path slugs, each with its code and Japanese name.

    The code starts the prefecture's area codes (`tokyo` -> `13`, `A1301`). Codes are
    written out, not derived from member order, so reordering members changes nothing.
    The Japanese name (`東京都`) is the official one, which is also how tabelog.com
    names the prefecture. Prefectures are the only locations that ship with the
    server; everything below them is learnt at runtime (`add-location-catalogue` D1).
    """

    code: str
    ja_name: str

    def __new__(cls, slug: str, code: str, ja_name: str) -> Self:
        """Make a member whose value is the slug and which carries its code and name."""
        member = str.__new__(cls, slug)
        member._value_ = slug
        member.code = code
        member.ja_name = ja_name
        return member

    HOKKAIDO = "hokkaido", "01", "北海道"
    AOMORI = "aomori", "02", "青森県"
    IWATE = "iwate", "03", "岩手県"
    MIYAGI = "miyagi", "04", "宮城県"
    AKITA = "akita", "05", "秋田県"
    YAMAGATA = "yamagata", "06", "山形県"
    FUKUSHIMA = "fukushima", "07", "福島県"
    IBARAKI = "ibaraki", "08", "茨城県"
    TOCHIGI = "tochigi", "09", "栃木県"
    GUNMA = "gunma", "10", "群馬県"
    SAITAMA = "saitama", "11", "埼玉県"
    CHIBA = "chiba", "12", "千葉県"
    TOKYO = "tokyo", "13", "東京都"
    KANAGAWA = "kanagawa", "14", "神奈川県"
    NIIGATA = "niigata", "15", "新潟県"
    TOYAMA = "toyama", "16", "富山県"
    ISHIKAWA = "ishikawa", "17", "石川県"
    FUKUI = "fukui", "18", "福井県"
    YAMANASHI = "yamanashi", "19", "山梨県"
    NAGANO = "nagano", "20", "長野県"
    GIFU = "gifu", "21", "岐阜県"
    SHIZUOKA = "shizuoka", "22", "静岡県"
    AICHI = "aichi", "23", "愛知県"
    MIE = "mie", "24", "三重県"
    SHIGA = "shiga", "25", "滋賀県"
    KYOTO = "kyoto", "26", "京都府"
    OSAKA = "osaka", "27", "大阪府"
    HYOGO = "hyogo", "28", "兵庫県"
    NARA = "nara", "29", "奈良県"
    WAKAYAMA = "wakayama", "30", "和歌山県"
    TOTTORI = "tottori", "31", "鳥取県"
    SHIMANE = "shimane", "32", "島根県"
    OKAYAMA = "okayama", "33", "岡山県"
    HIROSHIMA = "hiroshima", "34", "広島県"
    YAMAGUCHI = "yamaguchi", "35", "山口県"
    TOKUSHIMA = "tokushima", "36", "徳島県"
    KAGAWA = "kagawa", "37", "香川県"
    EHIME = "ehime", "38", "愛媛県"
    KOCHI = "kochi", "39", "高知県"
    FUKUOKA = "fukuoka", "40", "福岡県"
    SAGA = "saga", "41", "佐賀県"
    NAGASAKI = "nagasaki", "42", "長崎県"
    KUMAMOTO = "kumamoto", "43", "熊本県"
    OITA = "oita", "44", "大分県"
    MIYAZAKI = "miyazaki", "45", "宮崎県"
    KAGOSHIMA = "kagoshima", "46", "鹿児島県"
    OKINAWA = "okinawa", "47", "沖縄県"


class Genre(StrEnum):
    """Genre slugs seen on tabelog.com list pages (2026-12-08); the prototype's reduced set."""

    WASHOKU = "washoku"
    JAPANESE = "japanese"
    SUSHI = "sushi"
    SEAFOOD = "seafood"
    SOBA = "soba"
    UDON = "udon"
    UNAGI = "unagi"
    TEMPURA = "tempura"
    TONKATSU = "tonkatsu"
    KUSHIAGE = "kushiage"
    YAKITORI = "yakitori"
    OKONOMIYAKI = "okonomiyaki"
    MONJYA = "monjya"
    TEISHOKU = "teishoku"
    YOSHOKU = "yoshoku"
    HAMBURGERSTEAK = "hamburgersteak"
    FRENCH = "french"
    ITALIAN = "italian"
    PASTA = "pasta"
    PIZZA = "pizza"
    BISTRO = "bistro"
    SPAIN = "spain"
    STEAK = "steak"
    HAMBURGER = "hamburger"
    CHINESE = "chinese"
    GYOUZA = "gyouza"
    KOREA = "korea"
    THAI = "thai"
    RAMEN = "ramen"
    CURRY = "curry"
    NABE = "nabe"
    MOTSU = "motsu"
    SYABUSYABU = "syabusyabu"
    OKINAWAFOOD = "okinawafood"
    YAKINIKU = "yakiniku"
    HORUMON = "horumon"
    IZAKAYA = "izakaya"
    BAR = "bar"
    RYOKAN = "ryokan"
    VIKING = "viking"
    CAFE = "cafe"
    KISSATEN = "kissaten"
    PAN = "pan"
    SWEETS = "sweets"
    CAKE = "cake"
    TAPIOCA = "tapioca"


class Sort(StrEnum):
    """Result order of a search."""

    STANDARD = "standard"
    """The site's default order."""
    RANKING = "ranking"
    REVIEW_COUNT = "review_count"
    NEW_OPEN = "new_open"


type AreaCode = Annotated[str, StringConstraints(pattern=r"^A\d{4}$")]
type SubAreaCode = Annotated[str, StringConstraints(pattern=r"^A\d{6}$")]
type StationCode = Annotated[str, StringConstraints(pattern=r"^R\d{1,6}$")]


class SearchStatus(StrEnum):
    """Whether a search applied every criterion it was asked for."""

    COMPLETE = "complete"
    PARTIAL = "partial"


class SearchCriteria(BaseModel):
    """The genre and sort order a search asked for, or a fetched page reflects."""

    model_config = ConfigDict(frozen=True)

    genre: Genre | None = None
    sort: Sort = Sort.STANDARD


class CriteriaComparison(BaseModel):
    """The criteria a search asked for, next to those its results reflect."""

    model_config = ConfigDict(frozen=True)

    requested: SearchCriteria
    applied: SearchCriteria

    @property
    def status(self) -> SearchStatus:
        """`complete` when every requested criterion was applied, `partial` otherwise."""
        return SearchStatus.COMPLETE if self.applied == self.requested else SearchStatus.PARTIAL


class LocationKind(StrEnum):
    """The levels of tabelog.com's location tree, from the top."""

    PREFECTURE = "prefecture"
    AREA = "area"
    SUB_AREA = "sub_area"
    STATION = "station"


def _check_location_codes(
    prefecture: Prefecture, area: str | None, sub_area: str | None, station: str | None
) -> None:
    """Raise `ValueError` unless the codes form a path the site could serve."""
    if sub_area is not None and area is None:
        msg = "a sub-area needs an area"
        raise ValueError(msg)
    if station is not None and sub_area is None:
        msg = "a station needs a sub-area"
        raise ValueError(msg)
    if area is not None and area[1:3] != prefecture.code:
        msg = f"area {area} is not in {prefecture} ({prefecture.code})"
        raise ValueError(msg)
    if area is not None and sub_area is not None and sub_area[1:3] != area[1:3]:
        msg = f"sub-area {sub_area} is not in the prefecture of area {area}"
        raise ValueError(msg)


class SearchQuery(BaseModel):
    """A restaurant search: where, what and in which order (design D2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prefecture: Prefecture
    area: AreaCode | None = None
    """`A` + 4 digits, e.g. `A1302`; the first two digits are the prefecture code."""
    sub_area: SubAreaCode | None = None
    """`A` + 6 digits, e.g. `A130204`. Not always prefixed by its area (`A2701/A270202`)."""
    station: StationCode | None = None
    """`R` + digits, e.g. `R1157`: one nationwide series, unrelated to the area code."""
    genre: Genre | None = None
    sort: Sort = Sort.STANDARD

    @model_validator(mode="after")
    def _codes_match_the_prefecture(self) -> Self:
        _check_location_codes(self.prefecture, self.area, self.sub_area, self.station)
        return self

    def location_codes(self) -> tuple[tuple[LocationKind, str], ...]:
        """Return the requested codes below the prefecture, from the top down."""
        levels = (
            (LocationKind.AREA, self.area),
            (LocationKind.SUB_AREA, self.sub_area),
            (LocationKind.STATION, self.station),
        )
        return tuple((kind, code) for kind, code in levels if code is not None)


class LocationInput(BaseModel):
    """Where to search, as a tool gives it: a Japanese name or codes, never both."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prefecture: Prefecture
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None
    """A Japanese place name, e.g. `上野駅`, resolved with the location catalogue."""
    area: AreaCode | None = None
    sub_area: SubAreaCode | None = None
    station: StationCode | None = None

    @model_validator(mode="after")
    def _name_or_codes(self) -> Self:
        if self.name is not None and self.area is not None:
            msg = "give a location name or location codes, not both"
            raise ValueError(msg)
        _check_location_codes(self.prefecture, self.area, self.sub_area, self.station)
        return self


class Place(BaseModel):
    """One level of a location: its code and its Japanese name, when known."""

    model_config = ConfigDict(frozen=True)

    code: str
    name: str | None = None


class Location(BaseModel):
    """A location with its whole parent chain, e.g. 東京都 > 上野・浅草・日暮里 > … > 上野駅."""

    model_config = ConfigDict(frozen=True)

    prefecture: Prefecture
    area: Place | None = None
    sub_area: Place | None = None
    station: Place | None = None

    @computed_field
    @property
    def kind(self) -> LocationKind:
        """The deepest level present."""
        if self.station is not None:
            return LocationKind.STATION
        if self.sub_area is not None:
            return LocationKind.SUB_AREA
        if self.area is not None:
            return LocationKind.AREA
        return LocationKind.PREFECTURE

    @computed_field
    @property
    def code(self) -> str:
        """The deepest level's code, or the prefecture slug."""
        place = self.station or self.sub_area or self.area
        return self.prefecture.value if place is None else place.code

    @computed_field
    @property
    def name(self) -> str | None:
        """The deepest level's Japanese name."""
        place = self.station or self.sub_area or self.area
        return self.prefecture.ja_name if place is None else place.name

    @computed_field
    @property
    def prefecture_name(self) -> str:
        """The prefecture's Japanese name, e.g. `東京都`."""
        return self.prefecture.ja_name


class RestaurantSummary(BaseModel):
    """One restaurant as a search result page lists it. Absent values are `None`."""

    model_config = ConfigDict(frozen=True)

    id: str
    """Tabelog's restaurant id, e.g. `13156494`."""
    name: str
    url: str
    """The restaurant's page, e.g. `https://tabelog.com/tokyo/A1302/A130201/13156494/`."""
    rating: float | None
    review_count: int | None
    save_count: int | None
    dinner_budget: str | None
    """The site's budget band as text, e.g. `¥2,000~¥2,999`."""
    lunch_budget: str | None
    location: str | None
    """Nearest station and distance, e.g. `東京駅 109m`."""
    genres: tuple[str, ...]
    closed_days: str | None
    rank: int | None
    """Position on a ranking page; `None` in other sort orders."""
    awards: tuple[str, ...]
    """Badges such as `うどん EAST 百名店 2024 選出店`."""


class SearchResults(BaseModel):
    """The first page of a restaurant search."""

    model_config = ConfigDict(frozen=True)

    path: str
    """The list path that was fetched."""
    total: int
    """How many restaurants match in all, across every page."""
    restaurants: tuple[RestaurantSummary, ...]
    """The restaurants on this page, in page order, without promoted entries."""
    location: Location | None = None
    """The searched location as the page's breadcrumb names it; `None` without one."""
