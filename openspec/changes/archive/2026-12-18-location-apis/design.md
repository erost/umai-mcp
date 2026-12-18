# Design

## Context

See proposal.md (Why) for motivation. The required behaviour is in `specs/location-catalogue/spec.md` and `specs/tabelog-access/spec.md`.

This change builds on `exact-location-names` (PR #40): its resolver, `kind`, typed JSON errors, client `fetch_json` and resolver cache are assumed.

**Archive order is enforced.** The `location-catalogue` delta MODIFIES "Location names resolve exactly through tabelog's suggestions", which `exact-location-names` adds. `openspec validate location-apis --strict` reports: "Archive would refuse this delta: location-catalogue MODIFIED failed for header "### Requirement: Location names resolve exactly through tabelog's suggestions" - not found". So archiving this change before `exact-location-names` fails.

Current state (after `exact-location-names`):
- `LocationCatalogue`:
  - `children(prefecture, parent)` lists by fetching the parent's HTML page and parsing it with `parse_location_page` (picker links).
  - `resolve(...)` ranks catalogue entries and crawls within `catalogue_fetch_budget`. `find_locations` is its only caller.
  - `check`, `confirm`, `evict` and `locate` serve searches.
- `parsers/location_page.py` also holds the breadcrumb reader (`read_breadcrumb`, `BREADCRUMB`, `BREADCRUMB_CURRENT`), which `parsers/restaurant_list.py` imports. It holds the path helpers (`parse_location_href`, `kind_of`, `location_from_codes`) too, which `catalogue.py` and `scripts/synthesize_fixture.py` import.
- `tools/locations.py` returns `FoundLocations(locations, incomplete)` and raises `ToolError(str(error))`.

Findings, checked 2026-12-16 (comment on #34), with no challenge on any of these:
- `GET /web-api/v1/area1-list?prefectureId=13` returns `{"selectedPrefectureId": "13", "area1List": [{"name", "code": "A1301"}, …]}`.
- `GET /web-api/v1/area2-list?area1Code=A1311` returns `{"selectedArea1Code", "area2List": [{"name", "code": "A131101"}, …]}`.
- `GET /web-api/v1/station-list?area2Code=A131101` returns `{"selectedArea2Code", "stationList": [{"name": "上野駅", "code": 1157}, …]}`, with the code numeric and without the `R`.
- `GET /web-api/v1/prefecture-list` gives ids 1 to 47 in JIS order, the same as the prefecture codes in `models.py`.

## Goals / Non-Goals

**Goals:**
- One way to browse (JSON lists) and one way to resolve names (the resolver), with no HTML location parsing.
- The same reply and errors in both tools for the same name.

**Non-Goals:**
- Browsing cities and towns: there's no JSON list for them (issue #35, out of scope).
- Listing from the top page a search fetched.
- Keeping the page parser as a fallback.

## Decisions

### D1. Listing from the JSON lists

`children(prefecture, parent)` picks the list by the parent's kind:

| Parent | Request | Children |
|---|---|---|
| none (prefecture) | `area1-list?prefectureId=<int(prefecture.code)>` | areas |
| area `A….` | `area2-list?area1Code=<code>` | sub-areas |
| sub-area `A……` | `station-list?area2Code=<code>` | stations, code `R<code>` |
| station | none | empty |

Each answer is validated with a small pydantic model in `tabelog/locations_api.py`, a new module of pure functions from JSON data to `ChildLink`-like records, with no I/O. A shape that doesn't match raises `ParseError`. Recording, freshness (`listings` table) and removal of vanished children reuse the existing catalogue logic unchanged, with only the source swapped.

The prefecture id is `int(prefecture.code)`, because `prefecture-list` confirms they match. So `prefecture-list` is never fetched.

**Unknown codes get an empty list, not an error** (checked live on 2026-12-18: `area2-list?area1Code=A1399`, `station-list?area2Code=A139999`, `area1-list?prefectureId=99` all answer 200 with `[]`). An empty list can't tell "no children" from "no such place", so a parent the catalogue doesn't know is looked for where it would be listed: an area in its prefecture's list, a sub-area in the list of the area its code starts with (`A131101` in `A1311`). Either costs at most two extra requests, cached. A sub-area filed elsewhere (`A270202` under `A2701`) needs its area listed first, and a station is never looked for: both give `location_not_found`, as before. This makes "browse the stations of a sub-area" work from a cold catalogue.

*Alternative:* derive sub-area lists from area pages, as today. Rejected by the issue: no HTML location parsing.

### D2. Breadcrumb and path helpers move; page parsing goes

- `read_breadcrumb`, `BREADCRUMB` and `BREADCRUMB_CURRENT` move to `parsers/breadcrumb.py`. `restaurant_list.py` and the synthesis script import them from there, and `restaurant_list.SELECTORS` still covers them.
- `parse_location_href`, `kind_of` and `location_from_codes` move to `tabelog/paths.py`, next to `exact-location-names`' `parse_location_path`. The two parsers did overlap, so they now share one pattern for both trees: nested codes only (`A####/A######/R…/`, `C…/C…/`), with an optional `rstLst/…` that `parse_location_path` refuses. The page parser's looser pattern (a station straight under an area) only served picker links.
- Removed:
  - `parse_location_page`, `LocationPage`, `ChildLink`, `PICKER`, `PICKER_LINKS`, `NOT_FOUND_TITLE` (unless the synthesis script still needs it, in which case it moves with the breadcrumb), and `location_page.SELECTORS`;
  - `tests/fixtures/html/location_*.html`, `test_location_page.py`, `test_location_fixtures.py` and their snapshots;
  - the location page step in `scripts/synthesize_fixture.py`: the picker is no longer kept, and breadcrumb links to cities and towns now keep their codes with generated names (`市町N`) instead of becoming `施設N`, since the breadcrumb reader reads them (`exact-location-names`).

The AGENTS.md rule "every parser ships with an HTML fixture" still holds. The JSON list readers aren't HTML parsers. They get synthetic JSON fixtures and tests (task 2.1).

*Alternative:* keep `location_page.py` for the breadcrumb only. Rejected, because the module name would then describe something the project no longer reads.

### D3. `find_locations` uses the resolver and the typed errors

- **Name:** with a name, `find_locations` calls `LocationResolver.place(prefecture, name, kind)`, which both tools share: it resolves, reads the path back into codes, and raises the typed errors for `Ambiguous` and `NotFound`, with the same messages. The located place becomes `FoundLocations(locations=(location,))`. Its area-tree chain is recorded in the catalogue (`LocationCatalogue.learn`), as the redirect gives it, so the codes above it can be browsed next and known names fill in its levels.
- **`kind`:** uses `exact-location-names`' six-value enum and is accepted only with a name.
- **Reply:** `incomplete` is removed from `FoundLocations`.
- **Errors:** they go through the same error mapping as `search_restaurants`. The mapping moves from `tools/search.py` to `tools/errors.py`, so both tools share one table.
- **Description:** loses "fetches a few pages" and gains `exact-location-names`' guidance (ask the user; send back `name` and `kind`).

A resolved city or town has no children to browse. Sending it as `parent` gives `invalid_query` with `fields: ["parent"]`: the tool checks that a parent is an `A` or `R` code. The tool validates its arguments itself, like `search_restaurants`, so an unknown prefecture or kind is also `invalid_query` (with its field), not the SDK's own error.

### D4. The catalogue's name lookup and budget go

`LocationCatalogue.resolve`, `_matches`, the ranking helpers, the frontier crawl and `Resolution` are removed. So are `catalogue_fetch_budget` in `Settings`, its README row and the env var. No changelog entry and no startup warning, because nothing has been published. The rule for published versions (a changelog entry plus a startup warning while the variable is still set) applies from the first release.

### D5. Cache tables without a version bump

The `locations` and `listings` tables keep their shape. Only how they're filled changes. The resolver tables come from `exact-location-names`. `SCHEMA_VERSION` stays at 1, and local `catalogue.sqlite3` files are deleted. There's no migration, now or later: a raised version discards the file, as the store already does.

## Risks / Trade-offs

- **[The JSON lists change shape or disappear]** → `ParseError` gives `tabelog_unavailable`, and a live test lists Tokyo's areas, one area's sub-areas and one sub-area's stations. There's no HTML fallback, by decision.
- **[A list is incomplete compared with the page]** (for example, sub-areas filed under a city area, `A2701/A270202`) → A live test checks that `area2-list?area1Code=A2701` includes `A270202`. If it doesn't, the gap is reported before archiving, and the spec's "sub-area filed under a city area" scenario fails.
- **[Clients rely on `incomplete` or ranked name results]** → The server is pre-1.0 with a single user, and the README documents the change.

## Migration Plan

Delete local `catalogue.sqlite3` files and drop `UMAI_MCP_CATALOGUE_FETCH_BUDGET` from local env files. Rollback is the previous image.
