# Tasks

Implement after `exact-location-names` (PR #40) is merged: this change uses its resolver, `kind`, typed errors and `fetch_json`.

## 1. Move the shared helpers

- [ ] 1.1 Move `read_breadcrumb`, `BREADCRUMB` and `BREADCRUMB_CURRENT` to `parsers/breadcrumb.py`, and `parse_location_href`, `kind_of` and `location_from_codes` to `tabelog/paths.py`. Update the imports in `restaurant_list.py`, `catalogue.py` and `scripts/synthesize_fixture.py` (design D2). Verify that `mise run test` passes unchanged, including the restaurant list snapshots and the top page fixture from `search-without-solver`, whose breadcrumb is still kept by `restaurant_list.SELECTORS`.

## 2. Location lists

- [ ] 2.1 Add `tabelog/locations_api.py` with pydantic models and pure readers for `area1-list`, `area2-list` and `station-list` (design D1), plus synthetic JSON fixtures with generated names that keep real codes. Verify with `test_locations_api.py`:
  - each reader on its fixture;
  - station codes become `R<code>`;
  - a wrong shape raises `ParseError`;
  - no fixture holds a real tabelog.com answer.
- [ ] 2.2 Switch `LocationCatalogue.children` to the lists through `TabelogClient.fetch_json` (design D1). Keep recording, freshness and removal as they are. Verify with `test_catalogue.py`, one test per scenario:
  - prefecture's areas: one request;
  - area's sub-areas and sub-area's stations;
  - a station has no children and sends no request;
  - access errors pass through, with the catalogue unchanged;
  - fresh list served from the catalogue;
  - stale list re-fetched;
  - location gone from its parent's list;
  - sub-area filed under a city area;
  - station under its sub-area.

## 3. Remove the crawl and the page parser

- [ ] 3.1 Remove `LocationCatalogue.resolve`, its ranking and crawl helpers, and `Resolution` (design D4). Remove `catalogue_fetch_budget` from `Settings` and its row from the README's configuration table. Verify:
  - `test_config.py` no longer knows the setting;
  - `grep -rn FETCH_BUDGET src tests README.md compose.yaml` finds nothing;
  - `mise run test` passes.
- [ ] 3.2 Remove `parse_location_page`, `LocationPage`, `ChildLink` and the picker selectors, the `location_*.html` fixtures, `test_location_page.py`, `test_location_fixtures.py`, their snapshots, and the location page step in `scripts/synthesize_fixture.py` (design D2). Verify:
  - `grep -rn location_page src scripts tests` finds nothing;
  - `test_synthesize_fixture.py` covers the remaining steps;
  - `mise run test` passes with coverage at or above 90 %.
- [ ] 3.3 Delete local `catalogue.sqlite3` files without raising `SCHEMA_VERSION` (design D5). Verify that `SCHEMA_VERSION` is still 1 and a fresh start creates the tables.

## 4. `find_locations`

- [ ] 4.1 Move the error mapping from `tools/search.py` to `tools/errors.py`, shared by both tools (design D3). Verify with `test_tools.py` that `search_restaurants`' error texts are unchanged.
- [ ] 4.2 Make `find_locations` resolve names with `LocationResolver` and accept `kind` with a name. Remove `incomplete`, report errors through `tools/errors.py`, and update the description (design D3). Verify with `test_tools.py`:
  - browse the areas of a prefecture;
  - browse the stations of a sub-area;
  - name lookup (one location);
  - ambiguous name (`location_ambiguous` with alternatives);
  - name not found (`{"error": "location_not_found", "alternatives": []}`);
  - unknown prefecture (`invalid_query`);
  - both tools agree on `本町`;
  - the listed schema has `kind` and no `incomplete`.
- [ ] 4.3 Update the README's `find_locations` section: browsing levels, name lookup, `kind`, and errors. Verify that its examples match the spec scenarios.

## 5. Integration

- [ ] 5.1 Update the live catalogue test (marked `live`) to list Tokyo's areas, `A1311`'s sub-areas and `A131101`'s stations from the JSON lists. Also check that `area2-list?area1Code=A2701` includes `A270202` (design risks). Verify with `mise run test -m live`.
- [ ] 5.2 Run `mise run check`. Verify that lint, typecheck and tests pass with coverage at or above 90 %.

## Workflow follow-up

- Archive after `exact-location-names`: archiving earlier fails by design (design Context).
