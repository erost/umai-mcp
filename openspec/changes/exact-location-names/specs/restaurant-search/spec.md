# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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

#### Scenario: Unknown location by codes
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

### Requirement: Only the first page of results is fetched
A search SHALL fetch the first page of results only, from the list page or the location's top page, through the server's tabelog.com access layer. It SHALL NOT follow pagination. A search given by codes SHALL send one request, or two when a challenged list page falls back to the top page; only resolving a location name MAY send requests first, for suggestions and redirects.

#### Scenario: One request per search
- **WHEN** a search by codes matches more restaurants than fit on one page
- **THEN** exactly one page is fetched, and the result holds only the restaurants listed on it

#### Scenario: Access errors pass through
- **WHEN** fetching the search page fails with a network, upstream or not-found error
- **THEN** the search fails with the same error the access layer raised

### Requirement: The search_restaurants tool runs a search
The server SHALL offer an MCP tool `search_restaurants` with a prefecture, a location given either as codes or as a name with an optional kind, an optional genre and an optional sort order. It SHALL return the status, the requested and applied criteria, the total count, the listed restaurants and the location that was searched, with codes and names. Every failure SHALL be reported as a tool error with an error code.

#### Scenario: Tool search
- **WHEN** `search_restaurants` is called with prefecture `tokyo`, location `上野駅` and genre `yakitori`
- **THEN** the result holds the status, the criteria, the total count, the restaurants of the first page, and the location searched: station `R1157` 上野駅 in sub-area `A131101` and area `A1311`

#### Scenario: Tool error
- **WHEN** `search_restaurants` is called with genre `pizza/2`, which is not a genre slug
- **THEN** no request is sent, and the tool call returns an error whose text is `{"error": "invalid_query", "fields": ["genre"]}`
