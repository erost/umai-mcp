## 1. Capture the page

- [ ] 1.1 Capture a restaurant page with `scripts/capture_fixture.py` into the gitignored `tests/fixtures/raw/`; confirm the 店舗情報 table's markup and which labels the issue's fields have, and update D6 and the spec if a label differs

## 2. Parser

- [ ] 2.1 Add `RestaurantDetails` and `RestaurantReply` to the models, and `RestaurantNotFoundError` to `tabelog/errors.py`
- [ ] 2.2 Add `parsers/restaurant_page.py` with `SELECTORS`, `parse_restaurant_page` and the label-to-field mapping
- [ ] 2.3 Add the synthesis step to `scripts/synthesize_fixture.py`, a synthetic fixture in `tests/fixtures/html/`, and a parser test with a syrupy snapshot (extra rows, missing rows, not a restaurant page)

## 3. Memory and lookup

- [ ] 3.1 Add `Settings.restaurant_cache_ttl` (`UMAI_MCP_RESTAURANT_CACHE_TTL`, default 43200, `0` disables) with config tests
- [ ] 3.2 Add `tabelog/restaurants.py` (`RestaurantMemory`: TTL, limit, summaries and details) with tests, and put it in `AppContext` and the lifespan
- [ ] 3.3 Parse the `restaurant` argument (id or tabelog.com URL) and build the page path or the lookup path, with tests for valid and invalid values
- [ ] 3.4 Resolve an unseen id with `read_redirect("/tokyo/rstdtl/<id>/")`: a 404 becomes `RestaurantNotFoundError`; tests with `MockTransport` for redirect, 404, challenge, not a redirect

## 4. Tool

- [ ] 4.1 Add `tools/restaurant_details.py` with the call order of D4, register it in `server.py`, and extend the server instructions
- [ ] 4.2 Add `RestaurantFailure` and the `restaurant_not_found` mapping to `tools/errors.py`
- [ ] 4.3 Write the tool description as D7 says, with a test that it names `complete`, `partial`, "could not be retrieved", `tabelog_blocked` and `restaurant_not_found` and contains none of `Cloudflare`, `solver` or `challenge`
- [ ] 4.4 Tool tests for every scenario of `restaurant-details`: complete by id and by URL, partial, `tabelog_blocked`, not found (unknown id; listed then gone), unreachable not partial, repeat call with no request, partial retried, cache `0`, invalid values, the output schema

## 5. Searches

- [ ] 5.1 `run_search` remembers the restaurants of a successful search; tests for remembering, replacing, failed searches, and that no restaurant page is requested

## 6. Docs and checks

- [ ] 6.1 README: the tool, what `partial` means (in the description's words), and the `UMAI_MCP_RESTAURANT_CACHE_TTL` row; AGENTS.md layout; no mention of a solver or challenges beyond what is already there
- [ ] 6.2 Live test (opt-in): the id lookup of a known restaurant and of an unknown id, with no solver
- [ ] 6.3 Run `mise run check`, `openspec validate restaurant-details --strict`, `mise run docker:build` and `mise run docker:smoke`
