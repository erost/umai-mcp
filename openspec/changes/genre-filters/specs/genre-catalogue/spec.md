## Purpose

Keeps the tabelog.com category tree (genres under the six broad categories) learnt at runtime, so names can be resolved to the map search's codes without shipping them, and lets MCP clients list the names.

## ADDED Requirements

### Requirement: No genre names or codes ship with the server
The server SHALL NOT ship, in its code, data files, package or container image, any genre name or code of the tree below the six broad categories. They SHALL only be learnt at runtime from tabelog.com's category lists and kept in the data directory.

#### Scenario: Fresh start
- **GIVEN** an empty data directory
- **WHEN** the server starts
- **THEN** it knows the six broad categories and no genre below them

### Requirement: The tree is learnt breadth-first and saved as it goes
The crawl SHALL read the category lists level by level, the 6 broad ones, then every level-1 item's list, then every level-2 item's list, skipping the "all" entry of each list. It SHALL save each list when it is fetched, so a name is known as soon as its list is, and SHALL send one request at a time through the client's usual pacing, with no solver.

#### Scenario: A name found before the crawl ends
- **GIVEN** the crawl has stored the level-1 and level-2 lists and some level-3 lists
- **WHEN** a name from a stored list is looked up
- **THEN** it is found, though the tree is not complete

### Requirement: The crawl starts by the configured mode
`UMAI_MCP_GENRE_MODE` SHALL be `startup` (the default) or `lazy`; any other value, including `off`, SHALL be a configuration error. In `startup` mode the crawl SHALL start in the background when the server starts and a list is missing or older than the maximum age. In `lazy` mode it SHALL start at the first genre search or `list_genres` call that finds one, and at most one crawl SHALL run at a time.

#### Scenario: Startup mode
- **GIVEN** the mode is `startup` and no list is stored
- **WHEN** the server starts
- **THEN** the crawl starts in the background and tools answer meanwhile

#### Scenario: Lazy mode
- **GIVEN** the mode is `lazy`
- **WHEN** the server starts, and then `list_genres` is called
- **THEN** no request is sent at start, and the call starts the crawl

#### Scenario: A mode that does not exist
- **WHEN** the mode is `off`
- **THEN** startup fails with a configuration error naming `UMAI_MCP_GENRE_MODE`

### Requirement: Lists age one by one and a stale tree is still used
Each list SHALL be kept for `UMAI_MCP_GENRE_MAX_AGE` seconds (default 180 days) from the time it was fetched; using a genre SHALL NOT renew it. A stale list SHALL still be used, and SHALL be fetched again in the background; the old list SHALL be replaced only when the new one is read. A crawl that stops SHALL leave the stored lists in place, and the next one SHALL fetch only the missing or stale lists.

#### Scenario: Stale list
- **GIVEN** a stored list is older than the maximum age
- **WHEN** a genre from it is used
- **THEN** the genre is resolved from the stored list and a refresh of that list starts in the background

#### Scenario: Interrupted crawl
- **GIVEN** the server stopped halfway through a crawl
- **WHEN** it starts again and a crawl is due
- **THEN** the lists already stored are kept and only the others are fetched

### Requirement: Names resolve exactly, one genre per name down a branch
A genre name SHALL be matched exactly after NFKC normalisation. A name on several nodes of one branch (such as 寿司 at level 2 and level 3) SHALL be one genre, the shallowest node. A name on nodes of different branches SHALL be ambiguous. A name found in no stored list SHALL be `genres_loading` while the crawl is incomplete and not found once it is complete.

#### Scenario: A name repeated down a branch
- **WHEN** the name 寿司 is looked up
- **THEN** it resolves to the level-2 node, with no ambiguity

#### Scenario: A name in two branches
- **WHEN** a name is on nodes in two different branches
- **THEN** it is ambiguous, with both nodes and their parents

#### Scenario: A name not stored
- **WHEN** a name is in no stored list
- **THEN** it is `genres_loading` while the crawl is incomplete, and not found when it is complete

### Requirement: A tool lists the genres
The server SHALL provide a tool `list_genres` with no argument. It SHALL return every stored genre name once, with its parent and without codes, and SHALL send no request to tabelog.com. While the crawl is incomplete it SHALL say so, and how far it has got; with nothing stored it SHALL fail as `genres_loading`. Its description SHALL say it is only for the `genre` of `search_around_point`, that `search_restaurants` takes its own slugs, and that one call per conversation is enough.

#### Scenario: Listing the genres
- **GIVEN** the tree has been learnt
- **WHEN** `list_genres` is called
- **THEN** it returns each name once with its parent, and no request is sent

#### Scenario: Listing during the crawl
- **WHEN** it is called and only part of the tree is stored
- **THEN** it returns the names stored and says the list is incomplete and how far the crawl has got

#### Scenario: The description's limits
- **WHEN** the tools are listed
- **THEN** the description of `list_genres` names `search_around_point` and `search_restaurants`, and has none of `Cloudflare`, `solver` or `challenge`
