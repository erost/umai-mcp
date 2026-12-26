# genre-catalogue Specification

## Purpose

Keeps the tabelog.com category tree (genres under the six broad categories) learnt at runtime, so names can be resolved to the map search's codes without shipping them, and lets MCP clients list the names.

## Requirements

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
`UMAI_MCP_GENRE_MODE` SHALL be `startup` (the default) or `lazy`; any other value, including `off`, SHALL be a configuration error. In `startup` mode the crawl SHALL start in the background when the server starts and a list is missing or stale. In `lazy` mode it SHALL start at the first genre search or `list_genres` call that finds a list missing or stale, subject to the retry interval below, and one crawl at most SHALL run at a time.

#### Scenario: Startup mode
- **GIVEN** the mode is `startup` and no list is stored
- **WHEN** the server starts
- **THEN** the crawl starts in the background and tools answer meanwhile

#### Scenario: Lazy mode at start
- **GIVEN** the mode is `lazy` and no list is stored
- **WHEN** the server starts
- **THEN** no request is sent

#### Scenario: Lazy mode at the first use
- **GIVEN** the mode is `lazy` and no list is stored
- **WHEN** `list_genres` is called
- **THEN** the crawl starts in the background, and the call answers `genres_loading`

#### Scenario: A mode that does not exist
- **WHEN** the mode is `off`
- **THEN** startup fails with a configuration error naming `UMAI_MCP_GENRE_MODE`

### Requirement: Lists age one by one and a stale tree is still used
Each list SHALL be kept for `UMAI_MCP_GENRE_MAX_AGE` seconds (default 180 days) from the time it was fetched; using a genre SHALL NOT renew it. A stale list SHALL still be used, and SHALL be fetched again in the background, unless its last refresh failed less than the retry interval ago; the old list SHALL be replaced only when the new one is read. A crawl that ends SHALL leave the stored lists in place, and the next one SHALL fetch only the lists missing or stale.

#### Scenario: Stale list
- **GIVEN** a stored list is older than the maximum age
- **WHEN** a genre from it is used
- **THEN** the genre is resolved from the stored list and a refresh of that list starts in the background

#### Scenario: Interrupted crawl
- **GIVEN** the server stopped halfway through a crawl
- **WHEN** it starts again and a crawl is due
- **THEN** the lists already stored are kept and only the others are fetched

### Requirement: Names resolve exactly, one genre per name down a branch
A genre name SHALL be matched exactly after NFKC normalisation. A name on several nodes of one branch (such as 寿司 at level 2 and level 3) SHALL be one genre, the shallowest node. A name on nodes of different branches SHALL be ambiguous.

#### Scenario: A name repeated down a branch
- **WHEN** the name 寿司 is looked up
- **THEN** it resolves to the level-2 node, with no ambiguity

#### Scenario: A name in two branches
- **WHEN** a name is on nodes in two different branches
- **THEN** it is ambiguous, with both nodes and their parents

### Requirement: A failed list is skipped and logged
Every list SHALL be fetched through the client, with its pacing, cache and robots.txt check. A fetch that fails SHALL NOT stop the crawl: the list is marked failed in memory with its time and kind (`tabelog_blocked`, `tabelog_unreachable` or `tabelog_unavailable`) and logged as a warning, and the crawl goes on with the other lists, skipping those below the failed one. Nothing SHALL retry a failed list on its own.

#### Scenario: A list fails
- **GIVEN** the crawl has stored the broad lists
- **WHEN** the fetch of one level-1 list is answered with a challenge
- **THEN** a warning is logged, that list is marked failed with `tabelog_blocked`, and the crawl goes on with the other level-1 lists and the levels below them

#### Scenario: The failed lists are known
- **GIVEN** one level-1 list failed and the rest were stored
- **WHEN** the crawl ends
- **THEN** a warning says how many lists failed, and the tree is incomplete

#### Scenario: Nothing retries on its own
- **GIVEN** a list failed
- **WHEN** a day passes with no genre search and no `list_genres` call
- **THEN** no request is sent to tabelog.com

### Requirement: Failed lists are tried again only by use, not at once
A genre search or `list_genres` call that finds a list not stored or stale SHALL start a crawl of those lists, except those whose last failure is less than `UMAI_MCP_GENRE_RETRY_INTERVAL` seconds old (default and minimum 1,800); a server start has no failures. A smaller value or one that is not a number SHALL be a configuration error.

