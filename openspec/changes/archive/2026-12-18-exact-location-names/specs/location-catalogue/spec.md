# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Names resolve to locations within a prefecture
Resolving a name with the catalogue, as `find_locations` does, SHALL take a prefecture and a Japanese name, optionally limited to one kind, and SHALL return the matching locations with their full parent chain. Names SHALL be compared after NFKC normalisation. Exact matches SHALL rank before prefix matches, and prefix matches before substring matches. A name ending in 駅 SHALL rank stations first. Searches SHALL NOT use this resolution.

#### Scenario: Station by name
- **GIVEN** the catalogue knows station `R1157` (上野駅) under `A1311` / `A131101`
- **WHEN** `上野駅` is resolved in `tokyo`
- **THEN** the first match is station `R1157` with area `A1311` and sub-area `A131101`

#### Scenario: Full-width and half-width are the same
- **WHEN** a name is resolved in full-width and in half-width form
- **THEN** both give the same matches
