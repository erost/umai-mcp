# Proposal

## Why

Issue #87. `search_restaurants` and `search_around_point` can both answer "restaurants near X", but from different tabelog.com primitives: a place on the site's location tree, optionally with a station `radius`, and a snapped box around coordinates with `distance_m`. Their filters overlap (genre, sort, dinner budget), their genres do not (46 fixed slugs against Japanese names from the learnt tree), and "near a station" can be either, with different semantics.

Today the descriptions give only an input-based hint, and are stale or one-sided: `search_around_point` still says `search_restaurants` "also takes a genre", though the point search now takes one too; `search_restaurants` never mentions `search_around_point`; neither states what the other tool cannot do, when to ask the user which search they mean, or what to do when `search_restaurants` answers `status: partial` or `tabelog_blocked` and the requested criteria were not applied.

A model cannot know whether a solver is available before calling, so the routing must follow the request and the reply, not the deployment.

## What Changes

- **Routing guidance in the descriptions**: a name on tabelog.com's place tree (a station, area, city or town), lunch, a station radius or the `review_count`/`new_open` sorts → `search_restaurants`; coordinates, "near me", a landmark, an address or a shop → `search_around_point`; a place-tree name asked only as "near", where both fit → ask the user whether to search the place tree or the coordinates box.
- **Capabilities and limits stated**: `search_restaurants` (named places and codes, its own genre slugs, lunch, station `radius` 300–10000 m, `standard`/`ranking`/`review_count`/`new_open`, budget bands, `status`/`criteria`, page 1 may be `partial`); `search_around_point` (coordinates, `distance` 100–5000 m and `distance_m`, categories, Japanese genres from `list_genres`, `standard`/`ranking`, dinner budget; no lunch, no station radius, no other sorts; a box, not a circle, not nearest first).
- **Handover on the reply**: on `status: partial` the model tells the user which `criteria.requested` were not applied, and offers `search_around_point` only with coordinates and only for a genre, a `standard`/`ranking` sort or a dinner budget — never for `meal`, `radius`, `review_count` or `new_open`. On a blocked page 1 (`tabelog_blocked`) it tells the user the search failed and may offer the point search with coordinates; on a blocked page after the first it says that page could not be retrieved and offers to try again, with no point-search offer. A point search moves back to `search_restaurants` for a place-tree name, lunch, a station radius or the other sorts.
- **Separate vocabularies, said aloud**: the 46 slugs and the learnt Japanese tree stay separate (no mapping, no code coupling); both descriptions say their genre values are not interchangeable and are not converted, and `radius` and `distance` are different things.
- **Server instructions** carry the one-line routing rule.
- **Not in this change**: any change to search behaviour, filters, argument names, result models, caching or request counts; mapping the genre sets; lunch, radius or distance ordering on point search.

## Capabilities

### Modified Capabilities
- `restaurant-search`: the `search_restaurants` description's routing, limits and handover; the server instructions' routing.
- `point-search`: the `search_around_point` description's routing, limits, vocabulary and handover.

## Impact

- `src/umai_mcp/tools/search.py` and `tools/point.py` (description strings), `server.py` (instructions), their unit description tests, README.
- No new dependency; no request, cache, store or schema changes; no live test needed.
