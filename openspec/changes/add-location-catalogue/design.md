# Design

## Context

See proposal.md (Why) for motivation, and `specs/location-catalogue/spec.md` and `specs/restaurant-search/spec.md` for the required behaviour.

Current state:
- `TabelogClient.fetch_page(path) -> Page` is the only network I/O. It handles pacing (one request at a time, 3 s apart), a 10-minute in-memory page cache, robots.txt and challenges, and raises `NotFoundError` on HTTP 404.
- `tabelog/search.py` builds list paths from a validated `SearchQuery` (prefecture enum, area and sub-area codes) and calls `parse_restaurant_list`. That parser raises `NotFoundError` for the site's "page not found" page.
- `server.py` builds an `MCPServer[TabelogClient]` with no tools.

From the `add-restaurant-search` research (2026-12-10):
- Prefecture, area, sub-area and station top pages load **without a challenge**, while list pages are challenged.
- A location's canonical URL and breadcrumb give its full chain, for example 上野駅 `R1157` → 上野・御徒町・湯島 `A131101` → 上野・浅草・日暮里 `A1311` → 東京都.
- Sub-areas don't always start with their area code (`A2701` holds `A270202`).
- Station codes are one nationwide series.
- A sub-area page lists its stations (task 1 research, below).

Decisions the user made for this change:
- tabelog.com's location data is not committed. Only prefectures are.
- Anything cached at runtime goes to a directory that can be mounted read-write.
- Names are matched in Japanese. The MCP client translates romaji.
- This change adds the first MCP tools.

## Goals / Non-Goals

**Goals:**
- Turn "yakitori around 恵比寿駅" into one list request, at a cost of a few cheap location page requests the first time and none afterwards.
- Keep searches made by codes at exactly one request.
- Keep the catalogue a cache. Deleting the data directory loses only time.

**Non-Goals:**
- Crawling a whole prefecture or the whole country, eagerly or in the background.
- Romaji or kana-reading matching inside the server, and aliases of any kind. The MCP client translates names. Aliases and known romaji spellings will be considered once real-world usage shows where translation misses.
- Sharing one catalogue between several server processes at the same time. SQLite tolerates it, but it is not designed for or tested.
- Genre catalogue, pagination, `lunch` mode, `cond` and budget filters.

## Decisions

### D1. Only prefectures live in code

`Prefecture` gains its Japanese name as a third value (`TOKYO = "tokyo", "13", "東京都"`). These are public administrative names and not tabelog.com data. Areas, sub-areas and stations exist only in the runtime store. Test fixtures keep the existing rule: synthetic pages with generated names and codes (`scripts/synthesize_fixture.py`). Live tests read real data but never write it to the repository.

*Alternative:* commit a crawled data file, as issue #14 proposed. Rejected: that redistributes tabelog.com's location data.

### D2. SQLite in `UMAI_MCP_DATA_DIR`, in memory when unset

The store is the standard library's `sqlite3`, so there is no new dependency. It lives in `<data_dir>/catalogue.sqlite3`, uses WAL mode, and has a schema version in `PRAGMA user_version`. A database with a different version is deleted and recreated, because it is a cache (spec: discarded with a warning). When the data dir is unset, the store opens `:memory:`. That keeps one code path and makes tests use the real store.

There are two tables:
- `locations`
  - `code` TEXT PRIMARY KEY. Area and sub-area codes contain the prefecture code, and station codes are nationwide, so codes are unique.
  - `kind`: `area`, `sub_area` or `station`.
  - `prefecture` slug.
  - `parent` code: a prefecture slug for areas.
  - `name`: NFKC-normalised. It is nullable for locations confirmed from a list page whose name wasn't read.
  - `confirmed_at`: a UTC epoch.
- `listings`: `parent` PRIMARY KEY and `listed_at`, the last time a parent's page was fetched and its children recorded.

Deletes cascade to descendants with a recursive CTE.

The calls are synchronous. Every statement touches a few rows on a local file, far below the 3 s request pacing, so moving them to a worker thread would add complexity for no gain.

*Alternatives:*
- A JSON file. Rejected: it needs hand-written atomic rewrites of the whole file on every confirmation, and cascades are harder.
- `aiosqlite`. Rejected: a new dependency without a benefit at this scale.

Startup creates the directory if needed and opens the database. A failure raises a configuration error that names `UMAI_MCP_DATA_DIR`.

### D3. `LocationCatalogue` in `tabelog/catalogue.py`

`LocationCatalogue` holds the store, the client and the settings for maximum age and fetch budget. It offers:
- `children(prefecture, parent)`, which fetches the parent's page when its listing is missing or stale.
- `resolve(prefecture, name, kind=None)`.
- `check(query)`, the local pair check.
- `confirm(query, page)`.
- `evict(query)`.

It lives in `tabelog/`, next to `search.py`, and reaches the network only through `fetch_page`. One `asyncio.Lock` serialises its expansions, so two concurrent lookups don't fetch the same page twice. Requests are serialised by the client anyway, so this costs no throughput.

### D4. Location page parser

