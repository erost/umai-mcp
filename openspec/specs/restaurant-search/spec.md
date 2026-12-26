# restaurant-search Specification

## Purpose

Defines how a restaurant search query (location, genre, sort order) becomes a tabelog.com list request, and how the restaurants and total count are read from the first page of results, including how invalid queries, unknown locations and unrecognised pages are reported.

## Requirements

### Requirement: Search location is a prefecture with optional area and sub-area
A search SHALL take a prefecture, which MUST be one of the 47 supported prefecture slugs (e.g. `tokyo`), an optional area code (`A` and 4 digits, e.g. `A1302`), an optional sub-area code (`A` and 6 digits, e.g. `A130204`) and an optional station code (`R` and 1 to 6 digits, e.g. `R1157`). A sub-area SHALL require an area, and a station SHALL require a sub-area. Before any request is sent, the system SHALL reject a query that breaks these rules with an invalid-query error.

#### Scenario: Prefecture only
- **WHEN** a search is made for prefecture `tokyo` with no area and no genre
- **THEN** the page requested is `/tokyo/`

#### Scenario: Prefecture, area and sub-area
- **WHEN** a search is made for prefecture `tokyo`, area `A1302` and sub-area `A130204`, with no genre
- **THEN** the page requested is `/tokyo/A1302/A130204/`

#### Scenario: Station
- **WHEN** a search is made for prefecture `tokyo`, area `A1311`, sub-area `A131101` and station `R1157`, with no genre
- **THEN** the page requested is `/tokyo/A1311/A131101/R1157/`

#### Scenario: Sub-area without area is rejected
- **WHEN** a search gives sub-area `A130204` but no area
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Station without sub-area is rejected
- **WHEN** a search gives prefecture `tokyo`, area `A1311` and station `R1157` but no sub-area
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Unknown prefecture is rejected
- **WHEN** a search gives prefecture `tokio`
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Malformed codes are rejected
- **WHEN** a search gives prefecture `Tokyo/../en`, or area `1302`, or sub-area `A13020`, or station `1157` or `R`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Location codes belong to the chosen prefecture
Each prefecture has a two-digit code (`01` Hokkaido to `47` Okinawa; `13` is Tokyo). An area code's first two digits SHALL equal the prefecture's code, and a sub-area code's first two digits SHALL equal the area's. The system SHALL NOT require a sub-area code to start with the full area code, because tabelog.com files some sub-areas under a city area with a different code. Before any request is sent, the system SHALL reject a query that breaks these rules with an invalid-query error.

#### Scenario: Sub-area filed under a city area is accepted
- **WHEN** a search is made for prefecture `osaka`, area `A2701` (Osaka city) and sub-area `A270202` (Namba), with no genre
- **THEN** the page requested is `/osaka/A2701/A270202/`

#### Scenario: Area from another prefecture is rejected
- **WHEN** a search gives prefecture `osaka` and area `A1302`
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Sub-area from another prefecture is rejected
- **WHEN** a search gives prefecture `tokyo`, area `A1302` and sub-area `A270202`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Genre comes from a supported set
A search SHALL accept an optional genre, which MUST be one of the supported genre slugs (for example `udon`, `ramen`, `sushi`, `izakaya`). On the list page, the system SHALL place the genre as the path segment after `rstLst/`, whatever the depth of the location: prefecture, area, sub-area or station. Before any request is sent, it SHALL reject any other value with an invalid-query error.

#### Scenario: Genre in the path
- **GIVEN** a solver is configured
- **WHEN** a search is made for prefecture `tokyo`, area `A1302` and genre `udon`
- **THEN** the page requested starts with `/tokyo/A1302/rstLst/udon/`

#### Scenario: Genre at every location depth
- **GIVEN** a solver is configured
- **WHEN** a search for genre `yakitori` is made for `tokyo`; for `tokyo` / `A1311`; for `tokyo` / `A1311` / `A131101`; and for `tokyo` / `A1311` / `A131101` / `R1157`
- **THEN** the pages requested start with `/tokyo/rstLst/yakitori/`, `/tokyo/A1311/rstLst/yakitori/`, `/tokyo/A1311/A131101/rstLst/yakitori/` and `/tokyo/A1311/A131101/R1157/rstLst/yakitori/` respectively

#### Scenario: Unsupported genre is rejected
- **WHEN** a search gives genre `lunch`, `cond04-00-00` or `pizza/2`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Sort orders use the site's own parameters
A search SHALL take one of four sort orders: `standard` (the default), `ranking`, `review_count` and `new_open`. On the list page, each SHALL be sent with the same query parameters as the matching sort link on tabelog.com. `standard` SHALL send no sort parameters. The top page SHALL always be requested without sort parameters.

#### Scenario: Ranking sort reproduces the issue's example
- **GIVEN** a solver is configured
- **WHEN** a search is made for prefecture `tokyo`, area `A1302`, genre `udon` and sort `ranking`
- **THEN** the page requested is `/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1`

#### Scenario: Standard sort has no query string
- **WHEN** a search is made with sort `standard`
- **THEN** the page requested has no query string

