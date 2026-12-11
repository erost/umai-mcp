# Design

## Context

See proposal.md (Why) for motivation and `specs/restaurant-search/spec.md` for the required behaviour.

Current state: `TabelogClient.fetch_page(path) -> Page` is the only way to get a page (path validation, pacing, cache, challenge handling). `tabelog/parsers/` is empty, and `models.py` has only `Page`. Errors are `TabelogError(path, message)` subclasses.

The URL anatomy below comes from pages fetched on 2026-12-08 through `fetch_page` in `solve` mode (compose, FlareSolverr v3.5.2), from a residential IP in Switzerland. Every list page was challenged and solved in about 20 s.

| Path | What came back |
|---|---|
| `/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1` (issue example) | 「東京・日本橋のうどん ランキング」, 「1～20件を表示／全98件」, 20 restaurants plus 1 promoted entry, `meta robots noindex,nofollow` |
| `/tokyo/A1302/rstLst/udon/` | Same 98 restaurants in the standard order. Canonical is the same path. |
| `/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt` | Same order as with `sort_mode=1` |
| `/tokyo/rstLst/` | 「全139753件」 (139,753 in total), canonical `/tokyo/` |
| `/tokyo/A1302/A130204/rstLst/pizza/?Srt=D&SrtT=rt&sort_mode=1` | 17 in total, all on one page |
| `/tokyo/A1302/rstLst/udon/?LstCos=1&LstCosT=2&RdoCosTp=1` | 28 in total: query-string filters work on path-built URLs |
| `/tokyo/A1302/A130203/rstLst/ryokan/`, `…/A130204/rstLst/tapioca/` | 「0件を表示／全0件」 (0 of 0) and a `.rstlist-notfound` block. The tapioca page still lists **10 suggested restaurants** with the same `.list-rst` markup, in the same container. |
| `/tokyo/A1302/rstLst/lunch/udon/` | 「東京・日本橋でランチに使えるうどん ランキング」, 「全91件」 (91 in total, against 98 without `lunch`) |
| `/tokyo/A1302/rstLst/lunch/` | 「東京・日本橋でランチに使えるお店 ランキング」, 「全2448件」 (2,448 in total) |
| `/<prefecture>/` for all 47 prefectures (2026-12-10, solver off) | All load directly, without a challenge. Every area link on each page starts with the same two digits, `01` (`hokkaido`) to `47` (`okinawa`) in the standard prefecture order |
| `/osaka/A2701/A270202/`, `/tokyo/A1311/A131101/R1157/` (2026-12-10, solver off) | Load directly. The canonical URL and breadcrumbs give the full hierarchy, e.g. 上野駅 (Ueno station) → 上野・御徒町・湯島 → 上野・浅草・日暮里 → 東京都 |
| `/osaka/A2702/`, `/osaka/A2702/A270202/`, `/tokyo/A1302/A131101/` (2026-12-10) | HTTP 404: the site checks that an area and sub-area belong together |
| `/tokyo/A1399/rstLst/udon/` (no such area) | HTTP 200 via the solver, title 「お探しのページが見つかりません [食べログ]」 ("page not found"), no list |

## URL anatomy (research result)

A restaurant list is `https://tabelog.com/<location>/rstLst/<filters…>/<genre>/<page>/?<query>`. Every segment after `rstLst/` is optional, and they come in this order.

### Path