`parsers/location_page.py` provides `parse_location_page(page) -> LocationPage`, with two parts:
- The **breadcrumb chain**: code, kind and name from the root to this page. It comes from breadcrumb links, whose hrefs give the codes by their shape: `A####`, `A######`, `R…`.
- The **children**: links whose path is this page's location plus exactly one deeper segment of the next kind, with their link text as the name.

Codes come from hrefs and never from text. `SELECTORS` are exported, and `synthesize_fixture.py` gets a step that keeps the breadcrumb and the location links with generated names and codes.

**Markup** (task 1: `/tokyo/`, `/tokyo/A1311/`, `/tokyo/A1311/A131101/`, `/tokyo/A1311/A131101/R1157/` and `/osaka/A2701/`, fetched on 2026-12-15 with the solver off, all loaded directly):

| What | Selector | Notes |
|---|---|---|
| Breadcrumb | `ol.c-breadcrumbs--mappin li.c-breadcrumbs__item` | Links from 全国 down to the parent, using full names (東京都 → 上野・浅草・日暮里 → 上野・御徒町・湯島), then `.is-current span` with the current location's name (上野駅). The same block is on list pages. |
| Children | `#js-leftnavi-area-balloon` `.list-balloon__list-item a`, `.list-balloon__sub-list-item a` | The 「エリアから探す」 ("search by area") picker. Areas on a prefecture page (31 for Tokyo), sub-areas on an area page (6 for `A1311`; 27 for Osaka city, which uses `__sub-list-item`), and **stations on a sub-area page** (10 for `A131101`, from 上野駅 `R1157` to 京成上野駅 `R3665`). |

- Station links point to the station's list page (`/tokyo/A1311/A131101/R1157/rstLst/`). That is also the station's canonical URL.
- The picker also holds links that are not children. On a station page these are distance filters (`?LstRange=SF`, 300m) and nearby facilities (`/tokyo/P002691/premiseLst/`). A link counts as a child only when its path is the page's location plus exactly one segment of the next kind, optionally followed by `rstLst/`. Everything else is ignored.
- Prefecture and area pages also have shortcut lists of popular places (`.list-balloon__btn-item`). They carry shortened names (恵比寿 for `A130302`), and pairs from other areas. They are ignored: names are taken only from the picker and breadcrumbs, where they are the full names.

### D5. Learning from list pages without extra requests

`parse_restaurant_list` also returns the page's breadcrumb chain, if present. List pages carry the same `c-breadcrumbs--mappin` block as location pages (D4). It was present on every captured list page and absent from the "page not found" page. A successful search confirms every requested code, adding unknown ones with the parent the query implies and the name from the breadcrumb, when there is one. This covers the issue's "cache refresh" and "cache update" scenarios. The issue also wanted sibling sub-areas recorded from list pages. That is dropped: siblings are learnt reliably from the parent's own page when a lookup needs them, and list page navigation is challenged, so it is fragile to depend on.

### D6. Name resolution: catalogue first, then best-first descent with a budget

Names are stored in Japanese only, as the site writes them, after `normalize_text`. Nothing else is stored: no readings, romaji or aliases (see Non-Goals).

1. Normalise the query with `normalize_text`. If it ends in 駅, the stem without 駅 is also used, and stations are preferred.
2. Match the prefecture's known locations, ranking exact matches first, then prefix, then substring, with the kind preference as a tie-breaker. A name counts as exact when it, or the name without 駅, equals the query or its stem: 上野駅 is an exact match for 上野. An exact hit returns with no request. For a query ending in 駅, an exact hit must be a station. Otherwise the area 上野・浅草・日暮里 (a prefix match for 上野駅) would stop the search before it reached the station.
3. Otherwise, descend. The frontier starts with the prefecture. Each step expands the best frontier node whose listing is missing or stale by fetching its page (D4). Expanding costs one request; a fresh listing costs none. A node ranks higher when one of its name's `・`-separated parts overlaps the stem: 「恵比寿・代官山」 matches 恵比寿. Ties keep page order. After every expansion, step 2 runs again. The search stops at an exact match or when the budget (`catalogue_fetch_budget`, default 5) is spent. In the second case it returns the closest matches found so far, possibly none, with `incomplete=True`. Branches that turn out to be "not found" are evicted and skipped.

For 恵比寿駅 in a cold catalogue, this is `/tokyo/` → the area whose name has 恵比寿 → its 恵比寿 sub-area → the station, which is 3 to 4 requests or about 9 to 12 s. Repeat lookups cost nothing.

Matching is a substring scan (`instr` on `name`, filtered by prefecture). There is no full-text index. A prefecture holds at most a few thousand rows, so the scan takes well under a millisecond.

*Alternative:* SQLite FTS5. Rejected:
- The default tokenizer splits on spaces, and Japanese has none.
- The `trigram` tokenizer needs queries of 3 or more characters. Checked on SQLite 3.53.1: `MATCH '上野'` finds nothing, while a substring scan finds 上野駅 and 上野・御徒町・湯島. Many place names are 2 characters long (上野, 渋谷, 新宿).

