"""Pydantic domain models for Tabelog data (restaurants, reviews, ...)."""

from enum import IntEnum, StrEnum
from typing import Annotated, Literal, Protocol, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    computed_field,
    field_validator,
    model_validator,
)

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


class Radius(IntEnum):
    """How far around a station a search looks, in metres: the distances a client may ask for.

    800 m is the site's default and has no code to send: its own links and forms leave
    `LstRange` empty, and a code it doesn't know (`SA`, `SH`) is ignored and gives the same
    page (checked 2026-12-23). So `M800` is accepted but sent as nothing, and a `SearchQuery`
    holds `None` for it, exactly as if no radius had been given.
    """

    M300 = 300
    M500 = 500
    M800 = 800
    M1000 = 1000
    M3000 = 3000
    M5000 = 5000
    M10000 = 10000

    @property
    def code(self) -> str | None:
        """The `LstRange` value tabelog.com's own links send for this distance; none for 800."""
        return RADIUS_CODES.get(self)


RADIUS_CODES: dict[Radius, str] = {
    Radius.M300: "SF",
    Radius.M500: "SG",
    Radius.M1000: "SB",
    Radius.M3000: "SC",
    Radius.M5000: "SD",
    Radius.M10000: "SE",
}


class Meal(StrEnum):
    """Which meal a search is about; none means the site's general lists (dinner budgets)."""

    LUNCH = "lunch"


class BudgetBand(IntEnum):
    """A budget in yen: one of the 16 bands tabelog.com's budget lists offer."""

    Y1000 = 1000
    Y2000 = 2000
    Y3000 = 3000
    Y4000 = 4000
    Y5000 = 5000
    Y6000 = 6000
    Y8000 = 8000
    Y10000 = 10000
    Y15000 = 15000
    Y20000 = 20000
    Y30000 = 30000
    Y40000 = 40000
    Y50000 = 50000
    Y60000 = 60000
    Y80000 = 80000
    Y100000 = 100000

    @property
    def number(self) -> int:
        """The `LstCos` / `LstCosT` value for this band: 1 for the lowest to 16 for the highest."""
        return [*BudgetBand].index(self) + 1


class FieldsError(ValueError):
    """A rule over several fields, naming the ones at fault (read by `search._faulty`)."""

    def __init__(self, message: str, fields: tuple[str, ...]) -> None:
        """Keep the message and the names of the fields at fault."""
        super().__init__(message)
        self.fields = fields


type AreaCode = Annotated[str, StringConstraints(pattern=r"^A\d{4}$")]
type SubAreaCode = Annotated[str, StringConstraints(pattern=r"^A\d{6}$")]
type StationCode = Annotated[str, StringConstraints(pattern=r"^R\d{1,6}$")]
type CityCode = Annotated[str, StringConstraints(pattern=r"^C\d{1,6}$")]
"""`C` + digits, e.g. `C13114` (中野区): a city or ward."""
type TownCode = Annotated[str, StringConstraints(pattern=r"^C\d{1,6}$")]
"""`C` + digits, e.g. `C36655` (本町 in 中野区): a town, always under its city."""


class SearchStatus(StrEnum):
    """Whether a search applied every criterion it was asked for."""

    COMPLETE = "complete"
    PARTIAL = "partial"


class SearchCriteria(BaseModel):
    """The genre, sort, radius, meal and budget a search asked for, or a fetched page reflects."""

    model_config = ConfigDict(frozen=True)

    genre: Genre | None = None
    sort: Sort = Sort.STANDARD
    radius: Radius | None = None
    """Around a station; `None` is the site's default of 800 m (see `Radius`)."""
    meal: Meal | None = None
    budget_min: BudgetBand | None = None
    budget_max: BudgetBand | None = None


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
    """The kinds of places on tabelog.com.

    Two trees under each prefecture: area > sub-area > station, and city > town.
    """

    PREFECTURE = "prefecture"
    AREA = "area"
    SUB_AREA = "sub_area"
    CITY = "city"
    TOWN = "town"
    STATION = "station"


class Alternative(BaseModel):
    """A place a name could mean, as tabelog.com spells it, for the user to choose."""

    model_config = ConfigDict(frozen=True)

    name: str
    """tabelog.com's spelling, qualifier included, e.g. `本町(東京都 中野区)`."""
    kind: LocationKind


class _LocationCodes(Protocol):
    """The location codes of a query or a tool's input."""

    @property
    def prefecture(self) -> Prefecture: ...
    @property
    def area(self) -> str | None: ...
    @property
    def sub_area(self) -> str | None: ...
    @property
    def station(self) -> str | None: ...
    @property
    def city(self) -> str | None: ...
    @property
    def town(self) -> str | None: ...