#### Scenario: Other sort orders
- **GIVEN** a solver is configured
- **WHEN** a search is made with sort `review_count` or `new_open`
- **THEN** the query string is `Srt=D&SrtT=rvcn` or `Srt=D&SrtT=nod` respectively

### Requirement: One page of results is fetched per search
A search SHALL fetch one page of results, the requested page, from the list page or, for page 1, the location's top page, through the server's tabelog.com access layer. It SHALL NOT fetch several pages in one call. A search given by codes SHALL send one request, or two when a challenged list page of page 1 falls back to the top page; only resolving a location name MAY send requests first, for suggestions and redirects.

#### Scenario: One request per search
- **WHEN** a search by codes matches more restaurants than fit on one page
- **THEN** exactly one page is fetched, and the result holds only the restaurants listed on it

#### Scenario: Access errors pass through
- **WHEN** fetching the search page fails with a network, upstream or not-found error
- **THEN** the search fails with the same error the access layer raised

#### Scenario: Another page is another call
- **WHEN** a search is made for page 2
- **THEN** exactly one page is fetched, the one for page 2, and page 1 is not requested

### Requirement: Search returns the listed restaurants and the total count
A search SHALL return the total number of matching restaurants reported by the page, and the restaurants within the range the page shows (`1~5 件を表示`), in page order, never more; all it lists when it shows no readable range. Each restaurant SHALL have its id, name and page URL and, when shown, its rating, review count, dinner and lunch budget, location text and genres. Missing values (such as `-`) SHALL be absent. Promoted entries without an id SHALL be left out. Text SHALL be NFKC-normalised.

#### Scenario: Results are returned
- **WHEN** a search for udon in `tokyo` / `A1302` sorted by `ranking` succeeds
- **THEN** the result has a total count greater than zero and at least one restaurant, each with an id, a name and a URL on `https://tabelog.com/`

#### Scenario: Page order is kept
- **WHEN** a ranking page lists restaurants ranked 1, 2 and 3
- **THEN** the result lists them in that order

#### Scenario: Promoted entries are skipped
- **WHEN** the page includes a promoted entry without a restaurant id
- **THEN** that entry is not in the result

#### Scenario: Missing values are absent
- **WHEN** a restaurant shows `-` as its dinner budget
- **THEN** its dinner budget is absent, not the text `-`

#### Scenario: No matches
- **WHEN** a valid search matches no restaurants, and the page shows a total of zero followed by restaurants it suggests instead
- **THEN** the result has a total count of zero and no restaurants

#### Scenario: Fewer matches than the page lists
- **WHEN** a list page shows `1~5 件を表示 / 全 5 件` and lists 15 restaurants
- **THEN** the result has a total of 5 and the first 5 restaurants, in page order

#### Scenario: A full page is unchanged
- **WHEN** a list page shows `1~20 件を表示 / 全 98 件` and lists 20 restaurants
- **THEN** the result has a total of 98 and all 20 restaurants

#### Scenario: A later page
- **WHEN** a list page shows `41~53 件を表示 / 全 53 件` and lists 13 restaurants
- **THEN** the result has all 13 restaurants

#### Scenario: No range shown
- **WHEN** a list page shows a total but no range, and lists 15 restaurants
- **THEN** the result has all 15 restaurants

#### Scenario: A range wider than the page lists
- **WHEN** a list page shows `21~40 件を表示 / 全 40 件` and lists 12 restaurants
- **THEN** the result has all 12 restaurants

#### Scenario: A range that cannot be read
- **WHEN** a list page shows a total and a range of `5~1 件を表示`, and lists 15 restaurants
- **THEN** the result has all 15 restaurants

### Requirement: Unknown locations are reported as not found
When tabelog.com answers a search with its "page not found" page, even with HTTP status 200, or with HTTP status 404, the search SHALL fail with a not-found error naming the requested path. The deepest location in the request, and everything under it, SHALL then be removed from the location catalogue.

#### Scenario: Unknown area
- **WHEN** a search is made for prefecture `tokyo` and area `A1399`, which does not exist
- **THEN** it fails with a not-found error

#### Scenario: Area and sub-area that don't belong together
- **WHEN** a search is made for prefecture `tokyo`, area `A1302` and sub-area `A131101`, which belongs to area `A1311`, and the catalogue does not know `A131101`
- **THEN** it fails with a not-found error

#### Scenario: Known location answered not found
- **GIVEN** the catalogue knows sub-area `A130299` under `A1302`
- **WHEN** a search for `tokyo` / `A1302` / `A130299` is answered "page not found"
- **THEN** it fails with a not-found error and `A130299` is no longer in the catalogue

### Requirement: Unrecognised result pages fail clearly
When a fetched page is neither a restaurant list nor a "page not found" page, the search SHALL fail with a parse error naming the requested path. It SHALL NOT return empty results.

#### Scenario: Changed markup
- **WHEN** the fetched page has no result count and no restaurant list
- **THEN** the search fails with a parse error, not with zero results

