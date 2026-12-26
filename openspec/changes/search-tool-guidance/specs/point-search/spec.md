## MODIFIED Requirements

### Requirement: The tool description states what the results are
The `search_around_point` description SHALL say a name that is on tabelog.com's place tree (a station, area, city or town) belongs to `search_restaurants`, that restaurants may lie beyond `distance` with `distance_m` saying how far and are not in distance order, and to start with `distance` 100 in a dense area and offer a wider distance when too few restaurants come back. It SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The description's limits
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `search_restaurants`, `distance_m` and `distance` 100, says restaurants may be farther than `distance` and are not ordered by distance, and has none of `Cloudflare`, `solver` or `challenge`

## ADDED Requirements

### Requirement: The description asks when a place-tree name is only near
When a name that is on tabelog.com's place tree (a station, area, city or town) is given only as "near" the user and both searches fit, the `search_around_point` description SHALL tell the model to ask the user whether to search tabelog.com's place tree with `search_restaurants` or the coordinates with this tool. A landmark, an address or a shop is not on the tree and is not asked about.

#### Scenario: Asking between the place tree and the coordinates
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names a station, an area, a city and a town, says to ask the user when a place-tree name is given only as "near", and says a landmark, an address or a shop is a coordinates search without a question

### Requirement: The description states what the point search cannot do
The `search_around_point` description SHALL say that it has no `meal` (lunch), no station `radius`, no `review_count` or `new_open` sort, and a `distance` from 100 to 5000 metres; and that when a search is moved here from `search_restaurants`, the model tells the user the results are a box around the point, not a circle, may include restaurants beyond `distance`, and are not ordered by distance.

#### Scenario: The description's limits list
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `meal`, lunch, `radius`, `review_count`, `new_open` and `distance` 100 to 5000, says the area is a box not a circle, says results may be beyond `distance`, that a moved search is told to the user, and that results are not ordered by distance

### Requirement: The description states the point search's genres are not slugs
The `search_around_point` description SHALL say that its Japanese genre names from `list_genres` are not the genre slugs of `search_restaurants`, and that a value is never converted between the tools.

#### Scenario: The description's genre vocabulary
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `list_genres` and `search_restaurants`, says its Japanese genre names are not that tool's slugs, and says genre values are not converted between the tools
