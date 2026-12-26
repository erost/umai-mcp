## ADDED Requirements

### Requirement: The tool description states its places, filters and genre vocabulary
The `search_restaurants` description SHALL say it searches a place on tabelog.com's tree (prefecture, area, sub-area, station, city or town) by name or codes, with lunch, station `radius`, the `standard`, `ranking`, `review_count` and `new_open` sorts and budget bands, and that its `genre` values are its own slugs, not the `list_genres` names of `search_around_point`, and never converted between the tools. It SHALL name no Cloudflare or solver.

#### Scenario: The description's capabilities
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names a place on the tabelog tree, lunch, `radius`, `standard`, `ranking`, `review_count`, `new_open`, budgets, `genre`, `list_genres`, `search_around_point`, and has neither `Cloudflare` nor `solver`

### Requirement: The tool description says when the point search fits and when to ask
The `search_restaurants` description SHALL say that `search_around_point` searches a box (not a circle, not nearest first) around coordinates (the user's position, a landmark, an address) with `distance` 100 to 5000 metres and `distance_m`, no lunch, no station radius and only `standard` and `ranking`; when a place is named only as "near", it SHALL say to ask the user whether to use the place tree or the coordinates.

#### Scenario: The description's other search
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `search_around_point`, coordinates, `distance`, `distance_m`, "not a circle", "nearest first", lunch, station radius, `standard` and `ranking`

#### Scenario: The description asks when a named place is only "near"
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` says to ask the user whether to search the place tree or the coordinates when a named place is only "near"

### Requirement: The tool description says how a partial search can hand over
The `search_restaurants` description SHALL say that on `status: partial` the model tells the user which of `criteria.requested` could not be applied, and that it may offer `search_around_point` only when it has coordinates and the missing criteria are a genre, a `standard`/`ranking` sort or a dinner budget — not `meal`, `radius`, `review_count` or `new_open`, and without passing a genre slug.

#### Scenario: The description's partial handover
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `status`, `partial`, `criteria.requested`, `search_around_point`, coordinates, and that `meal`, `radius`, `review_count`, `new_open` and a genre slug are not offered as a point search

### Requirement: The tool description says how a blocked search can hand over
The `search_restaurants` description SHALL say that on `tabelog_blocked` the model tells the user the search failed, and may offer `search_around_point` if it has coordinates.

#### Scenario: The description's blocked handover
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `tabelog_blocked`, tells the user the search failed, and names `search_around_point` with coordinates

### Requirement: The server instructions route between the searches
The server instructions SHALL name both `search_restaurants` and `search_around_point` and say that a place by name uses `search_restaurants` and coordinates use `search_around_point`, and SHALL name `list_genres` for the genre of `search_around_point`. They SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The instructions name the route
- **WHEN** a client initialises the server
- **THEN** the instructions name `search_restaurants`, `search_around_point` and `list_genres`, say a place by name uses `search_restaurants` and coordinates use `search_around_point`, and have none of `Cloudflare`, `solver` or `challenge`