*Alternative:* a tabelog.com suggest or autocomplete endpoint. Not used: it is undocumented and unverified, and it may be challenged. It could replace step 3 later without changing the specs.

### D7. Freshness and when the catalogue may reject

The **maximum age** (`catalogue_max_age`, default 2,592,000 s, which is 30 days) applies to listings and to the pair check:
- A stale listing is re-fetched only when a lookup needs it.
- Children missing from a re-fetched page are evicted with their descendants.
- The local pair check rejects only when the conflicting entry was confirmed within the maximum age. A stale or unknown entry always goes to the site.

That is all "TTL increased" from the issue means here: every confirmation moves `confirmed_at` forward. There is no growing TTL, which would be harder to reason about and gives no measurable benefit at personal-use volume.

### D8. Eviction on "not found"

A search that fails with `NotFoundError`, whether an HTTP 404 or the "page not found" page, evicts the **deepest requested code** and its descendants. The error is then raised again unchanged. Location page fetches during resolution that come back 404 evict that location the same way.

### D9. Search flow and models

- `SearchQuery` gains `station: StationCode | None`, with `StationCode` matching `^R\d{1,6}$`. A validator requires a sub-area when a station is given. `build_search_path` adds the segment.
- A new `LocationInput` model, built by the tool layer and validated in `tabelog/search.py`, holds either `name` or codes, never both.
- `search.py` gains `run_search(client, catalogue, prefecture, location, genre, sort) -> SearchOutcome`:
  1. Resolve the name if one is given.
  2. Build the `SearchQuery`.
  3. `catalogue.check`.
  4. `fetch_page` and parse.
  5. `catalogue.confirm`, or evict on not-found.
  6. Return the results plus the searched location's chain.
- `search_restaurants(client, query)` stays as the pure single-request core.

### D10. Lifespan context and tools

- `server.py`'s lifespan yields an `AppContext` (a frozen dataclass holding `client` and `catalogue`), and the server type becomes `MCPServer[AppContext]`. The catalogue store is opened and closed inside the lifespan, so a data-dir error aborts startup.
- `tools/search.py` registers `search_restaurants`, and `tools/locations.py` registers `find_locations`.
- Both take flat, documented arguments. Prefecture, genre and sort are enums, which gives the client the list of valid values in the JSON Schema.
- Both return pydantic models as structured output.
- `TabelogError` subclasses are raised as tool errors with their message.
- The tool descriptions tell the client to pass Japanese names, which means translating romaji (Ebisu → 恵比寿駅), and to use `find_locations` when a name is ambiguous.

### D11. Settings

`config.py` gains three settings:
- `data_dir: Path | None = None`
- `catalogue_max_age: float = 2_592_000` (≥ 0; `0` means every listing is stale, so nothing is ever rejected locally)
- `catalogue_fetch_budget: int = 5` (≥ 0)

They are read from `UMAI_MCP_DATA_DIR`, `UMAI_MCP_CATALOGUE_MAX_AGE` and `UMAI_MCP_CATALOGUE_FETCH_BUDGET`.

### D12. Container

- The `Dockerfile` creates `/data` owned by `app:app` and sets `UMAI_MCP_DATA_DIR=/data`. There is no `VOLUME` instruction, so no anonymous volumes pile up. Without a mount, the catalogue lives in the container's writable layer: it survives `restart` but not re-creation.
- `compose.yaml` mounts a named volume, `umai-mcp-data:/data`.
- For stdio clients, the README shows `docker run -i -v umai-mcp-data:/data …`.
- `scripts/smoke.py` starts the image with a temporary volume and checks that `catalogue.sqlite3` appears.

## Risks / Trade-offs

- [The picker might list only some of a sub-area's stations] → Nothing on the page says the list is cut short, and 10 stations for 上野・御徒町・湯島 matches the real area. If the live test or later use shows stations missing, the fix is in the parser alone.
- [A retired genre slug gives "not found" and evicts a valid location] → Accepted. The catalogue is advisory, and the location is relearnt from its parent's page on the next lookup at a cost of one request. Genres are a fixed enum, so this needs a site change.
- [The site moves a sub-area to another area] → The pair check uses only fresh entries. After at most the maximum age, or right after the first "not found", the site's answer wins.
- [Name resolution adds requests, about 3 s each] → It is bounded by the fetch budget. It happens only for names the catalogue has not seen, and lookups in the same branch reuse what was learnt. Searches by code are unaffected.
- [Ambiguous names, such as a station name shared by an area] → The ranking prefers exact matches and stations for 駅 names, and `search_restaurants` reports the location it used. The client can switch to `find_locations` and codes.
- [The data volume holds tabelog.com data on the operator's machine] → That is the operator's own runtime cache, the same as the page cache, and it is never published. A local data dir under the repository (`/data/`) is added to `.gitignore`, so a developer's catalogue can't be committed by mistake.

## Migration Plan

The change is additive. Existing deployments without a mount keep working, with the catalogue in the container layer. Adding the compose volume makes it persistent. Rollback means reverting, after which the leftover `catalogue.sqlite3` is ignored. The format version (D2) handles later schema changes by recreating the database.
