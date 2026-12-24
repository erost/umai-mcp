# Proposal

## Why

Issue #38 asks for restaurants around a landmark (東京タワー). The research (see the issue) found that tabelog.com's suggestions know no landmark, that the only way to find one by name is a crawl of the prefecture's spot index, and that a person reaches a landmark only through links on station and prefecture pages. A crawl is heavy on the site and unreliable (popularity order shifts, a miss looks like "does not exist", the prefecture must already be known), so the server will not do it.

The caller can do the lookup instead. A model knows, or can find out, which station is nearest to a well-known landmark, and the server already searches around a station by name with a radius. What is missing is telling the model to do that.

## What Changes

- The `search_restaurants` description tells the model what to do for a landmark (a tower, temple, mall, park): choose the nearest station itself, from what it knows or by its own web search if it has one, or ask the user when unsure; then search that station by name with `kind` `station` and a `radius`. It does not pass the landmark's name as `location`.
- The description tells the model to say that the results are around the station, not the landmark.
- No new parameter, kind, error code, request or setting. A landmark name still fails as `location_not_found`, with no prose in the result.
- The `find_locations` description is unchanged.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `restaurant-search`: the tool description guides landmark searches.

## Impact

- `src/umai_mcp/tools/search.py`: the description text and its test.
- README: a line under the search section on landmarks.
- No request, model or output schema changes.
