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
    """The 47 prefectures, as Tabelog's path slugs, in prefecture-code order (01-47)."""

    HOKKAIDO = "hokkaido"
    AOMORI = "aomori"
    IWATE = "iwate"
    MIYAGI = "miyagi"
    AKITA = "akita"
    YAMAGATA = "yamagata"
    FUKUSHIMA = "fukushima"
    IBARAKI = "ibaraki"
    TOCHIGI = "tochigi"
    GUNMA = "gunma"
    SAITAMA = "saitama"
    CHIBA = "chiba"
    TOKYO = "tokyo"
    KANAGAWA = "kanagawa"
    NIIGATA = "niigata"
    TOYAMA = "toyama"
    ISHIKAWA = "ishikawa"
    FUKUI = "fukui"
    YAMANASHI = "yamanashi"
    NAGANO = "nagano"
    GIFU = "gifu"
    SHIZUOKA = "shizuoka"
    AICHI = "aichi"
    MIE = "mie"
    SHIGA = "shiga"
    KYOTO = "kyoto"
    OSAKA = "osaka"
    HYOGO = "hyogo"
    NARA = "nara"
    WAKAYAMA = "wakayama"
    TOTTORI = "tottori"
    SHIMANE = "shimane"
    OKAYAMA = "okayama"
    HIROSHIMA = "hiroshima"
    YAMAGUCHI = "yamaguchi"
    TOKUSHIMA = "tokushima"
    KAGAWA = "kagawa"
    EHIME = "ehime"
    KOCHI = "kochi"
    FUKUOKA = "fukuoka"
    SAGA = "saga"
    NAGASAKI = "nagasaki"
    KUMAMOTO = "kumamoto"
    OITA = "oita"
    MIYAZAKI = "miyazaki"
    KAGOSHIMA = "kagoshima"
    OKINAWA = "okinawa"

    @property
    def code(self) -> str:
        """The two-digit prefecture code that starts its area codes (`tokyo` -> `13`)."""
        return _PREFECTURE_CODES[self]


_PREFECTURE_CODES = {prefecture: f"{i:02d}" for i, prefecture in enumerate(Prefecture, start=1)}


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