### Requirement: Pairs the catalogue knows to be wrong fail without a request
Before any request is sent, a search SHALL fail with a not-found error when the catalogue has a location in it confirmed within the maximum age, but under a different parent than the one requested. A location the catalogue doesn't know, or knows only from a stale entry, SHALL be sent to tabelog.com.

#### Scenario: Known wrong pair
- **GIVEN** the catalogue confirmed sub-area `A131101` under area `A1311` yesterday
- **WHEN** a search is made for `tokyo`, area `A1302` and sub-area `A131101`
- **THEN** it fails with a not-found error and no request is sent

#### Scenario: Unknown location goes to the site
- **GIVEN** the catalogue does not know area `A1330`
- **WHEN** a search is made for `tokyo` and area `A1330`
- **THEN** the page `/tokyo/A1330/` is requested, and `A1330` is added to the catalogue if the page is a restaurant list

### Requirement: Successful searches confirm their location
When a search returns a restaurant list, from a list page or a top page, the system SHALL mark each requested location as confirmed now, adding it to the catalogue if it was unknown. A list with zero matching restaurants SHALL count as success. Confirmation SHALL use only the fetched page and SHALL NOT send any other request.

#### Scenario: Zero results keep the location
- **GIVEN** the catalogue knows sub-area `A130204`
- **WHEN** a search for tapioca in `tokyo` / `A1302` / `A130204` returns 「全0件」
- **THEN** `A130204` stays in the catalogue and its confirmation time is updated

#### Scenario: Top page confirms the location
- **GIVEN** the catalogue does not know station `R1528`
- **WHEN** a search for `tokyo` / `A1303` / `A130302` / `R1528` with no genre returns the top page's restaurants
- **THEN** `R1528` is in the catalogue, confirmed now

### Requirement: Search location can be given by name
A search SHALL accept, instead of area, sub-area and station codes, a prefecture, a Japanese location name and an optional kind. The name SHALL be resolved exactly, through tabelog.com's suggestions, and the search SHALL use the resolved place's path. When the name is ambiguous or not found, the search SHALL fail without fetching a restaurant page. A search that gives both a name and codes, or a kind without a name, SHALL fail as an invalid query.

#### Scenario: Yakitori around a station
- **GIVEN** `上野駅` resolves in `tokyo` to station `R1157` under `A1311` / `A131101`
- **AND** a solver is configured
- **WHEN** a search is made for yakitori in `tokyo` with location name `上野駅`
- **THEN** the page requested starts with `/tokyo/A1311/A131101/R1157/rstLst/yakitori/`

#### Scenario: Kind narrows the name
- **WHEN** a search is made in `hiroshima` with location `府中町` and kind `sub_area`
- **THEN** the page requested is `/hiroshima/A3401/A340105/`

#### Scenario: Match outside the prefecture
- **WHEN** a search is made in `tokyo` with location `本町駅`, which only exists in Osaka
- **THEN** no restaurant page is fetched, and the search fails as not found

#### Scenario: Name and codes together
- **WHEN** a search gives location name `上野駅` and area `A1311`
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Kind without a name
- **WHEN** a search gives area `A1311` and kind `area`
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Name not found
- **WHEN** a search is made in `tokyo` with a location name that no suggested place matches
- **THEN** it fails as not found, without fetching a restaurant page, and lists the remaining suggestions as alternatives

### Requirement: The search_restaurants tool runs a search
The server SHALL offer an MCP tool `search_restaurants` with a prefecture, a location (codes, or a name with an optional kind), and an optional genre, sort order, meal, budget range, page and station radius. It SHALL return the status, the criteria, the total, the page and last page, the restaurants and the location searched, with codes and names. Every failure SHALL be a tool error with an error code.

#### Scenario: Tool search
- **WHEN** `search_restaurants` is called with prefecture `tokyo`, location `上野駅` and genre `yakitori`
- **THEN** the result holds the status, the criteria, the total count, page 1 and the last page, the restaurants of the first page, and the location searched: station `R1157` 上野駅 in sub-area `A131101` and area `A1311`

#### Scenario: Tool error
- **WHEN** `search_restaurants` is called with genre `pizza/2`, which is not a genre slug
- **THEN** no request is sent, and the tool call returns an error whose text is `{"error": "invalid_query", "fields": ["genre"]}`

#### Scenario: Tool search at lunch
- **GIVEN** a solver is configured
- **WHEN** `search_restaurants` is called with location `上野駅`, meal `lunch` and an upper budget of 2000
- **THEN** the result's `criteria.requested` has meal `lunch` and `budget_max` 2000

### Requirement: Searches without genre or sort use the location's top page
A search for page 1 with no genre, no meal, no budget, no radius and the `standard` sort SHALL fetch the location's top page: the location path with no `rstLst/` segment and no query string, at every depth (prefecture, area, sub-area, station). It SHALL NOT need a solver, and it SHALL be reported as complete.

