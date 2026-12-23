# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
