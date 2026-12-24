# Spec Delta

## ADDED Requirements

### Requirement: Searches can be around a landmark
A search SHALL accept a landmark, by name (`location` with kind `spot` or `premise`, or a name that resolves to one) or by code, and fetch its page: `/<prefecture>/S<category>/<code>/` for a spot and `/<prefecture>/P<code>/` for a premise, with no solver. The result SHALL name the landmark, with its code, and its nearest station when the page gives one.

#### Scenario: Around a spot by name
- **WHEN** a search is made in `tokyo` for the name 東京タワー and it resolves to the spot `S111538`
- **THEN** the page requested is `/tokyo/S7/S111538/`, and the result holds its total and its restaurants

#### Scenario: Around a premise by code
- **WHEN** a search is made in `tokyo` for the premise `P002691`
- **THEN** the page requested is `/tokyo/P002691/`

#### Scenario: A landmark that does not exist
- **WHEN** a search is made for a spot code the site answers with "not found"
- **THEN** it fails as a place not found

### Requirement: A landmark search takes a page and a sort
A landmark search SHALL send the page as `PG=<n>` for page 2 and later, and the sort as the usual sort parameters, in the query string of the landmark's page, never as another path. The standard sort and page 1 SHALL send no query string.

#### Scenario: Page 2
- **WHEN** a search is made around `S111538` for page 2
- **THEN** the page requested is `/tokyo/S7/S111538/?PG=2`

#### Scenario: Ranking
- **WHEN** a search is made around `S111538` with sort `ranking`
- **THEN** the query string is `Srt=D&SrtT=rt&sort_mode=1`

#### Scenario: A page past the end
- **WHEN** a search is made around a landmark for a page the site answers with a total of 0
- **THEN** it fails as an invalid query naming `page`

### Requirement: Criteria a landmark's page can't apply make the search partial
A landmark search given a genre, meal or budget SHALL NOT send them, and SHALL report the result as partial, with `criteria.requested` holding what was asked for and `criteria.applied` what the page reflects. A radius is not one of them: a landmark is not a station, so a radius for it fails as an invalid query naming `radius`, as for any search with no station.

#### Scenario: Genre around a landmark
- **WHEN** a search around `S111538` gives genre `ramen`
- **THEN** the page requested has no genre, `status` is `partial`, and `criteria.applied` has no genre

#### Scenario: Radius around a landmark
- **WHEN** a search around `S111538` gives radius 300
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["radius"]`

## MODIFIED Requirements

### Requirement: Searches take a page number
A search SHALL take a page number, 1 by default, up to the configured maximum (`UMAI_MCP_SEARCH_MAX_PAGE`). Page 1 SHALL be requested as before, and page `N` from 2 SHALL be requested as the list path with a `/N/` segment after the genre, if any, before the query string; a landmark's page takes `PG=N` in its query string instead. A page that is not an integer from 1 up to the maximum SHALL fail as an invalid query naming `page`, before any request. Results hold 20 restaurants per page.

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

#### Scenario: Next page of a landmark
- **WHEN** a search is made around the spot `S111538` with page 2
- **THEN** the page requested is `/tokyo/S7/S111538/?PG=2`, with no `/2/` segment

### Requirement: One page of results is fetched per search
A search SHALL fetch one page of results, the requested page, from the list page or, for page 1, the location's top page, through the server's tabelog.com access layer. It SHALL NOT fetch several pages in one call. A search given by codes SHALL send one request, or two when a challenged list page of page 1 falls back to the top page; only resolving a location name MAY send requests first, for suggestions and redirects and, for a landmark, spot index pages (within their own bound).

#### Scenario: One request per search
- **WHEN** a search by codes matches more restaurants than fit on one page
- **THEN** exactly one page is fetched, and the result holds only the restaurants listed on it

#### Scenario: Access errors pass through
- **WHEN** fetching the search page fails with a network, upstream or not-found error
- **THEN** the search fails with the same error the access layer raised

#### Scenario: Another page is another call
- **WHEN** a search is made for page 2
- **THEN** exactly one page is fetched, the one for page 2, and page 1 is not requested
