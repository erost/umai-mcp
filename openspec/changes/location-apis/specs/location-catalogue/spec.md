# Spec Delta

## ADDED Requirements

### Requirement: Locations are learnt from tabelog's location lists
To list a level, the catalogue SHALL fetch tabelog.com's JSON location list for it: a prefecture's areas, an area's sub-areas, or a sub-area's stations. It SHALL record or confirm every listed location with its name and parent, and mark that parent's children as listed at that time. It SHALL NOT read location pages, and it SHALL fetch a list only when a client asks for that level.

#### Scenario: Prefecture's areas
- **GIVEN** an empty catalogue
- **WHEN** the areas of `tokyo` are listed
- **THEN** exactly one request is sent, for Tokyo's area list, and each area is recorded with parent `tokyo` and confirmed now

#### Scenario: Area's sub-areas and sub-area's stations
- **WHEN** the children of `A1311` are listed, then those of `A131101`
- **THEN** one request is sent for each, and the sub-areas are recorded under `A1311` and the stations under `A131101`

#### Scenario: Station has no children
- **WHEN** the children of station `R1157` are listed
- **THEN** the result is empty and no request is sent

#### Scenario: Access errors pass through
- **WHEN** fetching a location list fails, for example with a network error
- **THEN** the listing fails with that error and the catalogue is unchanged

## MODIFIED Requirements

### Requirement: Location names resolve exactly through tabelog's suggestions
Resolving a name, for a search and for `find_locations` alike, SHALL take a prefecture, a Japanese name and an optional kind, and SHALL use tabelog.com's location suggestions and the search form's redirect to the place's path. It SHALL return a place only when exactly one suggested place matches. It SHALL NOT fall back to a partial match or to a broader place.

#### Scenario: Station resolved by name
- **GIVEN** an empty cache
- **WHEN** `神谷町駅` is resolved in `tokyo`
- **THEN** one suggestion request and one redirect are sent, and the station at `/tokyo/A1307/A130704/R2744/` is returned

#### Scenario: Same name in several prefectures
- **GIVEN** tabelog suggests 府中駅（東京都）, 府中駅（広島県） and 府中駅（徳島県）
- **WHEN** `府中駅` is resolved in `tokyo`
- **THEN** the station at `/tokyo/A1326/A132602/R8855/` is returned

#### Scenario: City and town by name
- **WHEN** `中野区` is resolved in `tokyo`, and `本町(東京都 中野区)` is resolved in `tokyo`
- **THEN** the city at `/tokyo/C13114/` and the town at `/tokyo/C13114/C36655/` are returned

#### Scenario: Both tools agree
- **WHEN** `本町` is resolved in `tokyo` by `find_locations` and by `search_restaurants`
- **THEN** both report it as ambiguous with the same alternatives

### Requirement: Locations form a tree with a parent per entry
Each learnt location SHALL have a kind (area, sub-area or station), its code, its NFKC-normalised Japanese name, its parent's code and the time it was last confirmed. The parent SHALL be recorded as the site gives it, not derived from the code.

#### Scenario: Sub-area filed under a city area
- **WHEN** the catalogue learns sub-area `A270202` from the sub-area list of area `A2701`
- **THEN** its parent is `A2701`

#### Scenario: Station under its sub-area
- **WHEN** the catalogue learns station `R1157` (上野駅) from the station list of sub-area `A131101`, which it learnt from the sub-area list of area `A1311`
- **THEN** its parent is the sub-area `A131101` and that sub-area's parent is the area `A1311`

### Requirement: Listed children are re-checked after a maximum age
A parent's list of children SHALL be fresh for `UMAI_MCP_CATALOGUE_MAX_AGE` seconds (default 30 days) after it was last listed. A lookup that needs the children of a parent whose list is missing or stale SHALL fetch that parent's location list again. Children no longer in it SHALL be removed together with their descendants.

#### Scenario: Fresh list served from the catalogue
- **GIVEN** the areas of `tokyo` were listed 2 days ago
- **WHEN** a client lists the areas of `tokyo`
- **THEN** no request is sent to tabelog.com

#### Scenario: Stale list re-fetched
- **GIVEN** the areas of `tokyo` were listed 31 days ago
- **WHEN** a client lists the areas of `tokyo`
- **THEN** Tokyo's area list is fetched again and the areas are updated from it

#### Scenario: Location gone from its parent's page
- **GIVEN** sub-area `A130299` is in the catalogue under `A1302`
- **WHEN** `A1302`'s sub-area list is fetched again and no longer has `A130299`
- **THEN** `A130299` and its stations are removed

### Requirement: The find_locations tool looks up and browses locations
The server SHALL offer an MCP tool `find_locations` with a prefecture and either a name with an optional kind, which is resolved exactly, or an optional parent code, whose children are listed (the prefecture's areas when no parent is given). Each location returned SHALL carry its kind, code, Japanese name and parent chain. Failures SHALL be reported with the same typed error results as `search_restaurants`.

#### Scenario: Browse the areas of a prefecture
- **WHEN** `find_locations` is called with prefecture `tokyo` and no name or parent
- **THEN** it returns Tokyo's areas, each with kind `area`, a code like `A1311` and a Japanese name

#### Scenario: Browse the stations of a sub-area
- **WHEN** `find_locations` is called with prefecture `tokyo` and parent `A131101`
- **THEN** it returns the stations under `A131101`, including `R1157` 上野駅

#### Scenario: Name lookup
- **WHEN** `find_locations` is called with prefecture `tokyo` and name `神谷町駅`
- **THEN** it returns the one station `R2744` with the codes of its sub-area and area

#### Scenario: Ambiguous name
- **WHEN** `find_locations` is called with prefecture `tokyo` and name `本町`
- **THEN** it returns an error whose `error` is `location_ambiguous` and whose `alternatives` include `{"name": "本町(東京都 中野区)", "kind": "town"}`

#### Scenario: Name not found
- **WHEN** `find_locations` is called with prefecture `tokyo` and name `ほげほげ`
- **THEN** it returns an error whose text is `{"error": "location_not_found", "alternatives": []}`

#### Scenario: Unknown prefecture
- **WHEN** `find_locations` is called with prefecture `tokio`
- **THEN** it fails with an invalid-query error and no request is sent

## REMOVED Requirements

### Requirement: Locations are learnt from fetched location pages
**Reason**: The catalogue learns locations from tabelog.com's JSON location lists instead; location pages are no longer read.
**Migration**: None for clients: `find_locations` browses the same levels. Local cache files are deleted (nothing has been published).

### Requirement: Names resolve to locations within a prefecture
**Reason**: The ranked lookup (exact, prefix, substring) is replaced by exact resolution through tabelog's suggestions, for both tools.
**Migration**: `find_locations` with a name returns one exact location or a typed `location_ambiguous` / `location_not_found` error with alternatives; send an alternative back with its `name` and `kind`.

### Requirement: Unknown names are looked up on the site within a request budget
**Reason**: Names are resolved through suggestions and redirects with a fixed bound on requests, so there is no crawl to budget.
**Migration**: Remove `UMAI_MCP_CATALOGUE_FETCH_BUDGET` from deployments; it is no longer read.
