# Tasks

## 1. Research: location page markup

- [x] 1.1 With `scripts/capture_fixture.py` (solver off), capture into the gitignored `tests/fixtures/raw/` these pages: `/tokyo/`, `/tokyo/A1311/`, `/tokyo/A1311/A131101/`, `/tokyo/A1311/A131101/R1157/` and `/osaka/A2701/`. Also capture one restaurant list page (solver on). Record in design.md, replacing the Open Question:
  - the breadcrumb selector on location pages and on list pages;
  - the selector of child location links;
  - which page, if any, links the stations of a sub-area.

  If no page lists them, apply the fallback in design Risks: revise the station-browsing scenarios with `/opsx:update` before group 4. Verify that design.md names the selectors and the station source, with no open question left.

## 2. Models and settings

- [x] 2.1 Add the Japanese name to every `Prefecture` member, e.g. `TOKYO = "tokyo", "13", "東京都"` (design D1). Verify with a unit test that all 47 names are present, unique and end in 都, 道, 府 or 県.
- [x] 2.2 Add `StationCode` (`^R\d{1,6}$`) and `SearchQuery.station`, with the rule that a station needs a sub-area, and add the station segment to `build_search_path` (design D9). Verify with unit tests for the spec's station path, the genre at every location depth, a station without a sub-area, and the malformed `1157` and `R`. Also verify that a station path passes `validate_path`.
- [x] 2.3 Add the location models to `models.py`: `LocationKind`, `Location` (kind, code, name, parent chain) and `LocationInput` (a name or codes, never both). Verify with unit tests that name plus codes is rejected and that either one alone is accepted.
- [x] 2.4 Add `data_dir`, `catalogue_max_age` and `catalogue_fetch_budget` to `Settings` (design D11), and document them in the README's configuration table. Verify with `test_config.py` cases for the defaults, the env var names and the lower bounds.

## 3. Catalogue store

- [x] 3.1 Add the SQLite store (`tabelog/catalogue_store.py`, design D2):
  - schema and `user_version`;
  - `:memory:` when `data_dir` is unset;
  - directory creation;
  - a configuration error naming `UMAI_MCP_DATA_DIR` when the directory is not writable;
  - recreation on a version mismatch, with a warning log;
  - upsert, confirm, listing timestamps, children and cascade delete.

  Verify with unit tests using `tmp_path`:
  - entries survive close and reopen;
  - a wrong `user_version` is discarded with a warning;
  - a read-only directory fails;
  - a cascade delete removes the stations under a sub-area.
- [x] 3.2 Add `/data/` to `.gitignore` (design Risks). Verify with `git check-ignore data/catalogue.sqlite3`.

## 4. Location page parser

- [x] 4.1 Add `parsers/location_page.py` with `parse_location_page(page) -> LocationPage` (breadcrumb chain and children, codes taken from hrefs) and the selectors from task 1, exported as `SELECTORS` (design D4). Verify with unit tests on hand-written minimal HTML:
  - child links one level deeper are kept, and other links are ignored;
  - a sub-area filed under a city area (`A2701` → `A270202`) gets the right parent;
  - names are NFKC-normalised.
- [x] 4.2 Add a location-page synthesis step to `scripts/synthesize_fixture.py`, with generated names and codes. Synthesise fixtures for a prefecture, an area and a sub-area page from the task 1 captures into `tests/fixtures/html/`, and add syrupy snapshot tests. Verify:
  - `test_synthesize_fixture.py` covers the new step;
  - the snapshots pass;
  - `grep` finds none of the captured real names in the committed fixtures.
- [x] 4.3 Extend `parse_restaurant_list` to return the page's breadcrumb chain when present (design D5), and add the breadcrumb selector to its `SELECTORS` and to the synthesis step. Verify with an updated snapshot and a unit test on a list page without a breadcrumb.

## 5. Catalogue service

