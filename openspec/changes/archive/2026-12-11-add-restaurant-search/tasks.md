# Tasks

## 1. Query model and path building

- [x] 1.1 Add `InvalidQueryError` and `ParseError` to `tabelog/errors.py`, and widen the module docstring (design D5). Verify with `tests/unit/test_errors.py` cases asserting both are `TabelogError`s and that their messages include the path or query description.
- [x] 1.2 Add `Prefecture` (`StrEnum` of the 47 slugs with their two-digit codes), `Genre` (`StrEnum` of the 46 slugs in the design's URL anatomy) and `Sort` (`standard`, `ranking`, `review_count`, `new_open`) to `tabelog/models.py`, and add the frozen `SearchQuery` with the patterns and the location validator (design D2, D3). Verify with unit tests:
  - the 47 codes are `01`–`47` in the design's order;
  - `tokio` and each malformed prefecture, area and sub-area from the spec are rejected;
  - a sub-area without an area is rejected, as are an area or sub-area from another prefecture;
  - `osaka` / `A2701` / `A270202` is accepted;
  - `lunch`, `cond04-00-00` and `pizza/2` are not valid genres.
- [x] 1.3 Add `build_search_path(query)` in a new `tabelog/search.py`, with the sort parameter mapping (design D1), and `parse_query(fields)`, which validates raw fields and wraps pydantic validation failures in `InvalidQueryError`. Verify with parametrised unit tests for every path scenario in the spec, including the issue's example `/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1`, no query string for `standard`, and `Srt=D&SrtT=rvcn` / `Srt=D&SrtT=nod`. Also verify that every built path passes the client's `validate_path`.

## 2. Result-page parser

- [x] 2.1 Add `scripts/capture_fixture.py` (fetches a path through `TabelogClient` with settings from the environment, strips `<script>`, `<style>`, `<svg>`, `<iframe>`, `<noscript>` and the solver browser's GDPR consent dialog, and writes the HTML to `tests/fixtures/html/`). Capture the five fixtures from design D7. Verify that each file exists, has `<html lang="ja">`, and is under 400 KB (the remaining markup is tabelog's own: about 280–395 KB per list page).
- [x] 2.2 Add the `RestaurantSummary` and `SearchResults` models, and `parsers/restaurant_list.py` with `parse_restaurant_list(page)` (design D4). Verify with syrupy snapshot tests on each fixture, and with unit tests that:
  - the ranking fixture yields 20 restaurants in rank order 1, 2, 3…, without the promoted entry, with total 98;
  - the no-match fixture yields total 0 and no restaurants, despite its suggestions;
  - the not-found fixture raises `NotFoundError`;
  - `-` budgets become `None`;
  - a page with no count (for example the Cloudflare challenge fixture) raises `ParseError`;
  - a page with a positive total but no restaurant items raises `ParseError`.

## 3. Search function

- [x] 3.1 Add `search_restaurants(client, query)` to `tabelog/search.py` (design D6). Verify with unit tests on a real `TabelogClient` over `httpx2.MockTransport` serving the fixtures:
  - the request path equals `build_search_path(query)`, and exactly one request is made;
  - results come back for the ranking fixture;
  - a challenged response in mode `off` raises `ChallengeBlockedError` unchanged;
  - an invalid query raises `InvalidQueryError` with no request sent.
- [x] 3.2 Add `tests/live/test_search_live.py` (`-m live`): the issue's example and a standard-order search for `tokyo`/`A1302`/`udon`. Assert a positive total, at least one restaurant with id, name and an `https://tabelog.com/` URL, and rank 1 first for the ranking search. Verify by running `mise run test -m live` with `TABELOG_MCP_FLARESOLVERR_MODE=solve` against a local FlareSolverr.
- [x] 3.3 Update `AGENTS.md` (layout: `tabelog/search.py`, `parsers/restaurant_list.py`, `scripts/capture_fixture.py`) and the README's development notes on recapturing fixtures. Verify that both files mention them.

## 4. Integration

- [x] 4.1 Run `mise run check` (lint, strict typecheck, tests with ≥ 90 % coverage) and `openspec validate add-restaurant-search --strict`, and verify that both pass.

## Workflow follow-up

- Open a PR referencing issue #7 (`Closes #7`) so the issue closes on merge. After CI is green and the PR is merged, archive the change with `/opsx:archive`.