#### Scenario: Station without genre
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made for `tokyo` / `A1303` / `A130302` / `R1528` with no genre and the `standard` sort
- **THEN** exactly one page is requested, `/tokyo/A1303/A130302/R1528/`
- **AND** the result holds the location's total and the restaurants listed on that page

#### Scenario: Top page at every depth
- **GIVEN** the solver mode is `off`
- **WHEN** a search with no genre and the `standard` sort is made for `tokyo`; for `tokyo` / `A1303`; and for `tokyo` / `A1303` / `A130302`
- **THEN** the pages requested are `/tokyo/`, `/tokyo/A1303/` and `/tokyo/A1303/A130302/` respectively

### Requirement: Without a solver, a search needing a list page uses the top page
When a search for page 1 has a genre, a sort other than `standard`, a meal, a budget or a radius other than the default, and the solver mode is `off`, the system SHALL NOT request the list page. It SHALL fetch the location's top page instead, with one request, and report the result as partial.

#### Scenario: Genre and ranking without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made for `tokyo` / `A1303` / `A130302` / `R1528` with genre `yakitori` and sort `ranking`
- **THEN** no `rstLst` page is requested, and exactly one page is requested: `/tokyo/A1303/A130302/R1528/`
- **AND** the result is partial

#### Scenario: Sort only without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made for `tokyo` / `A1303` with no genre and sort `review_count`
- **THEN** the page requested is `/tokyo/A1303/`, with no query string, and the result is partial

#### Scenario: Radius without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made around station `R1157` within 300 m
- **THEN** the page requested is the station's top page, with no query string, and the result is partial

#### Scenario: Lunch and budget without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made in `tokyo` / `A1303` at lunch with an upper budget of 2000
- **THEN** the page requested is `/tokyo/A1303/`, with no query string, and the result is partial

### Requirement: A failed solve falls back to the top page
When the list page of a search for page 1 fails with a challenge-blocked error while a solver is configured, the system SHALL fetch the location's top page and report the result as partial. A search SHALL send at most two requests for its results, and the second only after a challenge-blocked list page of page 1. Not-found, upstream, network and parse errors SHALL NOT trigger the fallback.

#### Scenario: Solver fails
- **GIVEN** the solver mode is `solve` and the solver fails, times out, or does not get past the challenge
- **WHEN** a search is made for `tokyo` / `A1303` / `A130302` / `R1528` with genre `yakitori`
- **THEN** the list page is tried first, then `/tokyo/A1303/A130302/R1528/` is requested
- **AND** the result is partial and holds the restaurants of the top page

#### Scenario: Not found is not a fallback
- **GIVEN** the solver mode is `solve`
- **WHEN** the list page of a search is answered "page not found"
- **THEN** the search fails with a not-found error, and the top page is not requested

#### Scenario: Top page challenged too
- **GIVEN** the solver mode is `off`, or the solver fails
- **WHEN** the top page requested by a search is challenged
- **THEN** the search fails with a challenge-blocked error, and no further request is sent

### Requirement: Search outcome reports requested and applied criteria
Every search result SHALL include `criteria`, with `requested` and `applied`, each holding a `genre`, a `sort`, a `meal`, a `budget_min`, a `budget_max` and a `radius` (each absent when not given). It SHALL also include `status`: `complete` when `applied` equals `requested`, `partial` otherwise. The result SHALL NOT carry a note or name the cause. The total SHALL count the restaurants matching the applied criteria. The page is not a criterion.

#### Scenario: Complete search
- **GIVEN** a solver is configured and works
- **WHEN** a search is made with genre `yakitori` and sort `ranking`
- **THEN** `status` is `complete`, and `criteria.requested` and `criteria.applied` are both genre `yakitori` and sort `ranking`

#### Scenario: Partial search
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made for `tokyo` / `A1303` / `A130302` / `R1528` with genre `yakitori` and sort `ranking`
- **THEN** `status` is `partial`, `criteria.requested` is genre `yakitori` and sort `ranking`, and `criteria.applied` is no genre and sort `standard`
- **AND** the total is the number of restaurants of the location, not of yakitori restaurants

#### Scenario: Plain search
- **WHEN** a search is made with no genre and the `standard` sort, and succeeds
- **THEN** `status` is `complete`, and `criteria.requested` and `criteria.applied` are both no genre and sort `standard`

#### Scenario: Radius is reported
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made around a station within 300 m
- **THEN** `status` is `partial`, `criteria.requested.radius` is 300 and `criteria.applied.radius` is absent

#### Scenario: Meal and budget are reported
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made at lunch with an upper budget of 2000
- **THEN** `status` is `partial`, `criteria.requested` has meal `lunch` and `budget_max` 2000, and `criteria.applied` has neither

### Requirement: Degraded searches are logged with their cause
When a search falls back to the top page, the system SHALL log a warning naming the search's location path and the cause: `solver_off`, `solver_failed` or `still_challenged`. The cause SHALL NOT appear in the search result.

#### Scenario: Fallback without a solver is logged
- **GIVEN** the solver mode is `off`
- **WHEN** a search with genre `yakitori` falls back to the top page
- **THEN** a warning with cause `solver_off` is logged to stderr