| Segment | Form | Example | Meaning |
|---|---|---|---|
| prefecture | lowercase slug | `tokyo` | One of the 47 prefectures (see Location hierarchy). Without it (`/rstLst/udon/`) the search covers all of Japan (「全国」). |
| area | `A` + 4 digits | `A1302` | 「東京・日本橋」. The first two digits are the prefecture code (13 = Tokyo). |
| sub-area | `A` + 6 digits | `A130204` | 「人形町・小伝馬町」. Its first two digits are the prefecture code. It usually starts with its area code, but not always (see Location hierarchy). |
| station | `R` + digits | `/tokyo/A1311/A131101/R1157/` (上野駅, Ueno station), `R10651` (六本木, Roppongi), `R250` (麻生駅, Sapporo), `R10742` (県庁前駅, Naha) | A station inside the sub-area. One nationwide series of varying length, unrelated to the area code. |
| `rstLst` | literal | | Marks a restaurant list (`/rank/` and `/map/` are other views). |
| `lunch` | literal | `rstLst/lunch/udon/` | Meal mode, not a genre: only places usable for lunch (see below). Combines with `cond` filters and a genre. |
| condition | `cond` + `NN-NN-NN` | `cond14-00-00` | One filter per segment. Seen: `11-00-00` online booking, `61-00-00` seat-only booking, `14-00-00` open on Sunday, `05-00-00` all-you-can-drink, `20-00-00` cards accepted, `09-00-00` private hire, `19-00-00` parking, `10-00-00` children welcome, `10-01-00` pets, `10-04-00` takeout, `13-00-00` non-smoking, `13-00-01` smoking allowed, `04-00-0x` occasion (`00` large party, `02` alone, `04` family, `05` friends), `03-xx-00` space (`01` stylish, `02` zashiki, `04` sofa, `10` counter, `11` couple seats), `18-0x-00` drinks (`00` wine, `01` sake, `03` shochu), `00-00-00` coupons, `21-0x-00` points, `62-0x-00` course up to ¥x000, `63-0x-01` lunch budget band |
| genre | slug or code | `udon`, `RC0123`, `RC012302` | Slugs (46 seen, below) and category codes: `RC` restaurant, `RCnn` group, `RCnnnn` genre, `RCnnnnnn` sub-genre. `MC` is ramen, `SC` café/bread/sweets, `BCnn` bars. The slug `udon` corresponds to `LstCatSD=RC012301`. |
| page | integer | `udon/2/` | Pagination. Page 1 has no segment. 20 results per page. |

#### Location hierarchy

The depth of a location is given by the shape of each segment: prefecture slug → area `A####` → sub-area `A######` → station `R…`. What the codes tell us, checked on 2026-12-10 against the 47 prefecture pages plus Osaka and Tokyo area pages:

- **Prefecture code.** The first two digits of every area and sub-area code are the prefecture's code, the standard Japanese prefecture number: `hokkaido` 01, `aomori` 02, `iwate` 03, `miyagi` 04, `akita` 05, `yamagata` 06, `fukushima` 07, `ibaraki` 08, `tochigi` 09, `gunma` 10, `saitama` 11, `chiba` 12, `tokyo` 13, `kanagawa` 14, `niigata` 15, `toyama` 16, `ishikawa` 17, `fukui` 18, `yamanashi` 19, `nagano` 20, `gifu` 21, `shizuoka` 22, `aichi` 23, `mie` 24, `shiga` 25, `kyoto` 26, `osaka` 27, `hyogo` 28, `nara` 29, `wakayama` 30, `tottori` 31, `shimane` 32, `okayama` 33, `hiroshima` 34, `yamaguchi` 35, `tokushima` 36, `kagawa` 37, `ehime` 38, `kochi` 39, `fukuoka` 40, `saga` 41, `nagasaki` 42, `kumamoto` 43, `oita` 44, `miyazaki` 45, `kagoshima` 46, `okinawa` 47. All 47 slugs were fetched, and each page's area links carry only its own code.
- **Sub-areas don't always start with their area code.** That holds in Tokyo and Okinawa. Big cities, however, have one area whose sub-areas come from several code ranges: 大阪市 (Osaka city, `A2701`) holds `A270202` (難波, Namba), `A270203` (天王寺, Tennoji) and `A270402` (天保山, Tempozan), and 札幌市 (Sapporo, `A0101`) holds `A010201` and `A010302`. 6 of the 15 area/sub-area pairs linked from `/osaka/` and 7 of 18 from `/hokkaido/` are like this. The "middle" codes are not areas: `/osaka/A2702/` is a 404.
- **The site checks that an area and sub-area belong together.** `/osaka/A2701/A270202/` loads, while `/osaka/A2702/A270202/` and `/tokyo/A1302/A131101/` are 404s. So the only safe local rules are the prefecture code and the shapes; whether a pair exists is the site's answer, or later the location cache's.
- **Station codes** are one nationwide series (`R250` in Sapporo, `R10742` in Naha), so only the site or a catalogue can tell which sub-area a station is in.
- **Location pages are cheap.** Prefecture, area, sub-area and station top pages all loaded directly, unlike list pages. Their links, canonical URLs and breadcrumbs are enough to build the planned location cache without the solver.

#### `lunch` is a meal mode, not a genre

`lunch` comes right after `rstLst/`, before any `cond` filter and the genre. It narrows the list to places usable for lunch, and a genre can still follow it:

| Path | Title | Total |
|---|---|---|
| `/tokyo/A1302/rstLst/udon/` | 「東京・日本橋でおすすめの美味しいうどん」 (recommended udon in Nihonbashi) | 98 |
| `/tokyo/A1302/rstLst/lunch/udon/` | 「東京・日本橋でランチに使えるうどん ランキング」 (udon places usable for lunch, ranked) | 91 |
| `/tokyo/A1302/rstLst/lunch/` | 「東京・日本橋でランチに使えるお店 ランキング」 (places usable for lunch, ranked) | 2,448 |

