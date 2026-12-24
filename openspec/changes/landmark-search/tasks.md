# Tasks

## 1. Research the open points

- [ ] 1.1 With a solver, check whether the filtered forms (`COND-…`, genre) of a spot and a premise answer, how their genre and budget parameters read, and whether a landmark's breadcrumb always names a station; revise D4 and the spec if a filter can be applied
- [ ] 1.2 Measure the spot index: pages per category, the order, and where `東京タワー`-like landmarks sit; revise the bound and the order in D3

## 2. Places

- [ ] 2.1 Add the `spot` and `premise` kinds, their codes and paths (`paths.py`), and the nearest station from the breadcrumb
- [ ] 2.2 Read a spot index page (a parser with `SELECTORS` and a synthesis step), with a synthetic fixture and snapshot
- [ ] 2.3 Keep landmarks in the catalogue and its store (format version), and learn premises from station pages

## 3. Resolution and search

- [ ] 3.1 Resolve unknown names through the spot index, bounded and in order (`UMAI_MCP_LANDMARK_MAX_PAGES`), with alternatives for several or none
- [ ] 3.2 Search around a landmark: its path, `PG` and the sort, the criteria it can't apply (genre, meal, budget) and the radius it rejects, the page past the end, the landmark named in the result
- [ ] 3.3 `search_restaurants` and `find_locations`: the kinds, the codes, the descriptions
- [ ] 3.4 Tests for every scenario, including the tool listing and the output schema

## 4. Docs and checks

- [ ] 4.1 README: landmarks, what is applied to them and the setting
- [ ] 4.2 Live test (opt-in): a known landmark resolves and its page lists restaurants without a solver
- [ ] 4.3 Run `mise run check`, `openspec validate landmark-search --strict`, `mise run docker:build` and `mise run docker:smoke`
