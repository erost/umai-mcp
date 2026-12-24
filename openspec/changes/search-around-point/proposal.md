# Proposal

## Why

Issue #38 asks for restaurants around a landmark. Looking a landmark up by name on tabelog.com means crawling its spot index (heavy, unreliable), and a search around a station is only a coarse stand-in. The site's own map page has a better primitive: it lists the restaurants inside a bounding box (`/xml/rstmap?minLat=…&maxLat=…&minLon=…&maxLon=…`), 20, 50 or 100 at a time, with paging, a total, ranking, a budget and a coarse category. A spike (2026-12-25, plain requests, no solver) showed it answers each of these.

With coordinates the server needs no landmark lookup and no station: a model knows the coordinates of a famous landmark, or reads the user's from its host's location tool ("near me").

## What Changes

- **New tool `search_around_point`**: `latitude`, `longitude`, `distance` in metres (default 500), `page`, `sort` (standard or ranking), `budget_min`, `budget_max` and a coarse `category`. It returns the total, the restaurants of one page with their distance from the point, and `last_page`.
- **Privacy**: tabelog.com never sees the given point, only an area snapped outward to a coarse grid (0.0025°, about 250 m). Exact coordinates are not logged, not in an error, not in a cache key. A restaurant's distance is computed here, from the exact point.
- **Honest area**: the area searched is the snapped square that covers the circle, so `total` counts that square and a restaurant may be further than `distance`. Its `distance_m` says by how much.
- **Any coordinates**: the tool is not tied to the user's position. "Near me" uses the position a location tool gives; "near X" uses X's coordinates (a landmark, an address, a shop), from the model's knowledge or its own map or web search. The description says where to get them, to ask the user when there is no source, and never to guess; a station, area or city by name still goes to `search_restaurants`.
- Outside Japan the answer is a valid empty result (total 0), not an error.
- **Not in this change**: genre slugs, lunch, sorting by distance, other sort orders, a solver.

## Capabilities

### New Capabilities
- `point-search`: restaurants inside the area around a coordinate.

### Modified Capabilities
<!-- none: `search_restaurants` and its requirements are untouched -->

## Impact

- `tabelog/client.py` (one method for the map's XML answer), a new parser `parsers/point_map.py` with a synthetic fixture, `tabelog/point.py`, `tools/point.py`, README.
- No new dependency: the XML is read with selectolax like the pages.
- Relation to #69 (`landmark-guidance`): that proposal tells a model without coordinates to use a station. It can stay as the fallback, or close.
