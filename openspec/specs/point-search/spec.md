# point-search Specification

## Purpose

Gives MCP clients the restaurants around any coordinates in Japan (the user's position, a landmark, an address), from tabelog.com's own map search: a distance around the point, paging, ranking, a dinner budget and a broad category, each restaurant with its distance from the point. The site is shown only a coarse area around the point, never the point, which is not logged or kept; the tool's description guides the model to the coordinates and to the limits of the results.

## Requirements

### Requirement: A tool searches around a point
The server SHALL provide a tool `search_around_point` taking `latitude` and `longitude` in degrees and a `distance` in metres, an integer from 100 to 5000, 500 by default. It SHALL return the total of the area searched, the restaurants of one page, and `last_page`. Each restaurant SHALL hold its id, name, page URL and `distance_m`, the metres from the given point, and the fields of the next requirement.

#### Scenario: Around Tokyo Tower
- **WHEN** a search is made at latitude 35.6586, longitude 139.7454 with the default distance
- **THEN** the result has a total, up to 20 restaurants each with `distance_m`, and `last_page`

#### Scenario: A point with no restaurants
- **WHEN** a search is made at a valid point outside Japan
- **THEN** the result has total 0 and no restaurants, and it is not an error

### Requirement: Restaurants have the fields of a search result
A restaurant SHALL be the same summary model as `search_restaurants`' results, with `distance_m` added. The map's rating, review count, genres, dinner budget and lunch budget fill the same fields, and its station text fills `location`, with no distance; what the map does not give SHALL be absent, and so SHALL values it shows as missing (a `-` budget, a rating of 0 with no reviews). Text SHALL be NFKC-normalised.

#### Scenario: Missing values
- **WHEN** a restaurant's marker has a `-` budget and a score of 0.0 with no reviews
- **THEN** its budgets and rating are absent, not `-` or 0

#### Scenario: The two budgets
- **WHEN** a marker's second price band is `￥3,000～￥3,999`
- **THEN** it is the restaurant's dinner budget, and the first band is its lunch budget

### Requirement: Coordinates and distance are validated
A latitude that is not a finite number from -90 to 90, a longitude that is not a finite number from -180 to 180, a distance that is not an integer from 100 to 5000, or a page that is not a positive integer SHALL fail as an invalid query naming that argument, before any request.

#### Scenario: Latitude out of range
- **WHEN** a search gives latitude 200
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["latitude"]`

#### Scenario: Distance out of range
- **WHEN** a search gives distance 50
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["distance"]`

### Requirement: The site sees only a coarse area
The area requested from tabelog.com SHALL be the circle's bounding box widened outward to a grid of 0.0025°, so that the request holds no given coordinate, and clamped to latitude ±90 and longitude ±180, with each minimum below its maximum. The total and the pages SHALL be those of that area, which MAY include restaurants beyond the distance.

#### Scenario: The box is snapped
- **WHEN** a search is made at latitude 35.6586, longitude 139.7454 within 500 m
- **THEN** every coordinate in the request is a multiple of 0.0025 and contains the circle, and the given latitude and longitude do not appear in it

#### Scenario: Near the edge of the coordinate range
- **WHEN** a search is made at latitude 90 or at longitude 179.99 within 5000 m
- **THEN** the box is clamped to latitude 90 and longitude 180 (still multiples of 0.0025), its minimum is below its maximum, and it is sent

#### Scenario: Beyond the circle
- **WHEN** the area holds a restaurant 640 m from the point and the distance is 500
- **THEN** it MAY be listed, with `distance_m` 640

### Requirement: The point is never logged or kept
The exact latitude and longitude SHALL NOT appear in any log line, error text, cache key or stored value. Errors SHALL name the argument at fault, never its value.

#### Scenario: Logs
- **WHEN** a search is made and fails or succeeds
- **THEN** no log line holds the given latitude or longitude

#### Scenario: Error text
- **WHEN** a search gives a distance of 50 at a given point
- **THEN** the error text holds no coordinate

### Requirement: Nearby results take a page and a sort
A search SHALL take a `page`, 1 by default, and a `sort` of `standard` or `ranking`, sent as the site's `trend` and `rt` order; another sort SHALL fail as an invalid query naming `sort`. Pages hold 20 restaurants. A page of 2 or later that lists nothing SHALL be checked against page 1 of the same search (same box, sort, budget, category and genre): it fails as an invalid query naming `page` when that has restaurants, and is an empty result when it has none.

#### Scenario: Ranking
- **WHEN** a search is made with sort `ranking`
- **THEN** the request carries `SrtT=rt` and the restaurants come in the site's ranking order

#### Scenario: Page 2
- **WHEN** a search is made for page 2
- **THEN** the request carries `pg=2` and the restaurants differ from those of page 1

#### Scenario: A page past the end
- **WHEN** a search asks for page 30 of an area with 265 restaurants
- **THEN** page 30 lists nothing, page 1 of the same search is then requested, and it fails as an invalid query whose fields are `["page"]`

#### Scenario: Page 2 of a filtered search with no matches
- **WHEN** a search with category `ramen` asks for page 2 of an area that has restaurants but no ramen
- **THEN** page 1 of the same search, with the category, is requested, and it returns total 0 and no restaurants, not an error

#### Scenario: Page 2 of a genre search with no matches
- **WHEN** a search with genre 寿司 asks for page 2 of an area that has restaurants but no sushi
- **THEN** page 1 of the same search, with the genre's codes, is requested, and it returns total 0 and no restaurants, not an error

#### Scenario: Page 2 of an empty area
- **WHEN** a search asks for page 2 of an area with no restaurants
- **THEN** it returns total 0 and no restaurants, and it is not an error

### Requirement: Nearby results take a budget
A search MAY take `budget_min` and `budget_max`, dinner budgets that SHALL be validated and sent as in the requirements "Searches can be limited to a budget range" and "Budgets are the site's bands": an amount that is not a band, or a minimum above the maximum, fails as an invalid query naming the fields at fault, before any request.

#### Scenario: Budget band
- **WHEN** a search gives `budget_min` 3000 and `budget_max` 4000
- **THEN** the request carries `LstCos=3` and `LstCosT=4` with `RdoCosTp=2`

#### Scenario: Budget the wrong way round
- **WHEN** a search gives `budget_min` 5000 and `budget_max` 3000
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["budget_min", "budget_max"]`

### Requirement: Nearby results take a category
A search MAY take a `category`, which SHALL be sent as `cat0`: `restaurant` `RC`, `ramen` `MC`, `cafe_sweets` `SC`, `bar` `BC`, `ryokan` `YC`, `other` `ZZ`. It narrows the total. Any other category SHALL fail as an invalid query naming `category`, before any request.

#### Scenario: Ramen
- **WHEN** a search around a point gives category `ramen`
- **THEN** the request carries `cat0=MC`, and the total is that of the ramen restaurants in the area

#### Scenario: A category that does not exist
- **WHEN** a search gives category `udon`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["category"]`

### Requirement: Listed restaurants are remembered for their details
A successful search SHALL keep each restaurant it lists, with its search result summary (the fields the map does not give absent), as the requirement "Searched restaurants are remembered for their details" says for `search_restaurants`, so that `get_restaurant_details` can return it when its page cannot be retrieved. A failed search SHALL remember nothing.

#### Scenario: Details of a restaurant first seen around a point
- **WHEN** a search around a point lists restaurant `13009310`
- **THEN** `get_restaurant_details` for `13009310` can return that summary without any request for it

### Requirement: Access to the map answer
A search SHALL send one request, or two for a page of 2 or later that lists nothing, through the client's pacing, robots.txt check and cache, and with no solver. A challenged answer SHALL fail as `tabelog_blocked`; a network error as `tabelog_unreachable`; an answer that is not the map's XML as `tabelog_unavailable`.

#### Scenario: One request
- **WHEN** a search is made for page 1
- **THEN** exactly one request is sent

#### Scenario: Unexpected answer
- **WHEN** tabelog.com answers with a page that is not the map's XML
- **THEN** the search fails as `tabelog_unavailable`

### Requirement: The tool description guides where coordinates come from
The `search_around_point` description SHALL say that it searches around any coordinates, and where to get them: the user's position from a location tool when its host has one and the user says "near me", the known coordinates of a place the user names, or else the user. It SHALL tell the model never to guess a position and to widen `distance` when the coordinates are approximate.

#### Scenario: The description names the sources
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names a location tool, a named place's coordinates, asking the user and widening `distance`

### Requirement: The tool description states what the results are
The `search_around_point` description SHALL say a name that is on tabelog.com's place tree (a station, area, city or town) belongs to `search_restaurants`, that restaurants may lie beyond `distance` with `distance_m` saying how far and are not in distance order, and to start with `distance` 100 in a dense area and offer a wider distance when too few restaurants come back. It SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The description's limits
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `search_restaurants`, `distance_m` and `distance` 100, says restaurants may be farther than `distance` and are not ordered by distance, and has none of `Cloudflare`, `solver` or `challenge`

### Requirement: Nearby results take a genre
A search MAY take a `genre`, a Japanese name of the genre tree. The request SHALL carry the parameter of its own level (`cat1`, `cat2` or `cat3`) and the codes of the levels above it, from `cat0`, and it sets the category. A `category` that differs from that of the genre SHALL fail as an invalid query naming `genre`, before any request.

#### Scenario: Sushi
- **WHEN** a search around a point gives genre 寿司 and the tree is stored
- **THEN** the request carries `cat0=RC`, `cat1=RC01` and `cat2=RC0102`, and the total is that of the sushi restaurants in the area

#### Scenario: A genre that disagrees with the category
- **WHEN** a search gives genre 寿司 and category `bar`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["genre"]`

### Requirement: A genre that does not resolve is an error
A `genre` that is on no list of a complete tree SHALL fail as `genre_not_found`, saying so and pointing to `list_genres`; one on nodes of different branches as `genre_ambiguous` with its alternatives; one not found while the tree is incomplete as `genres_loading` with how far the crawl has got, or, once the crawl is over with failed lists, as the kind of the latest failure. No map request SHALL be sent, and no results SHALL be returned with the genre ignored.

#### Scenario: The tree is loading
- **WHEN** a search gives a genre, and the crawl has not stored the list that holds it
- **THEN** it fails as `genres_loading`, with how far the crawl has got

#### Scenario: A genre that is not on the list
- **GIVEN** the crawl is complete
- **WHEN** a search gives genre 焼鳥, which is not a name of the tree
- **THEN** it fails as `genre_not_found`, pointing to `list_genres`

#### Scenario: An ambiguous genre
- **WHEN** a search gives a name that is on nodes of two branches
- **THEN** it fails as `genre_ambiguous` with both as alternatives

### Requirement: A refresh of the tree is told in the answer
When a search resolves a genre from a stale list, its result SHALL carry a `note` saying that the genres are being refreshed. A result that used no stale list SHALL carry no `note`.

#### Scenario: Stale list
- **GIVEN** the list that holds a genre is older than the maximum age
- **WHEN** a search gives that genre
- **THEN** the result is the search's own, with a `note` that the genre list is being refreshed

### Requirement: The tool description covers genres, overlap and the limit
The `search_around_point` description SHALL say that `genre` is a Japanese name from `list_genres`, to be called first when the name is not known; that a place can be in several categories and genres, so totals of siblings do not add up; and that only the first 1,200 results of a query can be read, so a narrower search is the way to see the rest. It SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The description's additions
- **WHEN** the tools are listed
- **THEN** the description of `search_around_point` names `list_genres`, "several categories" and 1,200, and has none of `Cloudflare`, `solver` or `challenge`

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