#### Scenario: Fallback after a failed solve is logged
- **GIVEN** the solver mode is `solve`
- **WHEN** the solver returns another challenge and the search falls back to the top page
- **THEN** a warning with cause `still_challenged` is logged

### Requirement: Failed searches are reported with error codes
When `search_restaurants` fails, the tool SHALL return an error result whose text is a JSON object with an `error` field holding a stable code, and only the fields that code defines. It SHALL contain no prose and SHALL NOT mention Cloudflare, the solver, HTTP statuses or paths. The codes SHALL be `tabelog_unreachable`, `tabelog_unavailable`, `tabelog_blocked`, `location_not_found`, `location_ambiguous` and `invalid_query`. The details SHALL be logged.

#### Scenario: Network failure
- **WHEN** tabelog.com cannot be reached during a search
- **THEN** the tool returns an error whose text is `{"error": "tabelog_unreachable"}`

#### Scenario: Server error
- **WHEN** tabelog.com answers a search with status 503
- **THEN** the tool returns an error whose text is `{"error": "tabelog_unavailable"}`

#### Scenario: Blocked even on the top page
- **WHEN** a search's top page is challenged
- **THEN** the tool returns an error whose text is `{"error": "tabelog_blocked"}`

#### Scenario: Unknown location
- **WHEN** a search is made by codes for a location that tabelog.com answers "page not found"
- **THEN** the tool returns an error whose text is `{"error": "location_not_found", "alternatives": []}`

#### Scenario: Ambiguous name
- **WHEN** a search is made in `tokyo` with location `本町`
- **THEN** no restaurant page is fetched, and the tool returns an error whose `error` is `location_ambiguous` and whose `alternatives` include `{"name": "本町(東京都 中野区)", "kind": "town"}`

#### Scenario: Name not found
- **WHEN** a search is made in `tokyo` with location `ほげほげ`
- **THEN** the tool returns an error whose text is `{"error": "location_not_found", "alternatives": []}`

#### Scenario: Invalid arguments
- **WHEN** a search gives genre `pizza/2`
- **THEN** the tool returns an error whose text is `{"error": "invalid_query", "fields": ["genre"]}`

### Requirement: Searches can target cities and towns
A location name that resolves to a city or ward, or to a town, SHALL be searched at that place's path (`/<prefecture>/C<digits>/` or `/<prefecture>/C<digits>/C<digits>/`). The page choice, fallback, criteria and status SHALL follow the same rules as for areas, sub-areas and stations.

#### Scenario: Ward without genre
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made in `tokyo` with location `中野区` and no genre
- **THEN** the page requested is `/tokyo/C13114/`, and the result is complete

#### Scenario: Town with a genre and no solver
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made in `tokyo` with location `本町(東京都 中野区)` and genre `yakitori`
- **THEN** the page requested is `/tokyo/C13114/C36655/`, and the result is partial

### Requirement: The tool description guides the model to ask
The `search_restaurants` tool description SHALL tell the model that, on `location_ambiguous` or `location_not_found`, it asks the user which place they mean, or for the prefecture, and doesn't pick one itself. It SHALL tell the model to send an alternative back with both its `name` and its `kind`.

#### Scenario: Listed tool
- **WHEN** a client lists the server's tools
- **THEN** the description of `search_restaurants` names `location_ambiguous`, `location_not_found`, asking the user, and sending back `name` and `kind`

### Requirement: Searched restaurants are remembered for their details
A successful search SHALL keep each restaurant it lists, with its summary, in memory for the restaurant cache TTL (`UMAI_MCP_RESTAURANT_CACHE_TTL`, default 12 hours), so that `get_restaurant_details` can return it when its page cannot be retrieved. A later search listing the same restaurant SHALL replace its summary. Failed searches SHALL remember nothing.

#### Scenario: Search remembers its results
- **WHEN** a search lists restaurant `13009310`
- **THEN** `get_restaurant_details` for `13009310` can return that summary without any request for it

#### Scenario: Later search replaces the summary
- **WHEN** a second search lists `13009310` with a different rating
- **THEN** the details tool's summary for it has the newer rating

#### Scenario: Failed search
- **WHEN** a search fails
- **THEN** no restaurant from it is remembered

### Requirement: Searches never fetch restaurant pages
A search SHALL NOT request any restaurant's page, whatever the number of results. Restaurant pages are requested only by `get_restaurant_details`.

#### Scenario: No prefetch
- **WHEN** `search_restaurants` returns a page of 20 restaurants
- **THEN** the requests it sent were for list or top pages and location lookups, none for a restaurant's page

### Requirement: Searches take a page number
A search SHALL take a page number, 1 by default, up to the configured maximum (`UMAI_MCP_SEARCH_MAX_PAGE`). Page 1 SHALL be requested as before, and page `N` from 2 SHALL be requested as the list path with a `/N/` segment after the genre (`/tokyo/A1302/rstLst/udon/2/`, or `/tokyo/A1302/rstLst/2/` without a genre), before the query string. A page that is not an integer from 1 up to the maximum SHALL fail as an invalid query naming `page`, before any request. Results hold 20 restaurants per page.

