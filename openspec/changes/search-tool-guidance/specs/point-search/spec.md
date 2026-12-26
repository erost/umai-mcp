## MODIFIED Requirements

### Requirement: The tool description states what the results are
The `search_around_point` description SHALL say a station, area or city by name belongs to `search_restaurants`, that restaurants may lie beyond `distance` with `distance_m` saying how far and are not in distance order, and to start with `distance` 100 in a dense area and offer a wider distance when too few restaurants come back. It SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The description's limits
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `search_restaurants`, `distance_m`, "beyond", "nearest first", "dense" and `distance` 100, and has none of `Cloudflare`, `solver` or `challenge`

## ADDED Requirements

### Requirement: The description asks the user when a named place is only near
When the user names a station or another tabelog place only as "near" the user and both searches fit, the `search_around_point` description SHALL tell the model to ask the user whether to search tabelog.com's place tree with `search_restaurants` or the coordinates with this tool.

#### Scenario: Asking between the place tree and the coordinates
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names a station, an area and a city by name, "near", asking the user, the place tree and the coordinates

### Requirement: The description states what the point search cannot do
The `search_around_point` description SHALL say that it has no `meal` (lunch), no station `radius`, no `review_count` or `new_open` sort, and a `distance` from 100 to 5000 metres; and that when a search is moved here from `search_restaurants`, the model tells the user the results are a box around the point, not a circle, may include restaurants beyond `distance`, and are not nearest first.

#### Scenario: The description's limits list
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names lunch, `radius`, `review_count`, `new_open`, `distance` 100 to 5000, a box not a circle, and the user being told when a search is moved here

### Requirement: The description states the point search's genres are not slugs
The `search_around_point` description SHALL say that its Japanese genre names from `list_genres` are not the genre slugs of `search_restaurants`, and that a value is never converted between the tools.

#### Scenario: The description's genre vocabulary
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `list_genres`, `search_restaurants`, slugs, and that genre values are not converted between the tools
