# Spec Delta

## ADDED Requirements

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
A search at a station SHALL take a radius in metres: 300, 500, 800, 1000, 3000, 5000 or 10000. 800 is the site's default and SHALL send nothing. The others SHALL be sent as the site's own links send them, `LstRange` with `SF` (300), `SG` (500), `SB` (1000), `SC` (3000), `SD` (5000) or `SE` (10000), after the sort parameters. A radius that is not one of these, or a radius for a search that has no station, SHALL fail as an invalid query naming `radius`, before any request.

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

## RENAMED Requirements

- FROM: `### Requirement: Only the first page of results is fetched`
- TO: `### Requirement: One page of results is fetched per search`

### Requirement: The tool description guides paging
The `search_restaurants` tool description SHALL tell the model to ask for the next `page`, in another call, only when the user wants more results, and that a radius applies to station searches only.

#### Scenario: Listed tool
- **WHEN** a client lists the server's tools
- **THEN** the description of `search_restaurants` says to ask for the next `page` only when the user wants more, and the input schema lists `page` and the radius values

## MODIFIED Requirements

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

### Requirement: The search_restaurants tool runs a search
The server SHALL offer an MCP tool `search_restaurants` with a prefecture, a location (codes, or a name with an optional kind), and an optional genre, sort order, page and station radius. It SHALL return the status, the criteria, the total, the page and last page, the restaurants and the location searched, with codes and names. Every failure SHALL be a tool error with an error code.

#### Scenario: Tool search
- **WHEN** `search_restaurants` is called with prefecture `tokyo`, location `上野駅` and genre `yakitori`
- **THEN** the result holds the status, the criteria, the total count, page 1 and the last page, the restaurants of the first page, and the location searched: station `R1157` 上野駅 in sub-area `A131101` and area `A1311`

#### Scenario: Tool error
- **WHEN** `search_restaurants` is called with genre `pizza/2`, which is not a genre slug
- **THEN** no request is sent, and the tool call returns an error whose text is `{"error": "invalid_query", "fields": ["genre"]}`

### Requirement: Searches without genre or sort use the location's top page
A search for page 1 with no genre, no radius and the `standard` sort SHALL fetch the location's top page: the location path with no `rstLst/` segment and no query string, at every depth (prefecture, area, sub-area, station). It SHALL NOT need a solver, and it SHALL be reported as complete.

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
When a search for page 1 has a genre, a sort other than `standard` or a radius other than the default, and the solver mode is `off`, the system SHALL NOT request the list page. It SHALL fetch the location's top page instead, with one request, and report the result as partial.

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
Every search result SHALL include `criteria`, with `requested` and `applied`, each holding a `genre`, a `sort` and a `radius` (each absent when not given). It SHALL also include `status`: `complete` when `applied` equals `requested`, `partial` otherwise. The result SHALL NOT carry a note or name the cause. The total SHALL count the restaurants matching the applied criteria. The page is not a criterion.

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