#### Scenario: Next page with a genre
- **GIVEN** a solver is configured
- **WHEN** a search is made for udon in `tokyo` / `A1302` with page 2
- **THEN** the page requested is `/tokyo/A1302/rstLst/udon/2/`

#### Scenario: Next page without a genre
- **GIVEN** a solver is configured
- **WHEN** a search is made in `tokyo` / `A1302` with page 3 and sort `ranking`
- **THEN** the page requested is `/tokyo/A1302/rstLst/3/?Srt=D&SrtT=rt&sort_mode=1`

#### Scenario: Page 1 is the default
- **WHEN** a search is made with no page, and again with page 1
- **THEN** both request the same page, with no page segment

#### Scenario: Page out of range
- **WHEN** a search gives page 0, `-1`, `1.5` or a page above the maximum
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["page"]`

#### Scenario: Page that does not exist
- **GIVEN** a solver is configured
- **WHEN** a search asks for a page the list page answers "not found" for, or that lists no restaurants
- **THEN** it fails as an invalid query whose fields are `["page"]`, and the location stays in the catalogue

### Requirement: Results say their page and the last page
Every search result SHALL include `page`, the page it holds, and `last_page`, the highest page a search can ask for with these criteria: the total divided by 20, rounded up, and no more than the maximum, and at least 1.

#### Scenario: Middle page
- **WHEN** page 2 of a search with a total of 95 restaurants succeeds
- **THEN** the result has `page` 2 and `last_page` 5

#### Scenario: Few results
- **WHEN** a search with a total of 7 succeeds
- **THEN** the result has `page` 1 and `last_page` 1

#### Scenario: Limited by the maximum
- **GIVEN** the maximum page is 60
- **WHEN** a search with a total of 5,000 succeeds
- **THEN** the result has `last_page` 60

### Requirement: Page 2 and later never fall back to the top page
Only a list page has pages after the first. When the list page of page 2 or later cannot be retrieved because it was challenged and could not be solved, whether the solver is off or fails, the search SHALL fail with a challenge-blocked error. It SHALL NOT request the top page or return restaurants of another page.

#### Scenario: Page 2 without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a search is made for `tokyo` / `A1303` with page 2
- **THEN** no page is requested for the top page, and the tool returns an error whose text is `{"error": "tabelog_blocked"}`

#### Scenario: Page 2 and the solver fails
- **GIVEN** the solver mode is `solve` and the solver fails
- **WHEN** a search is made with page 2
- **THEN** the list page is tried once, nothing else is requested, and the tool returns `{"error": "tabelog_blocked"}`

### Requirement: Station searches take a radius
A search at a station SHALL take a radius in metres: 300, 500, 800, 1000, 3000, 5000 or 10000. 800 is the site's default and SHALL send nothing. The others SHALL be sent as the site's own links send them, `LstRange` with `SF` (300), `SG` (500), `SB` (1000), `SC` (3000), `SD` (5000) or `SE` (10000), after the sort parameters. A radius that does not fit the search SHALL be rejected, as `A radius that does not fit the place is rejected early` says.

#### Scenario: 300 m around a station
- **GIVEN** a solver is configured
- **WHEN** a search is made around station `R1157` within 300 m
- **THEN** the query string of the page requested carries `LstRange=SF`

#### Scenario: The default radius
- **WHEN** a search is made around a station with radius 800
- **THEN** the query string has no `LstRange`, and it is requested as a search with no radius

#### Scenario: Radius with a sort
- **GIVEN** a solver is configured
- **WHEN** a search is made around station `R1157` within 1000 m with sort `ranking`
- **THEN** the page requested ends `?Srt=D&SrtT=rt&sort_mode=1&LstRange=SB`

#### Scenario: Radius without a station
- **WHEN** a radius is given for an area search
- **THEN** no request is sent, and the tool returns an error whose text is `{"error": "invalid_query", "fields": ["radius"]}`

#### Scenario: Unsupported radius
- **WHEN** a search around a station gives radius 400
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["radius"]`

### Requirement: Searches can be limited to lunch
A search SHALL take a meal, `lunch`, or none. Lunch SHALL be requested as a `lunch/` segment right after `rstLst/` and before the genre, as the site's own links write it (`/tokyo/A1302/rstLst/lunch/udon/`, `/tokyo/A1302/rstLst/lunch/`). Any other value SHALL fail as an invalid query naming `meal`, before any request. `lunch` SHALL NOT be a genre.

#### Scenario: Lunch with a genre
- **GIVEN** a solver is configured
- **WHEN** a search is made for udon in `tokyo` / `A1302` at lunch
- **THEN** the page requested starts with `/tokyo/A1302/rstLst/lunch/udon/`

#### Scenario: Lunch without a genre
- **GIVEN** a solver is configured
- **WHEN** a search is made in `tokyo` / `A1302` at lunch with no genre
- **THEN** the page requested starts with `/tokyo/A1302/rstLst/lunch/`

