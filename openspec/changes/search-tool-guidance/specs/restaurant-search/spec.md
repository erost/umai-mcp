## ADDED Requirements

### Requirement: The tool description states its places, filters and genre vocabulary
The `search_restaurants` description SHALL say it searches a place on tabelog.com's tree (prefecture, area, sub-area, station, city or town) by name or codes, with lunch, station `radius`, the `standard`, `ranking`, `review_count` and `new_open` sorts and budget bands, and that its `genre` values are its own slugs, not the `list_genres` names of `search_around_point`, and never converted between the tools. It SHALL name no Cloudflare or solver.

#### Scenario: The description's capabilities
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names a place on the tabelog tree, lunch, `radius`, `standard`, `ranking`, `review_count`, `new_open`, budget bands, `genre`, `list_genres` and `search_around_point`, and has none of `Cloudflare` or `solver`

### Requirement: The tool description says when the point search fits
The `search_restaurants` description SHALL say that `search_around_point` searches a box (not a circle, not nearest first) around coordinates (the user's position, a landmark, an address) with `distance` 100 to 5000 metres and `distance_m`, no lunch, no station radius and only `standard` and `ranking`.

#### Scenario: The description's other search
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `search_around_point`, coordinates, `distance` 100 to 5000, `distance_m`, says no lunch, no station `radius`, only `standard` and `ranking`, that the area is a box not a circle, and that results are not ordered by distance

### Requirement: The tool description asks when a place-tree name is only near
The `search_restaurants` description SHALL say that when a name on tabelog.com's place tree (a station, area, city or town) is given only as "near", the model asks the user whether to use the place tree or the coordinates; a landmark, an address or a shop is not on the tree and goes to `search_around_point`.

#### Scenario: The description asks when a place on the tree is only near
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` says that when a place-tree name is given only as "near" the model asks the user whether to use the place tree or the coordinates, and that a landmark, an address or a shop goes to `search_around_point` without a question

### Requirement: The tool description says how a partial search can hand over
The `search_restaurants` description SHALL say that on `status: partial` the model tells the user which of `criteria.requested` could not be applied, and that it may offer `search_around_point` only when it has coordinates and the missing criteria are a genre, a `standard`/`ranking` sort or a dinner budget — not `meal`, `radius`, `review_count` or `new_open`, and without passing a genre slug.

#### Scenario: The description's partial handover
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `status`, `partial`, `criteria.requested`, `search_around_point`, coordinates, and says that `meal`, `radius`, `review_count`, `new_open` and a genre slug are not offered as a point search

### Requirement: The tool description says how a blocked search is reported
The `search_restaurants` description SHALL say that on a blocked page 1 (`tabelog_blocked`) the model tells the user the search failed and may offer `search_around_point` if it has coordinates; and that on a blocked page after the first it tells the user the page could not be retrieved and offers to try again, without offering `search_around_point`.

#### Scenario: A blocked first page
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names `tabelog_blocked`, says a page 1 failure is told to the user and may offer `search_around_point` with coordinates

#### Scenario: A blocked later page
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` says a page after the first that is blocked is told to the user as not retrieved, offers to try again, and does not offer `search_around_point`

### Requirement: The server instructions route between the searches
The server instructions SHALL name both `search_restaurants` and `search_around_point` and say that a place by name uses `search_restaurants` and coordinates use `search_around_point`, and SHALL name `list_genres` for the genre of `search_around_point`. They SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The instructions name the route
- **WHEN** a client initialises the server
- **THEN** the instructions name `search_restaurants`, `search_around_point` and `list_genres`, say a place by name uses `search_restaurants` and coordinates use `search_around_point`, and have none of `Cloudflare`, `solver` or `challenge`
