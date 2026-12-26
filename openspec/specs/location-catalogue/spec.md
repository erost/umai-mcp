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
- **WHEN** the catalogue learns sub-area `A270202` from the sub-area list of area `A2701`
- **THEN** its parent is `A2701`

#### Scenario: Station under its sub-area
- **WHEN** the catalogue learns station `R1157` (上野駅) from the station list of sub-area `A131101`, which it learnt from the sub-area list of area `A1311`
- **THEN** its parent is the sub-area `A131101` and that sub-area's parent is the area `A1311`

### Requirement: A data directory is required and the catalogue survives restarts
The server SHALL require `UMAI_MCP_DATA_DIR`, SHALL store the catalogue in that directory and SHALL reload it from there at startup. Startup SHALL fail with a configuration error that names the setting and what it is for when it is not set or is empty, and with one naming it when the directory cannot be created or written. There SHALL be no default directory.

#### Scenario: Restart keeps learnt locations
- **GIVEN** `UMAI_MCP_DATA_DIR` is set and the catalogue has learnt area `A1311`
- **WHEN** the server is restarted with the same directory
- **THEN** area `A1311` is known without any request to tabelog.com

#### Scenario: No data directory
- **GIVEN** `UMAI_MCP_DATA_DIR` is not set
- **WHEN** the server starts
- **THEN** startup fails with a configuration error that names `UMAI_MCP_DATA_DIR` and says it is where what the server learns is kept, as one line on stderr with no traceback on both the stdio and streamable-http transports, and nothing is written to stdout

#### Scenario: An empty data directory setting
- **GIVEN** `UMAI_MCP_DATA_DIR` is set to an empty value
- **WHEN** the server starts
- **THEN** it fails as if the setting were not set, and nothing is written in the working directory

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
