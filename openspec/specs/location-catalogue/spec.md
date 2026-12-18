# location-catalogue Specification

## Purpose

Keeps a catalogue of tabelog.com locations (prefectures, areas, sub-areas, stations) learnt at runtime, so names can be resolved to codes and impossible location pairs rejected without extra requests, and lets MCP clients look up and browse locations.

## Requirements

### Requirement: Only prefectures ship with the server
The catalogue SHALL start with the 47 prefectures, each with its slug, two-digit code and Japanese name (e.g. `tokyo`, `13`, 東京都). Areas, sub-areas and stations SHALL NOT be shipped with the server, its package or its container image; they SHALL only be learnt at runtime from tabelog.com pages.

#### Scenario: Fresh start
- **GIVEN** an empty data directory
- **WHEN** the server starts
- **THEN** the catalogue knows the 47 prefectures and no area, sub-area or station

### Requirement: Locations form a tree with a parent per entry
Each learnt location SHALL have a kind (area, sub-area or station), its code, its NFKC-normalised Japanese name, its parent's code and the time it was last confirmed. The parent SHALL be recorded as the site gives it, not derived from the code.

#### Scenario: Sub-area filed under a city area
- **WHEN** the catalogue learns sub-area `A270202` from the page of area `A2701`
- **THEN** its parent is `A2701`

#### Scenario: Station under its sub-area
- **WHEN** the catalogue learns station `R1157` (上野駅) from a page whose breadcrumb is 東京都 → 上野・浅草・日暮里 → 上野・御徒町・湯島 → 上野駅
- **THEN** its parent is the sub-area `A131101` and that sub-area's parent is the area `A1311`

### Requirement: Locations are learnt from fetched location pages
When the catalogue fetches a prefecture, area or sub-area page, it SHALL record or confirm every child location the page links, with its name and parent, and mark that parent's children as listed at that time. Such fetches SHALL go through the server's tabelog.com access layer.

#### Scenario: Prefecture page lists areas
- **WHEN** the catalogue fetches `/tokyo/`
- **THEN** each area linked from it is recorded with parent `tokyo` and confirmed now

#### Scenario: Access errors pass through
- **WHEN** fetching a location page fails, for example with a network error
- **THEN** the lookup fails with that error and the catalogue is unchanged

### Requirement: Catalogue survives restarts when a data directory is set
When `UMAI_MCP_DATA_DIR` is set, the catalogue SHALL be stored in that directory and SHALL be reloaded from it at startup. When it is not set, the catalogue SHALL be kept in memory only. Startup SHALL fail with a configuration error when the directory is set but cannot be created or written.

#### Scenario: Restart keeps learnt locations
- **GIVEN** `UMAI_MCP_DATA_DIR` is set and the catalogue has learnt area `A1311`
- **WHEN** the server is restarted with the same directory
- **THEN** area `A1311` is known without any request to tabelog.com

#### Scenario: No data directory
- **GIVEN** `UMAI_MCP_DATA_DIR` is not set
- **WHEN** the server learns locations and is restarted
- **THEN** only the 47 prefectures are known

#### Scenario: Unwritable data directory
- **WHEN** the server starts with `UMAI_MCP_DATA_DIR` pointing to a directory it cannot write
- **THEN** startup fails with a configuration error naming the setting

### Requirement: Stored catalogue from another format version is discarded
When the stored catalogue was written in a format version the server does not support, the server SHALL discard it, start again from the prefectures and log a warning. It SHALL NOT fail to start.

#### Scenario: Older format
- **GIVEN** the data directory holds a catalogue in an older format version
- **WHEN** the server starts
- **THEN** it starts with only the prefectures known and logs a warning

### Requirement: Listed children are re-checked after a maximum age
A parent's list of children SHALL be fresh for `UMAI_MCP_CATALOGUE_MAX_AGE` seconds (default 30 days) after it was last listed. A lookup that needs the children of a parent whose list is missing or stale SHALL fetch that parent's page again. Children no longer linked from it SHALL be removed together with their descendants.

#### Scenario: Fresh list served from the catalogue
- **GIVEN** the areas of `tokyo` were listed 2 days ago
- **WHEN** a client lists the areas of `tokyo`
- **THEN** no request is sent to tabelog.com

#### Scenario: Stale list re-fetched
- **GIVEN** the areas of `tokyo` were listed 31 days ago
- **WHEN** a client lists the areas of `tokyo`
- **THEN** `/tokyo/` is fetched again and the areas are updated from it

