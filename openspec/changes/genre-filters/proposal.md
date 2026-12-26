# Proposal

## Why

Issue #74. `search_around_point` narrows a search only by six broad categories, so "sushi near me" or "yakitori around Tokyo Tower" can't be asked: `restaurant` counts every kind (348 of 553 places in a 500 m box around Tokyo Tower, against 28 for sushi). The map's search takes finer categories as `cat1` to `cat3`, from a tree of 16, 117 and 220 items (measured 2026-12-25) that the site's own search form loads from three XML lists. They need no solver.

The tree is not an enum we can publish: it is the site's data, large, and not one-to-one with the 46 genre slugs of `search_restaurants`. It is learnt at runtime, as locations are.

## What Changes

- **Depends on #76** (`require-data-dir`, merged): the tree is stored in the data directory, which is now required, so the crawl is not thrown away at each start.
- **New capability `genre-catalogue`**: a background crawl learns the whole tree (139 requests, about 7 minutes: 6 broad lists, 16 level-1 lists, 117 level-2 lists, breadth-first), saves each list as it is fetched, and resumes after an interruption. `UMAI_MCP_GENRE_MODE` is `startup` (default; the crawl starts when the server starts and a list is missing or stale) or `lazy` (it starts at the first genre request or `list_genres` call). There is no off. Each list is kept for `UMAI_MCP_GENRE_MAX_AGE` (180 days) from its fetch, not renewed by use; a stale list is used and refreshed in the background. A list that fails is skipped and logged, and the crawl goes on with the others; only that part of the tree is tried again. Nothing retries it on its own, so an unused server makes no further request. A genre search or `list_genres` call that finds the tree incomplete fetches the lists not stored, except those that failed less than `UMAI_MCP_GENRE_RETRY_INTERVAL` (default and minimum 30 minutes) ago. The tree is complete only when all its lists are stored.
- **New tool `list_genres`**: reads the stored tree and returns every genre with its parent and no codes, a name found in two branches (その他) once for each branch so the model can choose (issue #74 said "every name once"; this refines it); no argument, no request to tabelog.com. Its description limits it to `search_around_point`.
- **`search_around_point` takes `genre`**: a Japanese name from the tree, matched exactly after normalisation. The request carries the parameter of its own level and the codes of the levels above it, from `cat0`, and it sets the category (a `category` that disagrees is an invalid query). A name repeated down one branch is one genre, the shallowest node; only a name in different branches (その他) is ambiguous. Errors: `genres_loading` (the name may be in a list not stored yet), `genre_not_found` (pointing to `list_genres`; the server does not rank near names), `genre_ambiguous`.
- **Descriptions and README** say that a place can be in several categories and genres, so totals do not add up, and that only the first 1,200 results of a query can be read.
- **Not in this change**: `search_restaurants`' genres, shipping any names or codes, mapping the slugs to the tree, lunch, other sorts, distance sorting, a tool that rebuilds the tree.

## Capabilities

### New Capabilities
- `genre-catalogue`: the site's category tree, learnt at runtime, kept with an age, and listed to clients.

### Modified Capabilities
- `point-search`: the `genre` argument and its errors, and the description's new guidance.

## Impact

- New: a reader for the category lists (`parsers/genre_list.py`, `SELECTORS`, a synthetic fixture and its synthesis step), a genre store (its own SQLite file in the data directory), the crawl, `tools/genres.py` (`list_genres`).
- `tabelog/client.py` (the XML lists go through the existing `fetch_map` path or a sibling method, with the same pacing), `tabelog/point.py` and `tools/point.py` (`genre`), `server.py` (the crawl in the lifespan), `config.py` (three settings), README, `AGENTS.md`, `scripts/smoke.py` (five tools).
- No new dependency; selectolax reads the XML as for the map's answer.
- Tools go from four to five.
