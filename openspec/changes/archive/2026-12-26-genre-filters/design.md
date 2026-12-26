# Design

## D1. The category tree

The site's search form loads the tree from three XML lists (checked 2026-12-25, plain requests, no solver): `/xml/list_category1?Cat=<broad code>&type=search`, `/xml/list_category2?LstCat=<code>&type=search` and `/xml/list_category3?LstCatD=<code>&type=search`. Each answers `<item name="…" optval="…"/>` entries; `optval` `0` is the "all" entry. A crawl found 6 broad lists, 16 level-1 items, 117 level-2 items and 220 level-3 items, 139 requests and 239 distinct names. A level-2 list does not show whether the node has children, so every one of the 117 is fetched; 84 of them hold one level-3 item with the node's own name, the other 33 hold 136 variants.

The codes narrow the map search as `cat0` to `cat3`: in a box around Tokyo Tower, `cat0=RC` 1,830, `cat1=RC01` 688, `cat2=RC0102` 89, `cat3=RC010201` 79 and `cat3=RC010202` 11 (a level-3 code works on its own too). The lists are undocumented and used by the site's own form: the risk is accepted as for the map's answer, with a reader that has a fixture and a live test.

The tree is not the 46 slugs of `search_restaurants`: more codes than slugs, at different depths, and unchecked one to one. Nothing maps them.

## D2. Learnt at runtime, in its own store

No name or code is committed (AGENTS.md); fixtures use generated names. The tree has its own SQLite file in the data directory (`genres.sqlite3`), its own store class and format version, apart from the location catalogue: discarding one never discards the other. It holds each list with its fetch time. This depends on #76: the data directory must be required, or the crawl would be thrown away at each start.

## D3. The crawl

A background task in the server's own process, started from the lifespan, through the existing client (pacing, robots.txt, cache), one request at a time; a second process would pace on its own and share the database. Breadth-first: the broad lists, then level 1, then level 3; each list is saved when it is fetched, so a name works as soon as its list is stored. A stopped crawl keeps what it saved, and the next one fetches the missing or stale lists. At most one crawl runs at a time. A fetch that fails (a challenge, the network, an unreadable answer) does not stop the crawl (maintainer, 2026-12-26: it may be a hiccup, and the queue goes on): the list is marked failed in memory with its kind and time, logged as a warning, and the lists below it, which are not known, are skipped. The failed lists are the identifiable part of the tree: a list is missing and has a failure, and a crawl at the end says how many. Nothing retries them on its own, so a server that is not used makes no further request and an old version left running against a changed site cannot retry for ever. They are tried again only on demand: a genre search or `list_genres` call that finds a list not stored or stale starts a crawl of those lists, except those whose last failure is less than `UMAI_MCP_GENRE_RETRY_INTERVAL` seconds old (default and minimum 1,800, 30 minutes; a setting, but not below the minimum, so it cannot be set to spam the site). Only what is missing, stale or failed is fetched, never a stored list that is fresh. No count of retries is kept: a failure at the site's end (a block, an outage) makes every list fail, which costs at most one crawl's 139 requests per interval, only while someone uses genres, and a hiccup costs the one list. The times are kept in memory, so a start has none and `startup` always crawls what is missing: the interval limits what tool calls cause, not what an operator's restart does. A stale list that fails to refresh is a failure of the same kind: it is recorded the same way, keeps being used, and is not fetched again before the interval is over. The tree is complete when the six broad lists are stored and every list that a stored list leads to is stored (so a fresh install whose broad lists all failed is not complete); a stale list counts, since it is used. A name not stored fails as `genres_loading` while a crawl is running or about to start, as the kind of the latest failure once it is over with failed lists (the name may be in a failed list; not `genres_loading` forever), and as not found once complete. It takes about 7 minutes at the default pacing, once per age.

`UMAI_MCP_GENRE_MODE`: `startup` (default) starts it at launch when a list is missing or stale; `lazy` waits for a genre search or `list_genres`. There is no off (maintainer, 2026-12-25): the crawl is the only way to learn the tree. Level 3 comes last, so variants such as 焼き鳥 work after about 7 minutes and level-2 names after about 1; the crawl is not reordered, since popular genres can't be known in advance.

## D4. Age

`UMAI_MCP_GENRE_MAX_AGE` (default 15,552,000 s, 180 days), per list, from its fetch time, in line with `catalogue_max_age`. Using a genre does not renew it: the age is the age of the data, and renewing it by use would keep the most used codes from ever being re-read. A stale list is used and fetched again in the background, and replaced only when the new one is read. A result that used a stale list carries a `note`.

## D5. Resolution

Names are NFKC-normalised and matched exactly; the server does not rank near names, since the model reads the list. A name on several nodes of one branch (寿司 is `RC0102` and `RC010201`; 105 of the 239 names repeat so) is one genre, the shallowest node, which includes its children. Only a name in different branches is ambiguous (その他, under 和食 and under `ZZ`). The found node gives `cat0` from its root, its own level's parameter, and the codes of the levels above it. While the crawl is incomplete a name that is not stored is `genres_loading`, never not found, since its list may not be fetched yet.

## D6. `list_genres`

A flat list of every genre with its parent (和食 > 寿司), without codes; a name in two branches (その他) is listed for each, with its own parent, so the model can pick the branch, about 239 names (a few thousand tokens at most). No argument: an optional filter was considered and dropped, as the list is small. It reads the store only. It exists because the names can't be an enum in the schema, as the prefectures and slugs are. Its description limits it to `search_around_point` and names `search_restaurants` as having its own slugs, so the two are not mixed.

## D7. Overlap and the 1,200 limit

Categories overlap by genre: a place is in a category for each of its genres. Around Tokyo Tower, 73 of 553 places (13 %) were in two or three of five categories (checked 2026-12-25); a genre filter means "has this genre" and sibling totals add up to more than the parent. The site serves at most 1,200 results per query, at any page size (page 60 at 20 per page, 24 at 50, 12 at 100), and pages past it repeat the last real one without an error; `search_around_point` already caps at page 60, but `total` counts everything. Both go into the tool description and README.

## Risks / Trade-offs

- **A code the site does not know is ignored**, and the answer is every restaurant (`cat3=ZZ0000XX` gave the unfiltered 2,904). A retired code, 6 months old at worst, would return unfiltered results as if filtered. Only codes from the stored tree are sent, the age bounds the risk, and the refresh reads what the site has today. Retired codes are expected to be rare and niche.
- The first run costs 139 requests and about 7 minutes, in the background. In `lazy` mode the first genre user gets `genres_loading`; in `startup` mode every new install sends the requests, even if genres are never used.
- The lists are undocumented and may change; the reader's fixtures and live test notice, and `tabelog_unavailable` covers a break.
- A fifth tool for every client, and its description must keep it from being used with `search_restaurants`.