#### Scenario: Lunch with a later page
- **GIVEN** a solver is configured
- **WHEN** a search at lunch for udon in `tokyo` / `A1302` asks for page 2
- **THEN** the page requested starts with `/tokyo/A1302/rstLst/lunch/udon/2/`

#### Scenario: Another meal
- **WHEN** a search gives meal `dinner`
- **THEN** no request is sent, and the tool returns an error whose text is `{"error": "invalid_query", "fields": ["meal"]}`

#### Scenario: Lunch is not a genre
- **WHEN** a search gives genre `lunch`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["genre"]`

### Requirement: Lunch searches use the lunch ranking
When a search is at lunch and its sort is `ranking`, the sort parameters SHALL be the lunch ranking's, `Srt=D&SrtT=rtl&sort_mode=1`, as the site's lunch links send them. The other sorts SHALL be sent as without a meal.

#### Scenario: Lunch ranking
- **GIVEN** a solver is configured
- **WHEN** a search at lunch for udon in `tokyo` / `A1302` is made with sort `ranking`
- **THEN** the page requested is `/tokyo/A1302/rstLst/lunch/udon/?Srt=D&SrtT=rtl&sort_mode=1&LstCos=0&LstCosT=0&RdoCosTp=1`

#### Scenario: Other sorts at lunch
- **GIVEN** a solver is configured
- **WHEN** a search at lunch is made with sort `review_count`
- **THEN** the query string is `Srt=D&SrtT=rvcn&LstCos=0&LstCosT=0&RdoCosTp=1`

### Requirement: Searches can be limited to a budget range
A search SHALL take a lower and an upper budget, in yen, each none or one of the site's bands. When either is given, the query string SHALL carry `LstCos` (the lower band's number, `0` for none), `LstCosT` (the upper band's number, `0` for none) and `RdoCosTp`: `2` for the dinner budget, or `1` when the search is at lunch. The budget SHALL come after the sort parameters and before the radius.

#### Scenario: Dinner budget up to ¥5,000
- **GIVEN** a solver is configured
- **WHEN** a search in `tokyo` / `A1302` is made with an upper budget of 5000
- **THEN** the query string is `LstCos=0&LstCosT=5&RdoCosTp=2`

#### Scenario: Lunch budget range
- **GIVEN** a solver is configured
- **WHEN** a search at lunch is made with a lower budget of 1000 and an upper budget of 2000
- **THEN** the page requested is `/tokyo/A1302/rstLst/lunch/?LstCos=1&LstCosT=2&RdoCosTp=1`

#### Scenario: Budget with a sort and a radius
- **GIVEN** a solver is configured
- **WHEN** a search around station `R1157` within 1000 m is made with sort `ranking` and an upper budget of 3000
- **THEN** the query string is `Srt=D&SrtT=rt&sort_mode=1&LstCos=0&LstCosT=3&RdoCosTp=2&LstRange=SB`

### Requirement: A lunch search has no budget limit unless asked
A search at lunch with no budget SHALL carry `LstCos=0&LstCosT=0&RdoCosTp=1`, so that it lists every lunch restaurant. The site's own `lunch/` page for a place with no genre and no query string is limited to ¥2,000, and a search SHALL NOT inherit that limit.

#### Scenario: Lunch without a budget
- **GIVEN** a solver is configured
- **WHEN** a search at lunch is made in `tokyo` / `A1302` with no genre, no sort and no budget
- **THEN** the page requested is `/tokyo/A1302/rstLst/lunch/?LstCos=0&LstCosT=0&RdoCosTp=1`

#### Scenario: Lunch with a genre and no budget
- **GIVEN** a solver is configured
- **WHEN** a search at lunch for udon in `tokyo` / `A1302` is made with no sort and no budget
- **THEN** the page requested is `/tokyo/A1302/rstLst/lunch/udon/?LstCos=0&LstCosT=0&RdoCosTp=1`

### Requirement: Budgets are the site's bands
A budget amount SHALL be one of 1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000, 15000, 20000, 30000, 40000, 50000, 60000, 80000 or 100000, whose band numbers are 1 to 16 in that order. Any other amount, or a lower budget above the upper one, SHALL fail as an invalid query naming the fields at fault, before any request. The amount SHALL NOT be rounded to a band.

#### Scenario: Band numbers
- **WHEN** a search gives a lower budget of 8000 and an upper budget of 100000
- **THEN** the query string carries `LstCos=7` and `LstCosT=16`

#### Scenario: Amount that is not a band
- **WHEN** a search gives an upper budget of 4500
- **THEN** no request is sent, and the tool returns an error whose text is `{"error": "invalid_query", "fields": ["budget_max"]}`

#### Scenario: Range the wrong way round
- **WHEN** a search gives a lower budget of 5000 and an upper budget of 3000
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["budget_min", "budget_max"]`

### Requirement: The tool description guides meal and budget
The `search_restaurants` tool description SHALL tell the model that `meal` limits the search to lunch, that a budget applies to the dinner budget unless the meal is lunch, and that budget amounts are the site's bands, which the input schema lists, so a request between two bands is asked of the user or moved to a listed band that the model says it chose.