The site's lunch links use the lunch variants of the other parameters: `SrtT=rtl` (lunch ranking), `RdoCosTp=1` (budget filters apply to the lunch budget), and `cond63-0x-01` lunch budget bands (`rstLst/lunch/cond63-01-01/udon/` is up to ¥1,000). Without sort parameters, a lunch page is already a ranking. No `dinner` or `breakfast` segment was seen; other times of day exist only as the `LstRev` query filter.

Because lunch has its own ranking, budget and titles, a later change may offer it as **its own MCP tool** (a lunch search next to the general restaurant search) instead of an option on the general one. The prototype leaves it out, and the `Genre` enum doesn't contain `lunch` (D3).

#### Genres

Genre slugs seen on the fetched pages, which the prototype supports (D3):
`washoku japanese sushi seafood soba udon unagi tempura tonkatsu kushiage yakitori okonomiyaki monjya teishoku yoshoku hamburgersteak french italian pasta pizza bistro spain steak hamburger chinese gyouza korea thai ramen curry nabe motsu syabusyabu okinawafood yakiniku horumon izakaya bar ryokan viking cafe kissaten pan sweets cake tapioca`.

### Query string

| Parameter | Values | Meaning |
|---|---|---|
| `Srt`, `SrtT`, `sort_mode` | absent = standard order. `Srt=D&SrtT=rt&sort_mode=1` = ranking. `Srt=D&SrtT=rvcn` = most reviews. `Srt=D&SrtT=nod` = newly opened. `SrtT=rtl` = lunch ranking. `SrtT=trend` appears on map links. | Sort order. `Srt=D` = descending. Without `sort_mode=1` the ranking came back in the same order; the site's own links always include it. Ranking pages carry `noindex,nofollow`. |
| `LstCos`, `LstCosT` | `0` = no limit, then `1`…`16` = ¥1,000, 2,000, 3,000, 4,000, 5,000, 6,000, 8,000, 10,000, 15,000, 20,000, 30,000, 40,000, 50,000, 60,000, 80,000, 100,000 | Budget lower and upper bound |
| `RdoCosTp` | `2` dinner, `1` lunch | Which budget `LstCos`/`LstCosT` apply to |
| `LstRev` | `0` any, `4` breakfast, `1` lunch, `2` open after 22:00, `5` after midnight, `6` until first train | Opening hours |
| `svd`, `svt`, `svps`, `vac_net` | `YYYYMMDD`, `HHMM` in 30-minute steps from `1000` to `2400`, party size `1`–`30`, `1` | Free seats on a date and time (online booking) |
| `Chk…` | `1` | Checkbox filters that mirror the `cond` segments (`ChkRoom`, `ChkParking`, `ChkKids`, `ChkTakeout`, …) |
| `LstSitu`, `LstSmoking` | codes | Occasion and smoking, as on the form |
| `LstCat`, `LstCatD`, `LstCatSD`, `Cat` | `RC01`, `RC0123`, `RC012301`, `RC` | Genre as category codes. The search form sends these alongside `genre_name`. |
| `sk`, `sa`, `sw` | text | Keyword and area name, used by the free-text search form (`/rst/rstsearch`) |

The search form (`GET /rstLst/`) sends all of these at once, with `pal=<prefecture>`, `LstPrf=<area>` and `trailing_slash=true`. The site's own links use the shorter path form, and so do we (D1).

### Result page

- Count: `.c-page-count`, for example 「1～20件を表示／全98件」 ("showing 1–20 of 98"). The number after 「全」 is the total and may contain commas (139,753).
- Items: `.list-rst` in `.js-rstlist-info`. Real restaurants have `data-rst-id` and `data-detail-url`. A promoted entry (「食べログ3.5以下のうまい店」, a promotion for restaurants rated 3.5 or lower) has neither.
- Fields per item: name `.list-rst__rst-name-target` (its `href` is the restaurant URL); location and genres `.list-rst__area-genre` (「東京駅 109m / うどん、カレーうどん」: station and distance, then genres separated by 「、」); rating `.list-rst__rating-val`; reviews `.list-rst__rvw-count-num`; saves `.list-rst__save-count-num`; budgets `.c-rating-v3__time--dinner` / `--lunch` with their `.c-rating-v3__val` (「￥2,000～￥2,999」, 「～￥999」 or `-`); closed days `.list-rst__holiday-text`; ranking number `.list-rst__rank-no` (ranking sort only); award badges `.list-rst__award-badge` (「うどん EAST 百名店 2024 選出店」, a "Top 100 udon, east, 2024" award).
- No matches: total 0, plus `.rstlist-notfound`. Any `.list-rst` items are suggestions and must be ignored.
- Unknown location: the title starts with 「お探しのページが見つかりません」 ("the page you are looking for could not be found").

