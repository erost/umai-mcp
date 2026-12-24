# Spec Delta

## ADDED Requirements

### Requirement: A tool searches around a point
The server SHALL provide a tool `search_nearby` taking `latitude` and `longitude` in degrees and a `distance` in metres, an integer from 100 to 5000, 500 by default. It SHALL return the total of the area searched, the restaurants of one page, and `last_page`. Each restaurant SHALL hold its id, name, page URL, rating, review count, genres, budget bands, nearest station and `distance_m`, the metres from the given point.

#### Scenario: Around Tokyo Tower
- **WHEN** a search is made at latitude 35.6586, longitude 139.7454 with the default distance
- **THEN** the result has a total, up to 20 restaurants each with `distance_m`, and `last_page`

#### Scenario: A point with no restaurants
- **WHEN** a search is made at a valid point outside Japan
- **THEN** the result has total 0 and no restaurants, and it is not an error

### Requirement: Coordinates and distance are validated
A latitude that is not a finite number from -90 to 90, a longitude that is not a finite number from -180 to 180, a distance that is not an integer from 100 to 5000, or a page that is not a positive integer SHALL fail as an invalid query naming that argument, before any request.

#### Scenario: Latitude out of range
- **WHEN** a search gives latitude 200
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["latitude"]`

#### Scenario: Distance out of range
- **WHEN** a search gives distance 50
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["distance"]`

### Requirement: The site sees only a coarse area
The area requested from tabelog.com SHALL be the circle's bounding box widened outward to a grid of 0.0025°, so that the request holds no given coordinate. The total and the pages SHALL be those of that area, which MAY include restaurants beyond the distance.

#### Scenario: The box is snapped
- **WHEN** a search is made at latitude 35.6586, longitude 139.7454 within 500 m
- **THEN** every coordinate in the request is a multiple of 0.0025 and contains the circle, and the given latitude and longitude do not appear in it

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
A search SHALL take a `page`, 1 by default, and a `sort` of `standard` or `ranking`, sent as the site's `trend` and `rt` order; another sort SHALL fail as an invalid query naming `sort`. Pages hold 20 restaurants. A page past the end of a non-empty area SHALL fail as an invalid query naming `page`.

#### Scenario: Ranking
- **WHEN** a search is made with sort `ranking`
- **THEN** the request carries `SrtT=rt` and the restaurants come in the site's ranking order

#### Scenario: Page 2
- **WHEN** a search is made for page 2
- **THEN** the request carries `pg=2` and the restaurants differ from those of page 1

#### Scenario: A page past the end
- **WHEN** a search asks for page 30 of an area with 265 restaurants
- **THEN** it fails as an invalid query whose fields are `["page"]`

### Requirement: Nearby results take a budget and a category
A search MAY take `budget_min` and `budget_max`, the dinner budget bands of `search_restaurants` and with the same validation, and a `category` of `restaurant`, `ramen`, `cafe_sweets`, `bar`, `ryokan` or `other`. They SHALL be sent as the site's budget parameters and `cat0`, and narrow the total.

#### Scenario: Ramen
- **WHEN** a search around a point gives category `ramen`
- **THEN** the request carries `cat0=MC`, and the total is that of the ramen restaurants in the area

#### Scenario: Budget band
- **WHEN** a search gives `budget_min` 3000 and `budget_max` 4000
- **THEN** the request carries the matching `LstCos` and `LstCosT` with the dinner price type

### Requirement: Access to the map answer
A search SHALL send one request, through the client's pacing, robots.txt check and cache, and with no solver. A challenged answer SHALL fail as `tabelog_blocked`; a network error as `tabelog_unreachable`; an answer that is not the map's XML as `tabelog_unavailable`.

#### Scenario: One request
- **WHEN** a search is made
- **THEN** exactly one request is sent

#### Scenario: Unexpected answer
- **WHEN** tabelog.com answers with a page that is not the map's XML
- **THEN** the search fails as `tabelog_unavailable`

### Requirement: The tool description guides coordinates
The `search_nearby` description SHALL tell the model to read the user's position from a location tool when its host has one and the user's request needs it, to ask the user otherwise, never to guess it, and to use a landmark's known coordinates. It SHALL tell the model that restaurants may lie beyond `distance`, that `distance_m` says how far each is, and that it names no challenge handling or solver.

#### Scenario: The description names the steps
- **WHEN** the tools are listed
- **THEN** the description of `search_nearby` names a location tool, asking the user, a landmark's coordinates, `distance_m` and "beyond", and has none of `Cloudflare`, `solver` or `challenge`
