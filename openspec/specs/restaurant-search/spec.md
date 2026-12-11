# restaurant-search Specification

## Purpose

Defines how a restaurant search query (location, genre, sort order) becomes a tabelog.com list request, and how the restaurants and total count are read from the first page of results, including how invalid queries, unknown locations and unrecognised pages are reported.

## Requirements

### Requirement: Search location is a prefecture with optional area and sub-area
A search SHALL take a prefecture, which MUST be one of the 47 supported prefecture slugs (e.g. `tokyo`), an optional area code (`A` and 4 digits, e.g. `A1302`) and an optional sub-area code (`A` and 6 digits, e.g. `A130204`). A sub-area SHALL require an area. Before any request is sent, the system SHALL reject a query that breaks these rules with an invalid-query error.

#### Scenario: Prefecture only
- **WHEN** a search is made for prefecture `tokyo` with no area and no genre
- **THEN** the page requested is `/tokyo/rstLst/`

#### Scenario: Prefecture, area and sub-area
- **WHEN** a search is made for prefecture `tokyo`, area `A1302` and sub-area `A130204`
- **THEN** the page requested starts with `/tokyo/A1302/A130204/rstLst/`

#### Scenario: Sub-area without area is rejected
- **WHEN** a search gives sub-area `A130204` but no area
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Unknown prefecture is rejected
- **WHEN** a search gives prefecture `tokio`
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Malformed codes are rejected
- **WHEN** a search gives prefecture `Tokyo/../en`, or area `1302`, or sub-area `A13020`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Location codes belong to the chosen prefecture
Each prefecture has a two-digit code (`01` Hokkaido to `47` Okinawa; `13` is Tokyo). An area code's first two digits SHALL equal the prefecture's code, and a sub-area code's first two digits SHALL equal the area's. The system SHALL NOT require a sub-area code to start with the full area code, because tabelog.com files some sub-areas under a city area with a different code. Before any request is sent, the system SHALL reject a query that breaks these rules with an invalid-query error.

#### Scenario: Sub-area filed under a city area is accepted
- **WHEN** a search is made for prefecture `osaka`, area `A2701` (Osaka city) and sub-area `A270202` (Namba)
- **THEN** the page requested starts with `/osaka/A2701/A270202/rstLst/`

#### Scenario: Area from another prefecture is rejected
- **WHEN** a search gives prefecture `osaka` and area `A1302`
- **THEN** it fails with an invalid-query error and no request is sent

#### Scenario: Sub-area from another prefecture is rejected
- **WHEN** a search gives prefecture `tokyo`, area `A1302` and sub-area `A270202`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Genre comes from a supported set
A search SHALL accept an optional genre, which MUST be one of the supported genre slugs (for example `udon`, `ramen`, `sushi`, `izakaya`). The system SHALL place the genre as the path segment after `rstLst/`. Before any request is sent, it SHALL reject any other value with an invalid-query error.

#### Scenario: Genre in the path
- **WHEN** a search is made for prefecture `tokyo`, area `A1302` and genre `udon`
- **THEN** the page requested starts with `/tokyo/A1302/rstLst/udon/`

#### Scenario: Unsupported genre is rejected
- **WHEN** a search gives genre `lunch`, `cond04-00-00` or `pizza/2`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Sort orders use the site's own parameters
A search SHALL take one of four sort orders: `standard` (the default), `ranking`, `review_count` and `new_open`. Each SHALL be sent with the same query parameters as the matching sort link on tabelog.com. `standard` SHALL send no sort parameters.

#### Scenario: Ranking sort reproduces the issue's example
- **WHEN** a search is made for prefecture `tokyo`, area `A1302`, genre `udon` and sort `ranking`
- **THEN** the page requested is `/tokyo/A1302/rstLst/udon/?Srt=D&SrtT=rt&sort_mode=1`

#### Scenario: Standard sort has no query string
- **WHEN** a search is made with sort `standard`
- **THEN** the page requested has no query string

#### Scenario: Other sort orders
- **WHEN** a search is made with sort `review_count` or `new_open`
- **THEN** the query string is `Srt=D&SrtT=rvcn` or `Srt=D&SrtT=nod` respectively

### Requirement: Only the first page of results is fetched
A search SHALL fetch exactly one tabelog.com page, the first page of results, through the server's tabelog.com access layer. It SHALL NOT follow pagination.

#### Scenario: One request per search
- **WHEN** a search matches more restaurants than fit on one page
- **THEN** exactly one page is fetched, and the result holds only the restaurants listed on it

#### Scenario: Access errors pass through
- **WHEN** fetching the search page fails, for example because it is challenged with no solver configured
- **THEN** the search fails with the same error the access layer raised

### Requirement: Search returns the listed restaurants and the total count
A search SHALL return the total number of matching restaurants reported by the page, and the restaurants listed on it in page order. Each restaurant SHALL have its tabelog id, name and restaurant page URL, and, when the page shows them, its rating, review count, dinner and lunch budget, location text and genres. Values the page shows as missing (for example `-`) SHALL be returned as absent. Promoted entries without a restaurant id SHALL be left out. Text SHALL be NFKC-normalised.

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

### Requirement: Unknown locations are reported as not found
When tabelog.com answers a search with its "page not found" page, even with HTTP status 200, the search SHALL fail with a not-found error naming the requested path.

#### Scenario: Unknown area
- **WHEN** a search is made for prefecture `tokyo` and area `A1399`, which does not exist
- **THEN** it fails with a not-found error

#### Scenario: Area and sub-area that don't belong together
- **WHEN** a search is made for prefecture `tokyo`, area `A1302` and sub-area `A131101`, which belongs to area `A1311`
- **THEN** it fails with a not-found error

### Requirement: Unrecognised result pages fail clearly
When a fetched page is neither a restaurant list nor a "page not found" page, the search SHALL fail with a parse error naming the requested path. It SHALL NOT return empty results.

#### Scenario: Changed markup
- **WHEN** the fetched page has no result count and no restaurant list
- **THEN** the search fails with a parse error, not with zero results