#### Scenario: Location gone from its parent's page
- **GIVEN** sub-area `A130299` is in the catalogue under `A1302`
- **WHEN** `A1302`'s page is fetched again and no longer links `A130299`
- **THEN** `A130299` and its stations are removed

### Requirement: Names resolve to locations within a prefecture
Resolving a name with the catalogue, as `find_locations` does, SHALL take a prefecture and a Japanese name, optionally limited to one kind, and SHALL return the matching locations with their full parent chain. Names SHALL be compared after NFKC normalisation. Exact matches SHALL rank before prefix matches, and prefix matches before substring matches. A name ending in 駅 SHALL rank stations first. Searches SHALL NOT use this resolution.

#### Scenario: Station by name
- **GIVEN** the catalogue knows station `R1157` (上野駅) under `A1311` / `A131101`
- **WHEN** `上野駅` is resolved in `tokyo`
- **THEN** the first match is station `R1157` with area `A1311` and sub-area `A131101`

#### Scenario: Full-width and half-width are the same
- **WHEN** a name is resolved in full-width and in half-width form
- **THEN** both give the same matches

### Requirement: Unknown names are looked up on the site within a request budget
When a name has no exact match in a prefecture (for a name ending in 駅, a station), resolution SHALL fetch location pages under it, starting with branches whose names match, and stop at the first exact match or after `UMAI_MCP_CATALOGUE_FETCH_BUDGET` requests (default 5). It SHALL return the closest matches found, if any, and say when the budget ran out first.

#### Scenario: Station found by descending
- **GIVEN** the catalogue knows nothing below `tokyo`
- **WHEN** `上野駅` is resolved in `tokyo`
- **THEN** the prefecture, area and sub-area pages on the way to 上野駅 are fetched, within the budget, and station `R1157` is returned

#### Scenario: Budget exhausted
- **GIVEN** a fetch budget of 2
- **WHEN** a name not linked from the first two pages fetched is resolved
- **THEN** exactly two location pages are fetched, and the result has no match and is marked incomplete

#### Scenario: Closest match when the budget runs out
- **GIVEN** a fetch budget of 1 and a catalogue that knows nothing below `tokyo`
- **WHEN** `上野駅` is resolved in `tokyo`
- **THEN** only `/tokyo/` is fetched, and the area 上野・浅草・日暮里 is returned as the closest match, marked incomplete

#### Scenario: Known name costs nothing
- **GIVEN** 上野駅 was resolved before
- **WHEN** `上野駅` is resolved again in `tokyo`
- **THEN** no request is sent to tabelog.com

