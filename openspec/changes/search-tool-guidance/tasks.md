# Tasks

## 1. Descriptions

- [ ] 1.1 `tools/search.py`: the `search_restaurants` description states its capabilities and limits (named place, its own genre slugs, lunch, station `radius`, the four sorts, budgets, `status`/`criteria`, page 1 `partial`), when a search belongs to `search_around_point`, and that genre values are not interchangeable; on `partial` and `tabelog_blocked` it tells the user what was not applied and offers `search_around_point` only with coordinates and only for genre, standard/ranking or dinner budget; no Cloudflare or solver
- [ ] 1.2 `tools/point.py`: the `search_around_point` description states its capabilities and limits (coordinates, `distance` 100–5000 m, `distance_m`, categories, genres from `list_genres`, `standard`/`ranking`, dinner budget; no lunch, radius or other sorts; a box, not a circle, not nearest first), when to use `search_restaurants` and when to ask the user, that its genres are not `search_restaurants` slugs, and that a search moved from `search_restaurants` is a box; drops the stale "which also takes a genre"; no Cloudflare, solver or challenge wording
- [ ] 1.3 `server.py`: `INSTRUCTIONS` names both search tools and routes a named place to `search_restaurants`, coordinates to `search_around_point`, and the point search's genre to `list_genres`

## 2. Tests

- [ ] 2.1 `tests/unit/test_tools.py`: assert the new `search_restaurants` description sentences and keep the forbidden-word checks
- [ ] 2.2 `tests/unit/test_point_tool.py`: assert the new `search_around_point` description sentences and keep the forbidden-word checks
- [ ] 2.3 `tests/unit/test_server.py`: assert the server instructions' routing line and forbidden words

## 3. Docs

- [ ] 3.1 README: align the tool summaries, "Around a point" and "Genres around a point" with the routing, capabilities and handover; no feature changes claimed

## 4. Verification

- [ ] 4.1 `npx --yes @fission-ai/openspec@2.1.1 validate search-tool-guidance --strict`
- [ ] 4.2 `mise run check` (or the unit tests and linters in the agent environment)