## Goals / Non-Goals

**Goals:**
- A pure, fully tested mapping from query to path. Invalid input is rejected before any I/O, so query values can't change which kind of page is requested.
- A parser that handles every page shape seen above and fails loudly on anything else.

**Non-Goals:**
- The location cache (all areas, sub-areas and stations, so names like 「日本橋」 can be turned into codes and pairs checked without hitting the site) and a genre catalogue. Also stations, keyword search, `cond` and budget filters, the `lunch` meal mode (a candidate for its own MCP tool), pagination. The anatomy above is the reference for those later changes.
- An MCP tool or any change to `server.py`.
- Parsing restaurant detail pages, photos or the review excerpt shown in the list.

## Decisions

### D1. Build the path form that the site's own links use
`build_search_path(query) -> str` returns `/<pref>/[<area>/[<subarea>/]]rstLst/[<genre>/]` plus the sort query string, exactly as tabelog.com's own sort links write it. Ranking is `?Srt=D&SrtT=rt&sort_mode=1`, which is what the issue's example uses.

The path form is shorter than the form's `GET /rstLst/?pal=…&LstPrf=…` variant, and it's the canonical, cacheable shape. It also keeps the `TabelogClient` cache keys stable, since one query always gives one path.

*Alternative:* send the search-form variant with all its parameters. Rejected: it's longer and noisier, and it isn't what the site links to.

### D2. A validated query model
`SearchQuery` in `models.py`, a frozen pydantic model:
- `prefecture: Prefecture`;
- `area: str | None`, pattern `^A\d{4}$`;
- `sub_area: str | None`, pattern `^A\d{6}$`;
- `genre: Genre | None`;
- `sort: Sort = Sort.STANDARD`.

`Prefecture` is a `StrEnum` of the 47 slugs, with each one's two-digit code (see Location hierarchy). A model validator checks:
- `sub_area` requires `area`;
- `area[1:3]` equals the prefecture's code;
- `sub_area[1:3]` equals `area[1:3]`.

It deliberately doesn't require `sub_area` to start with `area`, because Osaka and Sapporo file sub-areas under a city area with a different code. Invalid input raises a new `InvalidQueryError` (see D5): `parse_query(fields)` in `search.py` validates raw fields (such as tool arguments) and wraps the pydantic `ValidationError`, so callers see one error family. A search with an invalid query never reaches `fetch_page`.

Whether an area or a pair really exists is not checked locally: tabelog.com answers with a not-found page (D4), and the planned location cache will make that check offline later. The enums and patterns allow nothing that could form another path segment (no `/`, `.`, `?`), so a query can't turn into a different kind of page. `fetch_page`'s own path validation still applies on top.

*Alternative:* require `sub_area` to start with `area`. Rejected: it would refuse valid searches such as Namba (`/osaka/A2701/A270202/`).

### D3. Genres as a `StrEnum` of verified slugs
`Genre` is a `StrEnum` of the 46 slugs listed above, the "reduced set" the issue asks for. This choice rejects `lunch` (a meal mode, not a genre), `condNN-…`, page numbers and `RC` codes, which would change what the page is. Category codes and genre names are left for a later catalogue change.

`Sort` is a `StrEnum` (`standard`, `ranking`, `review_count`, `new_open`). A module-level mapping gives each one its query parameters (empty for `standard`).

*Alternative:* accept any `^[a-z]+$` genre slug and rely on not-found. Rejected: `lunch` matches that pattern, and not every unknown slug is known to give a not-found page.

