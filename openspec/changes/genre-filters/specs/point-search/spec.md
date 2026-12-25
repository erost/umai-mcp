## ADDED Requirements

### Requirement: Nearby results take a genre
A search MAY take a `genre`, a Japanese name of the genre tree. It SHALL be sent as the code of its level (`cat1`, `cat2` or `cat3`) with the broad category above it as `cat0`, and it sets the category. A `category` that differs from that of the genre SHALL fail as an invalid query naming `genre`, before any request.

#### Scenario: Sushi
- **WHEN** a search around a point gives genre 寿司 and the tree is stored
- **THEN** the request carries `cat0=RC`, `cat1=RC01` and `cat2=RC0102`, and the total is that of the sushi restaurants in the area

#### Scenario: A genre that disagrees with the category
- **WHEN** a search gives genre 寿司 and category `bar`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["genre"]`

### Requirement: A genre that does not resolve is an error
A `genre` that is on no list of a complete tree SHALL fail as `genre_not_found`, saying so and pointing to `list_genres`; one on nodes of different branches as `genre_ambiguous` with its alternatives; one not found while the crawl is incomplete as `genres_loading` with how far the crawl has got. No map request SHALL be sent, and no results SHALL be returned with the genre ignored.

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
