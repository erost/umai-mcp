# Proposal

## Why

Two common requests can't be expressed in a search today: "show me more", because only the first 20 results are returned, and "within 300 m of the station", because station searches always use the site's default radius of 800 m. Issue #37 asks for these and for a lunch meal mode and a budget; the issue allows splitting it, and the user agreed to split it in two. This change takes the two that only add URL parameters to the search as it is: pagination and the station radius. The lunch mode and the budget, which depend on each other, are a separate change. The URL structure is in the archived `add-restaurant-search` design: page `N` is a `/N/` path segment, and `LstRange` carries the radius (`SF` 300 m, `SG` 500 m, `SB` 1 km, `SC` 3 km, `SD` 5 km, `SE` 10 km; 800 m is the default and sends nothing).

## What Changes

- **`page`**: `search_restaurants` takes a page number, 1 by default. Page `N` is requested as `…/rstLst/<genre>/N/`, and the reply says which `page` it is and which is the `last_page`. One call still fetches one page: "more" is another call with the next page. The highest page is `UMAI_MCP_SEARCH_MAX_PAGE` (new; default is tabelog.com's own limit, confirmed first).
- **`radius`**: `search_restaurants` takes a radius in metres around a station (300, 500, 800, 1000, 3000, 5000 or 10000) and sends it as `LstRange`. A radius for a search that has no station is an invalid query. The radius is a search criterion: `criteria` reports it, and a search that could not apply it is `partial`.
- **Page 2 and later never fall back**: only a list page has them. When the list page cannot be retrieved, the search fails with `tabelog_blocked`. The top-page fallback would return page 1 under a page 2 request, and an agent asking for "more" would be shown the same restaurants again.
- **A page that does not exist** (past the last page, or answered "not found") is an invalid query with `fields: ["page"]`. It never removes the location from the catalogue.
- **Behaviour changes for existing clients**: none that break. Without the two arguments a search is as before. The reply gains `page` and `last_page`, and `criteria` gains `radius`.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `restaurant-search`:
  - searches take a `page` and a station `radius`;
  - results say their `page` and `last_page`;
  - page 2 and later need the list page and never fall back;
  - the radius is a criterion, so it can make a result partial;
  - the requirement "Only the first page of results is fetched" is renamed "One page of results is fetched per search".

## Impact

- Code:
  - `tabelog/models.py`: `SearchQuery` gains `page` and `radius`; `SearchCriteria` gains `radius`; a `Radius` enum.
  - `tabelog/search.py`: the list path (page segment, `LstRange`), `needs_list_page`, the fallback rules, `SearchOutcome.page` and `last_page`.
  - `tools/search.py`: the two arguments, the description, the `page` error field.
  - `config.py`: `search_max_page`.
- Tests: list path and criteria tests, tool tests per scenario, the output schema and its snapshot. A live test for the page limit, which needs a solver.
- Docs: the README's search section and configuration table.
- Dependencies: none.
- Requests to tabelog.com: still one per search (two when page 1 falls back); resolving a name is unchanged.
- Out of scope: the lunch mode and budget filters (the next change), `cond` filters, fetching several pages in one call, and new genres.