#### Scenario: Only the failed list is tried again
- **GIVEN** one level-1 list failed more than the retry interval ago and every other list is stored
- **WHEN** a genre search or `list_genres` call finds a list not stored
- **THEN** a crawl starts that fetches that list and the lists below it, and no list that is stored and fresh

#### Scenario: Only the lists that are due
- **GIVEN** the retry interval is 1,800 seconds, and two lists failed, 10 minutes ago and 40 minutes ago
- **WHEN** a genre search finds the tree incomplete
- **THEN** only the list that failed 40 minutes ago is fetched

#### Scenario: A stale list that failed to refresh
- **GIVEN** a stored list is stale, and its refresh failed 10 minutes ago with a retry interval of 1,800 seconds
- **WHEN** a genre from it is used
- **THEN** the genre is resolved from the stored list, and no request is sent; after 40 minutes the refresh is tried again

#### Scenario: Not tried again at once
- **GIVEN** the retry interval is 1,800 seconds and the only failed list failed 10 minutes ago
- **WHEN** a genre search finds the tree incomplete
- **THEN** no request is sent

#### Scenario: A restart after a failure
- **GIVEN** the mode is `startup` and a list failed 10 minutes before the server was stopped
- **WHEN** the server starts again
- **THEN** the crawl starts at once and fetches every list not stored

#### Scenario: The interval is a setting
- **WHEN** `UMAI_MCP_GENRE_RETRY_INTERVAL` is `60`, which is under 1,800, or not a number
- **THEN** startup fails with a configuration error naming it

### Requirement: The tree is complete when all its lists are stored
The tree SHALL be complete when the six broad lists are stored and every list that a stored list leads to is stored; a stale list counts as stored. A name found in no stored list SHALL fail as `genres_loading` while a crawl is running or about to start, as the kind of the latest failure when the crawl is over and lists failed, and as not found once the tree is complete.

#### Scenario: A name not stored, crawl running
- **WHEN** a name is in no stored list and a crawl is running
- **THEN** it is `genres_loading`

#### Scenario: A name not stored, a list failed
- **GIVEN** the crawl is over and one list failed with `tabelog_blocked`
- **WHEN** a name is in no stored list
- **THEN** it fails as `tabelog_blocked`, not as `genres_loading`, since the name may be in the list that failed

#### Scenario: Nothing stored, crawl failed
- **GIVEN** the first crawl of a fresh install is over and every broad list failed with `tabelog_blocked`
- **WHEN** any genre is looked up
- **THEN** it fails as `tabelog_blocked`, and the tree is not complete

#### Scenario: A name not stored, tree complete
- **WHEN** a name is in no stored list and the tree is complete
- **THEN** it is not found

### Requirement: A tool lists the genres
The server SHALL provide a tool `list_genres` with no argument. It SHALL return every stored genre with its parent and without codes, a name on nodes of different branches once for each, with its own parent, and SHALL send no request to tabelog.com. While the crawl is incomplete it SHALL say so, and how far it has got; with nothing stored it SHALL fail as `genres_loading`, or as the kind of the latest failure once the crawl is over with failed lists.

#### Scenario: Listing the genres
- **GIVEN** the tree has been learnt
- **WHEN** `list_genres` is called
- **THEN** it returns every stored genre with its parent, a name in two branches once for each, and no request is sent

#### Scenario: Listing with nothing stored, crawl failed
- **GIVEN** nothing is stored and the first crawl is over with every broad list failed with `tabelog_blocked`
- **WHEN** `list_genres` is called
- **THEN** it fails as `tabelog_blocked`, not as `genres_loading`

#### Scenario: A name in two branches
- **GIVEN** a name is on nodes of two branches
- **WHEN** `list_genres` is called
- **THEN** the name is listed twice, each with its own parent

#### Scenario: Listing during the crawl
- **WHEN** it is called and only part of the tree is stored
- **THEN** it returns the names stored and says the list is incomplete and how far the crawl has got

### Requirement: The description of the genre tool limits its use
The description of `list_genres` SHALL say it is only for the `genre` of `search_around_point`, that `search_restaurants` takes its own slugs, and that one call per conversation is enough. It SHALL name no challenge handling, Cloudflare or solver.

#### Scenario: The description's limits
- **WHEN** the tools are listed
- **THEN** the description of `list_genres` names `search_around_point` and `search_restaurants`, and has none of `Cloudflare`, `solver` or `challenge`
