## 1. Confirm tabelog.com's page limit

- [ ] 1.1 With a solver, request a list page past the last page, and page 100 of a large area, to see what tabelog.com answers (not found, empty list, or the last page) and its limit, and look for a page-size option on the list page's links and form (the size is assumed to be 20); set the default of `search_max_page`, and revise D5 and its scenario if the answer is the last page again

## 2. Query and paths

- [ ] 2.1 Add `Radius` (with its `LstRange` codes), `SearchQuery.page` and `radius`, and `SearchCriteria.radius`; validate a radius at a station only and a page in range, with `fields` naming the argument
- [ ] 2.2 Build the list path with the page segment and `LstRange`, after the sort parameters; update `needs_list_page`; unit tests for every path scenario
- [ ] 2.3 Add `Settings.search_max_page` (`UMAI_MCP_SEARCH_MAX_PAGE`) with config tests

## 3. Search

- [ ] 3.1 Fetch page 2 and later without the fallback, and report an empty or not-found page as an invalid `page` without evicting the location
- [ ] 3.2 Add `page` and `last_page` to `SearchOutcome` and the criteria's radius to the comparison, so a radius without a solver is `partial`
- [ ] 3.3 Search tests for every scenario: next page with and without a genre, page 1 default, out-of-range pages, nonexistent page, blocked page 2 with and without a solver, radius paths, radius without a station, unsupported radius, `last_page`

## 4. Tool

- [ ] 4.1 Add the `page` and `radius` arguments to `search_restaurants` with their schemas and the `page` and `radius` field names in `invalid_query`
- [ ] 4.2 Update the description (D8) and tests: listing, the output schema and its snapshot

## 5. Docs and checks

- [ ] 5.1 README: the new arguments and results, and the `UMAI_MCP_SEARCH_MAX_PAGE` row
- [ ] 5.2 Live test (opt-in, needs a solver): page 2 of an area differs from page 1, and a radius changes the total
- [ ] 5.3 Run `mise run check`, `openspec validate search-pagination-radius --strict`, `mise run docker:build` and `mise run docker:smoke`