def _check_location_codes(codes: _LocationCodes) -> None:
    """Raise `ValueError` unless the codes form a path the site could serve."""
    prefecture, area, sub_area = codes.prefecture, codes.area, codes.sub_area
    station, city, town = codes.station, codes.city, codes.town
    if city is not None and area is not None:
        msg = "a city or town can't be combined with area, sub-area or station codes"
        raise ValueError(msg)
    if town is not None and city is None:
        msg = "a town needs a city"
        raise ValueError(msg)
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
    city: CityCode | None = None
    """A city or ward, e.g. `C13114`; never with area codes."""
    town: TownCode | None = None
    """A town under `city`, e.g. `C36655`."""
    genre: Genre | None = None
    sort: Sort = Sort.STANDARD
    page: int = Field(default=1, ge=1)
    """Which page of results: 20 restaurants each."""
    radius: Radius | None = None
    """Around a station only. `None` is the site's default of 800 m, and so is `Radius.M800`."""
    meal: Meal | None = None
    budget_min: BudgetBand | None = None
    """The lower budget; for the dinner budget, or the lunch budget when `meal` is lunch."""
    budget_max: BudgetBand | None = None

    @model_validator(mode="after")
    def _codes_match_the_prefecture(self) -> Self:
        _check_location_codes(self)
        return self

    @model_validator(mode="after")
    def _budget_runs_upwards(self) -> Self:
        low, high = self.budget_min, self.budget_max
        if low is not None and high is not None and low > high:
            msg = "budget_min is above budget_max"
            raise FieldsError(msg, ("budget_min", "budget_max"))
        return self

    @field_validator("radius")
    @classmethod
    def _radius_needs_a_station(cls, radius: Radius | None, info: ValidationInfo) -> Radius | None:
        if radius is Radius.M800:
            return None  # the default sends nothing: the same query as no radius
        if radius is not None and info.data.get("station") is None:
            msg = "a radius is around a station"
            raise ValueError(msg)
        return radius

    def path_codes(self) -> tuple[str, ...]:
        """Return every location code of the path below the prefecture, from the top down."""
        codes = (self.area, self.sub_area, self.station, self.city, self.town)
        return tuple(code for code in codes if code is not None)

    def location_codes(self) -> tuple[tuple[LocationKind, str], ...]:
        """Return the requested area-tree codes, from the top down.

        Cities and towns are left out: the catalogue keeps only the area tree.
        """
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
    """A Japanese place name, e.g. `上野駅`, resolved exactly through tabelog.com's suggestions."""
    kind: LocationKind | None = None
    """Only this kind of place, with `name`: a filter, never a completion."""
    area: AreaCode | None = None
    sub_area: SubAreaCode | None = None
    station: StationCode | None = None
    city: CityCode | None = None
    town: TownCode | None = None

    @model_validator(mode="after")
    def _name_or_codes(self) -> Self:
        codes = (self.area, self.sub_area, self.station, self.city, self.town)
        if self.name is not None and any(code is not None for code in codes):
            msg = "give a location name or location codes, not both"
            raise ValueError(msg)
        if self.kind is not None and self.name is None:
            msg = "a kind narrows a location name: give a name with it"
            raise ValueError(msg)
        _check_location_codes(self)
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
    city: Place | None = None
    """A city or ward; a location has a city or area levels, never both."""
    town: Place | None = None

    def _deepest(self) -> tuple[LocationKind, Place | None]:
        levels = (
            (LocationKind.STATION, self.station),
            (LocationKind.SUB_AREA, self.sub_area),
            (LocationKind.AREA, self.area),
            (LocationKind.TOWN, self.town),
            (LocationKind.CITY, self.city),
        )
        for kind, place in levels:
            if place is not None:
                return kind, place
        return LocationKind.PREFECTURE, None

    @computed_field
    @property
    def kind(self) -> LocationKind:
        """The deepest level present."""
        return self._deepest()[0]

    @computed_field
    @property
    def code(self) -> str:
        """The deepest level's code, or the prefecture slug."""
        place = self._deepest()[1]
        return self.prefecture.value if place is None else place.code

    @computed_field
    @property
    def name(self) -> str | None:
        """The deepest level's Japanese name."""
        place = self._deepest()[1]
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