#### Scenario: Listed tool
- **WHEN** a client lists the server's tools
- **THEN** the description of `search_restaurants` names `meal`, lunch, the dinner budget and the bands, and the input schema lists the 16 amounts for `budget_min` and `budget_max`

### Requirement: A radius that does not fit the place is rejected early
A radius that is not a supported distance, or that is given with codes and no station, SHALL fail as an invalid query naming `radius`, before any request; so SHALL one given with a name and a `kind` other than `station`. One given with any other name SHALL fail the same way once the name resolves to a place that is not a station, before any restaurant page is fetched. A radius of 800, the default, is no radius and is never rejected for the place.

#### Scenario: Radius with a name of another kind
- **WHEN** a radius is given with the name `中野区` and kind `city`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["radius"]`

#### Scenario: The default radius with a name of another kind
- **WHEN** a search is made with the name `中野区`, kind `city` and radius 800
- **THEN** it is searched as a search with no radius

#### Scenario: Radius with a name that is not a station
- **WHEN** a radius is given with the name `中野区` and no kind, and the name resolves to a city
- **THEN** no restaurant page is requested, and it fails as an invalid query whose fields are `["radius"]`

#### Scenario: Radius with a station name
- **GIVEN** a solver is configured
- **WHEN** a search is made with the name `上野駅` and radius 300
- **THEN** the page requested carries `LstRange=SF`

### Requirement: The tool description states its places, filters and genre vocabulary
The `search_restaurants` description SHALL say it searches a place on tabelog.com's tree (prefecture, area, sub-area, station, city or town) by name or codes, with lunch, station `radius`, the `standard`, `ranking`, `review_count` and `new_open` sorts and budget bands, and that its `genre` values are its own slugs, not the `list_genres` names of `search_around_point`, and never converted between the tools. It SHALL name no Cloudflare or solver.

#### Scenario: The description's capabilities
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names a place on the tabelog tree, lunch, `radius`, `standard`, `ranking`, `review_count`, `new_open`, budget bands, `genre`, `list_genres` and `search_around_point`, and has none of `Cloudflare` or `solver`

### Requirement: The tool description says when the point search fits
The `search_restaurants` description SHALL say that `search_around_point` searches a box (not a circle, not nearest first) around coordinates (the user's position, a landmark, an address) with `distance` 100 to 5000 metres and `distance_m`, no lunch, no station radius and only `standard` and `ranking`.

#### Scenario: The description's other search
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `search_around_point`, coordinates, `distance` 100 to 5000, `distance_m`, says no lunch, no station `radius`, only `standard` and `ranking`, that the area is a box not a circle, and that results are not ordered by distance

### Requirement: The tool description asks when a place-tree name is only near
The `search_restaurants` description SHALL say that when a name on tabelog.com's place tree (a station, area, city or town) is given only as "near", the model asks the user whether to use the place tree or the coordinates; a landmark, an address or a shop is not on the tree and goes to `search_around_point`.

#### Scenario: The description asks when a place on the tree is only near
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` says that when a place-tree name is given only as "near" the model asks the user whether to use the place tree or the coordinates, and that a landmark, an address or a shop goes to `search_around_point` without a question

### Requirement: The tool description says how a partial search can hand over
The `search_restaurants` description SHALL say that on `status: partial` the model tells the user which of `criteria.requested` could not be applied, and that it may offer `search_around_point` only when it has coordinates and the missing criteria are a genre, a `standard`/`ranking` sort or a dinner budget — not `meal`, `radius`, `review_count` or `new_open`, and without passing a genre slug.

#### Scenario: The description's partial handover
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `status`, `partial`, `criteria.requested`, `search_around_point`, coordinates, and says that `meal`, `radius`, `review_count`, `new_open` and a genre slug are not offered as a point search

### Requirement: The tool description says how a blocked search is reported
The `search_restaurants` description SHALL say that on a blocked page 1 (`tabelog_blocked`) the model tells the user the search failed and may offer `search_around_point` if it has coordinates; and that on a blocked page after the first it tells the user the page could not be retrieved and offers to try again, without offering `search_around_point`.

#### Scenario: A blocked first page
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `tabelog_blocked`, says a page 1 failure is told to the user and may offer `search_around_point` with coordinates

#### Scenario: A blocked later page
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` says a page after the first that is blocked is told to the user as not retrieved, offers to try again, and does not offer `search_around_point`

### Requirement: The server instructions route between the searches
The server instructions SHALL name both `search_restaurants` and `search_around_point` and say that a place by name uses `search_restaurants` and coordinates use `search_around_point`, and SHALL name `list_genres` for the genre of `search_around_point`. They SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The instructions name the route
- **WHEN** a client initialises the server
- **THEN** the instructions name `search_restaurants`, `search_around_point` and `list_genres`, say a place by name uses `search_restaurants` and coordinates use `search_around_point`, and have none of `Cloudflare`, `solver` or `challenge`
