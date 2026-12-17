# Tasks

Implement after `search-without-solver` (PR #39) is merged: this change builds on its page choice, fallback and error codes.

## 1. Location model: cities and towns

- [x] 1.1 Add `LocationKind.CITY` and `LocationKind.TOWN`, the `CityCode` and `TownCode` types (`C` and digits), and `city`/`town` levels on `Location` (design D3, D6). Verify with `test_models.py`: `kind`, `code` and `name` for a city and for a town, and the existing levels unchanged.
- [x] 1.2 Add `city` and `town` to `SearchQuery` and `LocationInput`: exclusive with `area`/`sub_area`/`station`, a town requires a city, and `kind` is accepted only with a name (design D6). Verify with `test_models.py` cases for each rule, raising the invalid-query error before any request.
- [x] 1.3 Extend `top_page_path` and `list_page_path` to C paths, and add `parse_location_path` (design D6). Verify with `test_search.py`:
  - `/tokyo/C13114/` and `/tokyo/C13114/C36655/`, with and without genre and sort;
  - `parse_location_path` round-trips every path shape (A, A/A, A/A/R, C, C/C) and rejects `rstLst`, queries, locale prefixes and other prefectures.

## 2. Access layer: JSON and redirects

- [x] 2.1 Add `TabelogClient.fetch_json` (design D1). Verify with `test_client.py` using `httpx2.MockTransport`:
  - parsed data for a suggestion answer;
  - an empty `suggestResult`;
  - a challenge gives `ChallengeBlockedError` without calling the solver;
  - a non-JSON body gives `ParseError`;
  - pacing, the cache, robots.txt and `Accept-Language` are the same as `fetch_page`.
- [x] 2.2 Add `TabelogClient.read_redirect` (design D1). Verify with `test_client.py`:
  - a 302 to `…/tokyo/A1311/A131101/R1157/rstLst/?vs=1&sa=…` returns `/tokyo/A1311/A131101/R1157/` and the target isn't requested;
  - a 200, or a target off `tabelog.com`, gives `UpstreamError`;
  - a challenge gives `ChallengeBlockedError`;
  - pacing applies.
- [x] 2.3 Add synthetic JSON fixtures for suggestions under `tests/fixtures/` with generated names and ids that keep the real shapes: types, qualifier styles (prefecture, city, prefecture and city, line), and full-width and half-width brackets. Verify that no fixture holds a real tabelog.com answer and that `git status` shows nothing under `tests/fixtures/raw/`.

## 3. Resolver cache

- [x] 3.1 Add the `suggestions` and `places` tables to `catalogue_store.py`, without raising `SCHEMA_VERSION` (design D5), and delete any local `catalogue.sqlite3`. Verify with `test_catalogue_store.py`:
  - round trips for both tables;
  - lookup of `places` by normalised full name;
  - entries older than the maximum age count as missing;
  - the in-memory store works the same.

## 4. Resolver

- [x] 4.1 Implement `tabelog/resolver.py` steps 1 to 4: type mapping, prefecture drop, exact match with the optional kind, and redirects with the cap of 3 (design D2 to D4). Verify with `test_resolver.py` against the fixtures and a mock client, one test per `location-catalogue` scenario:
  - station by name: one suggestion request and one redirect;
  - same name in several prefectures;
  - city and town by name;
  - qualifier naming another prefecture: neither redirected nor listed;
  - match outside the prefecture;
  - full-width and half-width brackets;
  - kind narrows an ambiguous name;
  - kind doesn't complete names;
  - several towns with one name;
  - the same station name twice;
  - ambiguous across kinds;
  - nothing suggested;
  - no exact match among the suggestions;
  - more than 3 matches: no redirect.
- [x] 4.2 Wire the cache into the resolver (design D5). Verify with `test_resolver.py`:
  - a repeat lookup sends no request;
  - an alternative sent back with name and kind sends no suggestion request and at most one redirect;
  - a stale entry is fetched again.

## 5. Search by name

- [x] 5.1 In `run_search`, resolve names with the resolver instead of `catalogue.resolve`, accept `kind`, and search the resolved path. Turn `Ambiguous`/`NotFound` into typed errors that carry alternatives, without fetching a restaurant page. Skip `catalogue.check`/`confirm` for C codes. Verify with `test_search.py`, one test per `restaurant-search` scenario:
  - yakitori around a station;
  - kind narrows the name;
  - match outside the prefecture;
  - name not found;
  - ward without genre;
  - town with a genre and no solver (partial);
  - name and codes together;
  - kind without a name.
- [x] 5.2 Remove `other_matches` from `SearchOutcome` (design D2) and keep `location_name`, and document the change in the README's reply section. Verify with `test_search.py` and the output schema test: `other_matches` is gone, and `location_name` holds the requested name.

## 6. Tool: `kind`, typed errors and description

- [x] 6.1 Add the optional `kind` argument to `search_restaurants`, and update its description (design D8). Verify with `test_tools.py`: the listed schema has `kind` with the six values, and the description names `location_ambiguous`, `location_not_found`, asking the user, and sending back `name` and `kind`.
- [x] 6.2 Replace the coded error text with JSON payloads, one pydantic model per code (design D7). Verify with `test_tools.py` that each code's exact text matches the spec scenarios: network, 503, top page blocked, unknown codes (`alternatives: []`), ambiguous name, name not found, and invalid arguments (`fields: ["genre"]`). Also verify that no text contains `Cloudflare`, `solver`, a status number or a path, and that `structuredContent` is absent on errors.
- [x] 6.3 Update the README: name resolution and `kind`, the error codes and their fields, and cities and towns. Verify that the README examples match the specs' error texts.

## 7. Integration

- [x] 7.1 Add live tests (marked `live`): suggestions for 神谷町駅 and its redirect to `/tokyo/A1307/A130704/R2744/`; a search in `tokyo` by name `中野区` with the solver off; and a check of whether `Area1` suggestions appear and whether the suggestion API takes a limit. Record both answers in the design's open questions. Verify with `mise run test -m live`.
- [x] 7.2 Run `mise run check`. Verify lint, typecheck and tests pass with coverage at or above 90 %.

## Workflow follow-up

- Archive after `search-without-solver`: archiving earlier fails by design (design Context).