class RestaurantDetails(BaseModel):
    """What a restaurant's 店舗情報 table shows, as the page's text. Absent values are `None`."""

    model_config = ConfigDict(frozen=True)

    address: str | None = None
    opening_hours: str | None = None
    """Kept as shown, with its line breaks: not split into days."""
    closed_days: str | None = None
    budget: str | None = None
    phone: str | None = None
    reservations: str | None = None
    access: str | None = None
    seats: str | None = None
    private_rooms: str | None = None
    smoking: str | None = None
    payment_methods: str | None = None
    service_charge: str | None = None
    parking: str | None = None
    website: str | None = None
    opened: str | None = None


class RestaurantPage(BaseModel):
    """A restaurant page as read: its name, and its details."""

    model_config = ConfigDict(frozen=True)

    name: str
    details: RestaurantDetails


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


class PointSort(StrEnum):
    """Result order of a search around a point: the two the map's endpoint is known to apply."""

    STANDARD = "standard"
    """The site's default order, its `trend`."""
    RANKING = "ranking"


class PointCategory(StrEnum):
    """The coarse categories of the site's map search (`cat0`), each with its code."""

    RESTAURANT = "restaurant"
    RAMEN = "ramen"
    CAFE_SWEETS = "cafe_sweets"
    BAR = "bar"
    RYOKAN = "ryokan"
    OTHER = "other"

    @property
    def code(self) -> str:
        """The `cat0` value: `RC`, `MC`, `SC`, `BC`, `YC` or `ZZ`."""
        return POINT_CATEGORY_CODES[self]


POINT_CATEGORY_CODES = {
    PointCategory.RESTAURANT: "RC",
    PointCategory.RAMEN: "MC",
    PointCategory.CAFE_SWEETS: "SC",
    PointCategory.BAR: "BC",
    PointCategory.RYOKAN: "YC",
    PointCategory.OTHER: "ZZ",
}
"""The map form's own category codes (checked 2026-12-25)."""


class CrawlProgress(BaseModel):
    """How far the genre crawl has got: lists stored, of the lists known so far."""

    model_config = ConfigDict(frozen=True)

    lists_stored: int
    lists_known: int
    """The lists the stored ones lead to; it grows as the crawl goes down the tree."""


class GenreAlternative(BaseModel):
    """A genre a name could mean, for the model to choose: the name and what it is under."""

    model_config = ConfigDict(frozen=True)

    name: str
    parent: str
    """The genre above it, or the broad category (`restaurant`, `ramen`, ...) for a first level."""


class GenreEntry(BaseModel):
    """One genre of the tree, as `list_genres` shows it: a name and its parent, no codes."""

    model_config = ConfigDict(frozen=True)

    name: str
    parent: str


class GenreList(BaseModel):
    """The genres learnt so far, and whether the tree is whole."""

    model_config = ConfigDict(frozen=True)

    genres: tuple[GenreEntry, ...]
    complete: bool
    progress: CrawlProgress


class GenreRef(BaseModel):
    """A genre resolved to what the map search needs."""

    model_config = ConfigDict(frozen=True)

    name: str
    codes: tuple[str, ...]
    """The codes from the broad category down to the genre: `cat0`, then `cat1` ..."""
    category: PointCategory
    stale: bool
    """Whether a list it came from is older than the maximum age."""


class MapMarker(BaseModel):
    """One restaurant of the map's answer: its summary and where it is."""

    model_config = ConfigDict(frozen=True)

    summary: RestaurantSummary
    latitude: float
    longitude: float


class MapAnswer(BaseModel):
    """The map's answer for one box and page: the total of the box and its markers in order."""

    model_config = ConfigDict(frozen=True)

    path: str
    """The map path that was fetched: the snapped box, never the point searched."""
    total: int
    """How many restaurants the box holds in all, across every page."""
    markers: tuple[MapMarker, ...]


class NearbyRestaurant(RestaurantSummary):
    """A restaurant of a search around a point: its summary and its distance from the point."""

    distance_m: int
    """Metres from the point searched, to the restaurant."""


class PointSearchOutcome(BaseModel):
    """A search around a point: the box's total and one page of its restaurants."""

    model_config = ConfigDict(frozen=True)

    total: int
    """How many restaurants the area holds in all. The area is the box, which can reach
    beyond the distance asked for."""
    restaurants: tuple[NearbyRestaurant, ...]
    """The restaurants on the requested page, in the site's order."""
    page: int
    last_page: int
    """The highest page a search with these criteria can ask for."""
    note: str | None = None
    """Something the model should tell the user about this answer, e.g. a refresh in progress."""
