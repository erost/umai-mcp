# Proposal

## Why

Finding restaurants is the server's core use, and on tabelog.com a search is just a URL: `https://tabelog.com/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1` is "udon in Tokyo / Nihonbashi, by ranking" (issue #7). Before any search tool can exist we need to know how those URLs are put together, written down, and a first search that turns a query into a list of restaurants. `TabelogClient.fetch_page` (issue #6) already gets the pages. Nothing builds search paths or reads list pages yet.

## What Changes

- Document the anatomy of tabelog.com restaurant-list URLs in `design.md`: the location path (prefecture, area, sub-area, station), the genre segment (slug or `RC` code), the `cond..` path filters, the `lunch` meal mode, pagination, and the query parameters for sorting (`Srt`, `SrtT`, `sort_mode`), budget (`LstCos`, `LstCosT`, `RdoCosTp`), and the other filters seen on the site. The design is based on pages fetched on 2026-12-08.
- Add a search prototype in `tabelog/` (no MCP tool) that takes a **reduced** set of parameters:
  - one of the 47 prefecture slugs, an optional area code and an optional sub-area code, whose first two digits must match the prefecture's code;
  - an optional genre from a fixed set of slugs seen on the site;
  - a sort order: standard (the site default), ranking, most reviews, or newly opened.

  It builds the Japanese search path, fetches the **first page only** through `TabelogClient.fetch_page`, and returns the total count plus the restaurants listed on that page: id, name, URL, rating, review count, dinner and lunch budget, and similar fields. Promoted entries are left out.
- Invalid queries fail before any request. An unknown location, which tabelog.com shows as a "page not found" page with status 200, is reported as not found. A page whose layout the parser doesn't recognise fails with a clear parse error, not with empty results.
- Add saved list pages as HTML fixtures with snapshot tests, and an opt-in live test (`-m live`) that runs a few real searches and checks the parser still matches the site.
- Out of scope: an MCP tool, pagination (later pages), keyword search, budget and `cond` filters, the `lunch` meal mode (documented as a candidate for its own MCP tool), station locations, and the planned location cache and genre catalogue. The design documents them for later changes.

## Capabilities

### New Capabilities
- `restaurant-search`: turning a search query (location, genre, sort) into a tabelog.com list request, and reading the restaurants and total count from the result page, including how invalid queries, unknown locations and unrecognised pages are reported.

### Modified Capabilities
None. Searches fetch through the existing `tabelog-access` behaviour unchanged.

## Impact

- **Code:**
  - new `src/tabelog_mcp/tabelog/search.py` (query → path, and the search function);
  - new `tabelog/parsers/restaurant_list.py`;
  - new models in `tabelog/models.py` (query, sort, restaurant summary, results);
  - new `InvalidQueryError` and `ParseError` in `tabelog/errors.py`;
  - a small `scripts/capture_fixture.py` that saves list pages as fixtures through `TabelogClient`.

  `client.py`, `server.py` and `tools/` don't change.
- **Dependencies:** none new. Parsing uses `selectolax` and `normalize_text`, which the project already has.
- **Tests:**
  - list-page fixtures (ranking, standard order, a small result set, no matches with suggested restaurants, and not found) in `tests/fixtures/html/`, with syrupy snapshots;
  - unit tests for path building and validation, using `httpx2.MockTransport` through the real client;
  - `tests/live/test_search_live.py`.
- **Cost:** every list page tested so far is challenged, so in `solve` mode one search takes about 20 s, almost all of it in FlareSolverr. Without a solver, search fails with `ChallengeBlockedError`.
- **Risk:** tabelog.com may change its list markup or URL scheme. The parse error and the live test make that visible instead of returning silently empty results.
