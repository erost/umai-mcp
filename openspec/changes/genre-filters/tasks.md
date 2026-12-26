# Tasks

## 0. Blocked

- [x] 0.1 `require-data-dir` (#76) is implemented and merged; this change does not start before

## 1. Reader and store

- [ ] 1.1 `parsers/genre_list.py` reads a category list (`<item name optval>`, skipping `0`) with `SELECTORS`, the synthesis step in `synthesize_fixture.py`, a synthetic fixture with generated names and a snapshot test
- [ ] 1.2 The client fetches a category list through the existing map path (same pacing, cache, robots check; a challenge is `tabelog_blocked`)
- [ ] 1.3 `GenreStore`: its own SQLite file `genres.sqlite3` in the data directory with a format version, each list with its fetch time; an in-memory store for tests

## 2. Crawl and settings

- [ ] 2.1 `UMAI_MCP_GENRE_MODE` (`startup` or `lazy`, no `off`), `UMAI_MCP_GENRE_MAX_AGE` (180 days) and `UMAI_MCP_GENRE_RETRY_INTERVAL` (1,800 s, not lower) in `Settings`
- [ ] 2.2 The crawl: breadth-first, one request at a time, saved per list, resumable, one at a time; started from the lifespan in `startup` mode and by the first genre use in `lazy` mode
- [ ] 2.3 Refresh of a stale list in the background; replace only on success
- [ ] 2.4 A failed list is skipped, marked failed in memory with its kind and time, logged, and the crawl goes on; nothing retries it on its own; a genre use fetches only the lists not stored or stale whose failure is older than the retry interval (a start always crawls); completeness is the six broad lists and every list they lead to stored (a stale one counts)
- [ ] 2.5 Tests with a mock transport for the order, the resume after an interruption, the modes, the ages, the failure and its retry

## 3. Resolution and tools

- [ ] 3.1 Resolution: NFKC exact match, the shallowest node of a name down one branch, ambiguity across branches, `genres_loading` while incomplete, the latest failure's kind once the crawl is over with failed lists
- [ ] 3.2 `search_around_point`: `genre`, the codes of its level, the category it sets, the disagreement error, the three errors, the page-2 check with the genre, and the `note` of a stale list
- [ ] 3.3 `tools/genres.py`: `list_genres` (a name in two branches listed for each), its description and the incomplete-list message; `server.py` registers it
- [ ] 3.4 Descriptions: `search_around_point` (list_genres, overlap, the 1,200 limit) and `list_genres`, with no solver or challenge wording
- [ ] 3.5 Tests for every scenario, including the tool listing (five tools)

## 4. Docs and checks

- [ ] 4.1 README: `genre`, `list_genres`, the three settings, the first-run crawl and its traffic, overlap and the 1,200 limit; AGENTS.md layout; `scripts/smoke.py` expects five tools
- [ ] 4.2 Live test (opt-in): the crawl reads a list at each level without a solver, a genre narrows a real box, and an unknown code is ignored by the site
- [ ] 4.3 Metrics (`prometheus-metrics`, #80, PR #81), whichever is implemented second adds the link: the crawl's task marks its reads `genre_crawl`, the `genres` store is in the store sizes, and `umai_mcp_genre_tree_complete` is exposed; if that change is not implemented yet, this item waits for it