### Requirement: The find_locations tool looks up and browses locations
The server SHALL offer an MCP tool `find_locations` with a prefecture and either a name, which is resolved, or an optional parent code, whose children are listed (the prefecture's areas when no parent is given). Each location returned SHALL carry its kind, code, Japanese name and parent chain. An unknown prefecture SHALL fail as an invalid query.

#### Scenario: Browse the areas of a prefecture
- **WHEN** `find_locations` is called with prefecture `tokyo` and no name or parent
- **THEN** it returns Tokyo's areas, each with kind `area`, a code like `A1311` and a Japanese name

#### Scenario: Browse the stations of a sub-area
- **WHEN** `find_locations` is called with prefecture `tokyo` and parent `A131101`
- **THEN** it returns the stations known under `A131101`, including `R1157` 上野駅

#### Scenario: Name lookup
- **WHEN** `find_locations` is called with prefecture `tokyo` and name `上野駅`
- **THEN** it returns station `R1157` with the codes of its sub-area and area

#### Scenario: Unknown prefecture
- **WHEN** `find_locations` is called with prefecture `tokio`
- **THEN** it fails with an invalid-query error and no request is sent

### Requirement: Location names resolve exactly through tabelog's suggestions
Resolving a name for a search SHALL take a prefecture, a Japanese name and an optional kind, and SHALL use tabelog.com's location suggestions and the search form's redirect to the place's path. It SHALL return a place only when exactly one suggested place matches. It SHALL NOT fall back to a partial match or to a broader place.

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

### Requirement: A suggestion matches when its name and kind match and it lies in the prefecture
A suggestion SHALL match a name when, after NFKC normalisation, its name without the trailing qualifier in brackets, or its full name, equals the name. When a kind is given, the suggestion's kind SHALL equal it. The place's path, from the redirect, SHALL be in the requested prefecture. Qualifiers SHALL only be used to drop suggestions that name another prefecture.

#### Scenario: Qualifier naming another prefecture
- **GIVEN** tabelog suggests 府中町(東京都 府中市) and 府中町(大阪府 和泉市) among others
- **WHEN** `府中町` is resolved in `hiroshima`
- **THEN** neither of those two is redirected or returned

#### Scenario: Match outside the prefecture
- **GIVEN** tabelog suggests 本町駅, with no qualifier, whose redirect leads to `/osaka/…`
- **WHEN** `本町駅` is resolved in `tokyo`
- **THEN** no place is returned, and the result is "not found"

#### Scenario: Full-width and half-width brackets
- **WHEN** `本町(東京都 中野区)` and `本町（東京都 中野区）` are resolved in `tokyo`
- **THEN** both return the same town

### Requirement: Kind narrows a name to one kind of place
Resolution SHALL accept an optional kind with a name: `prefecture`, `area`, `sub_area`, `city`, `town` or `station`. The kind SHALL only filter the suggestions; it SHALL NOT complete or change the name. Each suggestion's kind SHALL come from its type, and suggestions of any other type SHALL be ignored.

#### Scenario: Kind narrows an ambiguous name
- **GIVEN** `hiroshima` has a sub-area, a town and a district named 府中町
- **WHEN** `府中町` is resolved in `hiroshima` with kind `sub_area`
- **THEN** the sub-area at `/hiroshima/A3401/A340105/` is returned

#### Scenario: Kind does not complete names
- **WHEN** `恵比寿` is resolved in `tokyo` with kind `station`
- **THEN** 恵比寿駅 is not returned

### Requirement: Several or no matches are reported with alternatives
When several places match, resolution SHALL report the name as ambiguous and list them. When none matches, it SHALL report it as not found and list the remaining suggestions (possibly none). Each alternative SHALL carry tabelog's spelling of the name and its kind. Suggestions whose qualifier names another prefecture SHALL NOT be listed.

#### Scenario: Several towns with one name
- **WHEN** `本町` is resolved in `tokyo`
- **THEN** it is ambiguous, with alternatives such as `本町(東京都 渋谷区)` and `本町(東京都 中野区)`, each of kind `town`

#### Scenario: Same station name twice in the prefecture
- **WHEN** `浅草駅` is resolved in `tokyo`
- **THEN** it is ambiguous, with `浅草駅（つくばＥＸＰ）` and `浅草駅（東武・都営・メトロ）`, both of kind `station`

#### Scenario: Ambiguous across kinds
- **WHEN** `府中町` is resolved in `hiroshima` with no kind
- **THEN** it is ambiguous, with the three Hiroshima places of kinds `sub_area`, `city` and `town`

#### Scenario: Nothing suggested
- **WHEN** `ほげほげ` is resolved in `tokyo`
- **THEN** it is not found, with no alternatives

#### Scenario: No exact match among suggestions
- **WHEN** `上野` is resolved in `tokyo`
- **THEN** it is not found, and its alternatives include `上野駅` of kind `station`

### Requirement: Name resolution sends a bounded number of requests
Resolving a name not in the cache SHALL send one suggestion request and at most three redirects. When more than three suggestions match before the prefecture check, it SHALL report the name as ambiguous with those suggestions as alternatives, without redirecting any.

#### Scenario: Many candidates
- **GIVEN** five suggestions match a name in the requested prefecture before the prefecture check
- **WHEN** the name is resolved
- **THEN** only the suggestion request is sent, and the name is ambiguous with those five as alternatives

### Requirement: Resolved names and suggestions are cached
Suggestions and redirect targets SHALL be kept in the catalogue's storage, under the same data directory and maximum age as the catalogue. Resolving a name again, or a name and kind from a reported alternative, SHALL send no request while the entries are fresh. They SHALL be learnt at runtime only and SHALL NOT be shipped with the server.

#### Scenario: Repeat lookup
- **GIVEN** `神谷町駅` was resolved in `tokyo` before
- **WHEN** it is resolved again
- **THEN** no request is sent

#### Scenario: Alternative sent back
- **GIVEN** resolving `本町` in `tokyo` reported `本町(東京都 中野区)` of kind `town` as an alternative
- **WHEN** `本町(東京都 中野区)` is resolved in `tokyo` with kind `town`
- **THEN** no suggestion request is sent, one redirect is sent, and the town at `/tokyo/C13114/C36655/` is returned
