# Proposal

## Why

After a search, the next question is almost always about one restaurant: is it open on Sunday, where exactly is it, how do I book, what does it cost. `search_restaurants` returns only the list summary, so the agent can only hand the user a link. Issue #36 asks for a tool that returns one restaurant's details, fetched on demand. A restaurant's page is usually answered with a Cloudflare challenge (checked 2026-12-17), so the full details are not always available, and the tool has to degrade to what a recent search already showed instead of failing. This change depends on `search-without-solver` (`status`, #33) and `exact-location-names` (typed JSON errors, #34), both archived.

## What Changes

- **New tool `get_restaurant_details`**: it takes a restaurant by tabelog id or by page URL, as a search result gives them, and fetches one page per call, only when called.
  - `status: "complete"`: the restaurant page was read, and its 店舗情報 table adds the details to the reply: address, opening hours, closing days, budget, phone, reservations and access, plus seats, private rooms, smoking, payment methods, service charge, parking, website and opening date when shown.
  - `status: "partial"`: the page could not be retrieved and the restaurant was in a recent search. The reply holds its search summary only, with no details fields and no note text.
  - Errors are typed JSON as for the other tools: `tabelog_blocked` (not seen in a recent search and the page could not be retrieved), `restaurant_not_found` (new), `invalid_query`, `tabelog_unreachable` and `tabelog_unavailable`.
  - The tool description says that `partial` means the full details could not be retrieved. It says nothing about why.
- **Searches remember their restaurants**: every successful `search_restaurants` keeps its restaurants' summaries in memory, so a partial reply has something to return. It still fetches no restaurant page.
- **Details are kept in memory** for `UMAI_MCP_RESTAURANT_CACHE_TTL` seconds (default 43200, 12 hours; `0` disables): asking again sends no request. A partial reply is never kept as details, so a later call tries again. Nothing is written to the catalogue's SQLite file.
- **A bare id resolves without a challenge**: `/<prefecture>/rstdtl/<id>/` redirects to the restaurant's page, and answers 404 for an unknown id, both unchallenged (checked 2026-12-18). So an id that no search showed is still fetchable, and `restaurant_not_found` is certain even without a solver. This replaces the issue's assumption that a missing id cannot be told from a challenged page.

## Capabilities

### New Capabilities
- `restaurant-details`: the `get_restaurant_details` tool, how a restaurant is identified, the details read from its page, complete and partial replies, errors, and the in-memory cache of details.

### Modified Capabilities
- `restaurant-search`: searches keep the restaurants they list for the details tool, and never fetch restaurant pages themselves.
- `tabelog-access`: a restaurant id is resolved to its page path through the redirect of its detail address, read without being followed.

## Impact

- Code:
  - `tools/restaurant_details.py` (new), registered in `server.py`; the server instructions mention it.
  - `tabelog/parsers/restaurant_page.py` (new): the 店舗情報 table to details, with `SELECTORS` and a synthesis step in `scripts/synthesize_fixture.py`.
  - `tabelog/restaurants.py` (new): the in-memory map of summaries and details, with its TTL; it goes in `AppContext`.
  - `tabelog/search.py`: `run_search` records the restaurants it returns.
  - `tabelog/errors.py` and `tools/errors.py`: a restaurant-not-found error and its code.
  - `tabelog/client.py`: no change expected; `read_redirect` already does what the id lookup needs.
  - `config.py`: `restaurant_cache_ttl`.
- Fixtures and tests: a synthetic restaurant page fixture with a syrupy snapshot, made from a capture kept in the gitignored `tests/fixtures/raw/`; tool, cache, search and access tests.
- Docs: the README's tool list and configuration table, and AGENTS.md's layout.
- Data: none stored on disk.
- Dependencies: none.
- Requests to tabelog.com: at most two per call (the id redirect, then the page), none when the restaurant is cached, none after a search.