- [x] 5.1 Add `LocationCatalogue.children(prefecture, parent)` in `tabelog/catalogue.py` (design D3, D7). It fetches the page when the listing is missing or stale, records and confirms the children, evicts the children that are gone, and serialises expansions under a lock. Verify with unit tests on a `TabelogClient` over `httpx2.MockTransport` serving the synthetic fixtures, with a controllable clock:
  - a fresh listing sends no request;
  - a stale listing re-fetches;
  - a vanished child is evicted with its descendants;
  - two concurrent calls send one request;
  - a 404 evicts the parent;
  - access errors pass through and leave the store unchanged.
- [x] 5.2 Add `LocationCatalogue.resolve(prefecture, name, kind=None)` (design D6): match ranking, the 駅 stem and station preference, a best-first descent ranked on `・`-separated name parts, the fetch budget and an `incomplete` flag. Verify with unit tests for every resolution scenario in the `location-catalogue` spec:
  - a station by name;
  - full-width and half-width forms;
  - descending from cold;
  - budget 2 exhausted;
  - a known name costs zero requests.
- [x] 5.3 Add `check(query)`, `confirm(query, results)` and `evict(query)` (design D5, D7, D8). Verify with unit tests:
  - a fresh conflicting pair is rejected with `NotFoundError` and no request;
  - a stale conflicting pair passes;
  - an unknown code passes;
  - `confirm` adds unknown codes with parents and breadcrumb names;
  - zero results still confirm;
  - `evict` removes the deepest code and its descendants.

## 6. Search flow and tools

- [x] 6.1 Add `run_search(client, catalogue, prefecture, location, genre, sort) -> SearchOutcome` to `tabelog/search.py` (design D9). Verify with unit tests on the mock transport for every new scenario in the `restaurant-search` delta:
  - a station search path;
  - by codes, exactly one request;
  - a known wrong pair, with no request;
  - an unknown location is added on success;
  - a not-found answer evicts;
  - yakitori around 上野駅 by name;
  - a name plus codes is invalid;
  - a name not found reports `incomplete`.
- [x] 6.2 Change the lifespan to yield `AppContext(client, catalogue)` and open and close the store in it (design D10). Verify with `test_server.py`: startup with a `tmp_path` data dir creates `catalogue.sqlite3`, and an unwritable dir aborts startup with the configuration error.
- [x] 6.3 Add `tools/locations.py` (`find_locations`) and `tools/search.py` (`search_restaurants`), registered in `server.py`, with structured pydantic outputs, `TabelogError` as tool errors, and descriptions that ask for Japanese names and point to `find_locations` (design D10). Verify with in-memory MCP client tests: both tools are listed with enum schemas, the spec's tool scenarios pass, and an invalid genre returns an error result.
- [x] 6.4 Add `tests/live/test_catalogue_live.py` (`-m live`): resolve 上野駅 in `tokyo` from an empty catalogue and expect `R1157` under `A131101` / `A1311`, then search yakitori there with the solver on. Verify by running `mise run test -m live` against a local solver, and record the request count and time in the PR description.

## 7. Container and docs

- [x] 7.1 Update the `Dockerfile` to create `/data` owned by `app` and set `UMAI_MCP_DATA_DIR=/data`, and add the `umai-mcp-data` named volume to `compose.yaml` (design D12). Verify with `mise run docker:build` and `mise run compose:config`.
- [x] 7.2 Extend `scripts/smoke.py` to run the image with a temporary volume on `/data`, and check that `catalogue.sqlite3` exists after startup and that both tools are listed. Verify with `mise run docker:smoke IMAGE=umai-mcp:dev`.
- [x] 7.3 Update `AGENTS.md` (layout: `catalogue.py`, `catalogue_store.py`, `parsers/location_page.py` and `tools/`) and the README:
  - the data volume, including `docker run -i -v umai-mcp-data:/data` for stdio;
  - the two tools, with the Ebisu example;
  - that location data is learnt at runtime and never committed.

  Verify that both files mention these points.

## 8. Integration

- [x] 8.1 Run `mise run check` and `openspec validate add-location-catalogue --strict`, and verify that both pass.

## Workflow follow-up

- Link the PR to issue #14. Note there that the pre-baked data file and the crawl task were dropped by decision.
- Archive the change after review and merge.
