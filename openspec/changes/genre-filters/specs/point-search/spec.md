## MODIFIED Requirements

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

## ADDED Requirements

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
