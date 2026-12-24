# Tasks

## 1. Research the open points

- [ ] 1.1 Check the endpoint for lunch, the other sort orders, the sub-genre codes (`cat1`..`cat3`) and the page cap, and record what each parameter does; revise D5 and the spec if one can be applied
- [ ] 1.2 Live test for an out-of-Japan box, an empty box and a page past the end (all `cnt="0"`, checked 2026-12-25), and for the box clamped at ±90/±180
- [ ] 1.3 Capture a map answer with `scripts/capture_fixture.py` (raw, gitignored) and check robots.txt for `/xml` again

## 2. Client and parser

- [ ] 2.1 `TabelogClient.fetch_map`: the map's XML answer, same pacing, cache, robots check and challenge detection; its log lines hold only the snapped path
- [ ] 2.2 `parsers/point_map.py` with `SELECTORS`, the synthesis step in `synthesize_fixture.py`, a synthetic fixture and a snapshot test

## 3. Search and tool

- [ ] 3.1 The snapped box (grid, widened outward) and the distance from the exact point, with tests that the path holds no given coordinate
- [ ] 3.2 `tabelog/point.py`: validation, request parameters (sort, budget, category, page), the empty area, the page past the end
- [ ] 3.3 `tools/point.py`: `search_around_point`, its description, the output schema and error mapping; no coordinate in any log or error
- [ ] 3.4 Keep the listed restaurants in `RestaurantMemory` (summaries with the absent fields)
- [ ] 3.5 Tests for every scenario, including the tool listing

## 4. Docs and checks

- [ ] 4.1 README: the tool, what the area is, and the privacy rule
- [ ] 4.2 Live test (opt-in): a point in Tokyo returns restaurants with no solver
- [ ] 4.3 Run `mise run check`, `openspec validate search-around-point --strict`, `mise run docker:build` and `mise run docker:smoke`
