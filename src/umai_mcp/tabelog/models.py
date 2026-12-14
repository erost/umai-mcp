"""Pydantic domain models for Tabelog data (restaurants, reviews, ...)."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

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
    """`direct` from tabelog.com, or `solver` through FlareSolverr."""


class Prefecture(StrEnum):
    """The 47 prefectures, as Tabelog's path slugs, each with its two-digit prefecture code.

    The code starts the prefecture's area codes (`tokyo` -> `13`, `A1301`). Codes are
    written out, not derived from member order, so reordering members changes nothing.
    """

    code: str

    def __new__(cls, slug: str, code: str) -> Self:
        """Make a member whose value is the slug and which carries its code."""
        member = str.__new__(cls, slug)
        member._value_ = slug
        member.code = code
        return member

    HOKKAIDO = "hokkaido", "01"
    AOMORI = "aomori", "02"
    IWATE = "iwate", "03"
    MIYAGI = "miyagi", "04"
    AKITA = "akita", "05"
    YAMAGATA = "yamagata", "06"
    FUKUSHIMA = "fukushima", "07"
    IBARAKI = "ibaraki", "08"
    TOCHIGI = "tochigi", "09"
    GUNMA = "gunma", "10"
    SAITAMA = "saitama", "11"
    CHIBA = "chiba", "12"
    TOKYO = "tokyo", "13"
    KANAGAWA = "kanagawa", "14"
    NIIGATA = "niigata", "15"
    TOYAMA = "toyama", "16"
    ISHIKAWA = "ishikawa", "17"
    FUKUI = "fukui", "18"
    YAMANASHI = "yamanashi", "19"
    NAGANO = "nagano", "20"
    GIFU = "gifu", "21"
    SHIZUOKA = "shizuoka", "22"
    AICHI = "aichi", "23"
    MIE = "mie", "24"
    SHIGA = "shiga", "25"
    KYOTO = "kyoto", "26"
    OSAKA = "osaka", "27"
    HYOGO = "hyogo", "28"
    NARA = "nara", "29"
    WAKAYAMA = "wakayama", "30"
    TOTTORI = "tottori", "31"
    SHIMANE = "shimane", "32"
    OKAYAMA = "okayama", "33"
    HIROSHIMA = "hiroshima", "34"
    YAMAGUCHI = "yamaguchi", "35"
    TOKUSHIMA = "tokushima", "36"
    KAGAWA = "kagawa", "37"
    EHIME = "ehime", "38"
    KOCHI = "kochi", "39"
    FUKUOKA = "fukuoka", "40"
    SAGA = "saga", "41"
    NAGASAKI = "nagasaki", "42"
    KUMAMOTO = "kumamoto", "43"
    OITA = "oita", "44"
    MIYAZAKI = "miyazaki", "45"
    KAGOSHIMA = "kagoshima", "46"
    OKINAWA = "okinawa", "47"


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


class SearchQuery(BaseModel):
    """A restaurant search: where, what and in which order (design D2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prefecture: Prefecture
    area: AreaCode | None = None
    """`A` + 4 digits, e.g. `A1302`; the first two digits are the prefecture code."""
    sub_area: SubAreaCode | None = None
    """`A` + 6 digits, e.g. `A130204`. Not always prefixed by its area (`A2701/A270202`)."""
    genre: Genre | None = None
    sort: Sort = Sort.STANDARD

    @model_validator(mode="after")
    def _codes_match_the_prefecture(self) -> Self:
        if self.sub_area is not None and self.area is None:
            msg = "a sub-area needs an area"
            raise ValueError(msg)
        if self.area is not None and self.area[1:3] != self.prefecture.code:
            msg = f"area {self.area} is not in {self.prefecture} ({self.prefecture.code})"
            raise ValueError(msg)
        if (
            self.area is not None
            and self.sub_area is not None
            and self.sub_area[1:3] != self.area[1:3]
        ):
            msg = f"sub-area {self.sub_area} is not in the prefecture of area {self.area}"
            raise ValueError(msg)
        return self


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