### D4. Parser contract: `parse_restaurant_list(page) -> SearchResults`
The parser lives in `parsers/restaurant_list.py`. It is pure and its only input is the `Page`:
1. If the title starts with 「お探しのページが見つかりません」 → raise `NotFoundError(page.path, …)`, reusing the access layer's type so callers handle "no such page" the same way, whether it's a real 404 or this soft one.
2. Read the total from `.c-page-count` (the number after 「全」, commas removed). If it's missing or unreadable → raise `ParseError`.
3. If the total is 0 → return no restaurants, whatever `.list-rst` items are present (they are suggestions).
4. Otherwise take each `.list-rst[data-rst-id]` in document order and build a `RestaurantSummary`:
   - `id`, `name`, `url`;
   - `rating: float | None`, `review_count: int | None`, `save_count: int | None`;
   - `dinner_budget: str | None`, `lunch_budget: str | None` (kept as the site's text, NFKC-normalised: 「¥2,000~¥2,999」);
   - `location: str | None` and `genres: list[str]`, from splitting `.list-rst__area-genre` on ` / ` and 「、」;
   - `closed_days: str | None`, `rank: int | None`, `awards: list[str]`.

   `-` and empty strings become `None`. If the total is above 0 but no item has an id, or an item lacks a name or URL → `ParseError`.

All text goes through `normalize_text`. `SearchResults` has `path`, `total` and `restaurants`. Budget text is not turned into numbers yet. Doing that needs the band boundaries, which a later filter change will define anyway.

*Alternative:* return an empty result for unknown markup. Rejected: a site redesign would look like "no restaurants" (spec: unrecognised pages fail clearly).

### D5. `ParseError` and `InvalidQueryError` join the error family
`errors.py` gets `ParseError(TabelogError)` ("tabelog.com page not recognised") and `InvalidQueryError(TabelogError)`. Both carry a `path`: the requested path for `ParseError`, and for `InvalidQueryError` a short description of the query (no path can be built from it). The module docstring widens from fetch failures to "anything that stops a Tabelog lookup". Keeping one base class lets a later tool adapter map every failure with one `except TabelogError`.

### D6. `search_restaurants(client, query)` in `tabelog/search.py`
```python
async def search_restaurants(client: TabelogClient, query: SearchQuery) -> SearchResults:
    page = await client.fetch_page(build_search_path(query))
    return parse_restaurant_list(page)
```
It does one fetch and no pagination. Access errors propagate unchanged. It lives in `tabelog/`, not `tools/`, because there's no MCP tool yet. A later tool adapter calls it with the lifespan client. `search.py` does no network I/O itself, so `client.py` stays the only module that does.

Tests run `search_restaurants` against a real `TabelogClient` on an `httpx2.MockTransport`, which serves the fixtures, so the path the client receives is checked end to end.

### D7. Fixtures and live test
Fixtures are saved through `fetch_page` (solver HTML) into `tests/fixtures/html/`:
- `restaurant_list_ranking.html` (the issue's URL);
- `restaurant_list_standard.html`;
- `restaurant_list_small.html` (pizza, 17 results);
- `restaurant_list_no_match.html` (tapioca, total 0 with suggestions);
- `restaurant_list_not_found.html` (`A1399`).

Pages are about 400–750 KB as served. Scripts, styles, inline SVG, iframes, `noscript` and the GDPR consent dialog that FlareSolverr's browser receives from an EU IP (about 340 KB on its own) are stripped before saving, leaving 280–395 KB of tabelog's own markup per list page. None of it is read by the parser. A small `scripts/capture_fixture.py`, which reuses `TabelogClient`, documents how to recapture them.

`tests/live/test_search_live.py` (`-m live`) runs the issue's example and a standard-order search. It asserts a positive total, at least one restaurant with id, name and URL, and ranking order (rank 1 first).

## Risks / Trade-offs

- [The markup or URL scheme changes] → `ParseError` instead of silent empties. The live test catches drift, and the selectors sit together at the top of the parser module.
- [Every list page is challenged, about 20 s per search in `solve` mode, and blocked in `off` mode] → One page per search; the access layer's cache makes repeat searches instant for 10 minutes. Making the solver faster is still the open question from `tabelog-access`.
- [The genre enum misses slugs, or slugs get renamed] → Only these slugs are accepted, and adding one is a one-line change. The live test covers `udon`; a not-found page for a retired slug is still reported clearly.
- [Ranking pages have `noindex,nofollow`] → That is an indexing directive for search engines. robots.txt doesn't disallow `rstLst`, and the server doesn't index or follow links, so it doesn't apply to these single interactive lookups. Recorded here so the decision is explicit.
- [Committed fixtures contain restaurant names, reviewer nicknames and excerpts] → Public page content, stripped of scripts. Same practice as the existing challenge fixture.

## Migration Plan

Additive. Only new modules and models; `TabelogError` gains two subclasses. Rollback means reverting the commit.

## Open Questions

- What `sort_mode=1` changes: the ranking was identical without it. We send it because the site does. Worth checking on a larger result set when ranking matters to a tool.
- How to list every station of a sub-area, for the location cache. Station top pages load directly and their breadcrumbs give the parents, so this is a matter of finding the list page, not a design question.
