# Design

## D1. One rule, stated in both descriptions

The descriptions are what the model sees for each tool, and some clients show them without the server instructions; each description therefore states its own capabilities and limits and cross-references the other tool. `server.INSTRUCTIONS` repeats the rule in one line only, so it stays short. No new tool, prompt or resource is added.

The rule:

- a name on tabelog.com's place tree (a station, area, city or town), lunch, a station `radius`, or the `review_count`/`new_open` sorts → `search_restaurants`;
- coordinates (the user's position, a landmark, an address, a shop) → `search_around_point`;
- a name on tabelog.com's place tree asked only as "near" the user and both fit → ask the user whether to search tabelog.com's place tree or the coordinates box, naming the trade-off: place semantics and lunch/radius/other sorts against metres from the point, `distance_m`, and a box that includes restaurants beyond `distance`.

A landmark, an address or a shop is not a name on the place tree and goes straight to the coordinates, with no question.

## D2. The honest capability matrix

Each description lists what its tool can do and what it cannot:

- `search_restaurants`: a place on tabelog.com's tree by name or codes; its own 46 genre slugs; lunch; station `radius` 300–10000 m; `standard`, `ranking`, `review_count`, `new_open`; budget bands (dinner, or lunch with `meal`); 20 per page, 1,200 in all. Page 1 can be `partial` when requested criteria could not be applied; a page after the first can fail as `tabelog_blocked`.
- `search_around_point`: any coordinates; `distance` 100–5000 m; `distance_m`; six categories; Japanese genres from `list_genres`; `standard` and `ranking` only; dinner budget only; no lunch, no station radius, no `review_count`/`new_open`; the area is a snapped box around the point, not a circle, and results are not in distance order; its filters always apply, so it has no `status`/`criteria`.

## D3. Handover on `partial` and `tabelog_blocked`

The model cannot know whether a solver is available before a call; the reply is the signal. `status: partial` with `criteria.requested` next to `criteria.applied` says which criteria were lost. The descriptions tell the model to report that to the user, and that it may offer `search_around_point` only when it has coordinates and every missing criterion is one a point search supports: a genre (`list_genres` name), the `standard`/`ranking` sort, or a dinner budget. `meal`, `radius`, `review_count` and `new_open` cannot be recovered this way, so the model must not offer the point search for them.

`tabelog_blocked` covers two situations, and the model knows which one it is in because it asked for the page. A blocked page 1 (the top page could not be retrieved) is a failed search: the model tells the user the search failed, and may offer `search_around_point` when it has coordinates. A blocked page after the first is only the next page of a list the user has already seen; a point search is a different box in a different order and cannot continue that list, so the model tells the user that page could not be retrieved and offers to try again, without offering the point search.

A `search_restaurants` genre slug is never passed as `search_around_point`'s `genre`: the point search's names come from `list_genres`, and the model must resolve one or say it cannot.

Reverse handover: a point search moves back to `search_restaurants` for a name on tabelog.com's place tree (a station, area, city or town), lunch, a station radius or the `review_count`/`new_open` sorts. When a search is moved from `search_restaurants` to `search_around_point`, the model tells the user the results are a box around the point, not a circle, may include restaurants beyond `distance`, and are not nearest first.

## D4. Vocabularies stay separate

Decision (maintainer, 2026-12-26): the 46 fixed slugs of `search_restaurants` and the learnt Japanese tree behind `list_genres` stay separate. There is no mapping between them and no code coupling; either tool can change or go without disturbing the other's genre data. The descriptions therefore say the values are not interchangeable and never converted; `list_genres` keeps saying it is only for `search_around_point`. `genre`, `radius` and `distance` keep their names: `radius` is a station distance from the site's fixed values, `distance` is metres around a point.

## D5. Wording limits

`search_around_point` and `list_genres` descriptions name no challenge handling, Cloudflare or solver; `search_restaurants` names no Cloudflare or solver, and no cause for a partial result (the result never names one). Status, criteria and errors are described only by what the model sees.

Each description keeps its existing paragraphs and adds at most two short paragraphs of about 8 wrapped lines each, one sentence per capability: one for the route (including when to ask) and one for the other tool's limits and the handover. The existing guidance the model needs most (`location_ambiguous`, `partial`) stays in place before the additions, and the additions do not repeat the input schema's per-argument descriptions.

## D6. Tests

Unit tests assert the facts in the scenarios — tool names, limits, `status`/`partial` and the forbidden words — not exact sentences, so a later wording change does not fail a test. The server instructions get their own assertion. No HTTP request behaviour changes, so no fixture, snapshot or live test changes are needed.
