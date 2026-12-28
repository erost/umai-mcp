# umai-mcp

An unofficial [MCP](https://modelcontextprotocol.io) server to search restaurants on [tabelog.com](https://tabelog.com).

> [!NOTE]
> Not affiliated with, endorsed by or sponsored by Kakaku.com, Inc. or Tabelog.
> 食べログ and Tabelog are trademarks of Kakaku.com, Inc.

> [!IMPORTANT]
> A personal, non-commercial project, for one person looking up restaurants through their own MCP
> client. Do not run it as a shared or commercial service, or to redistribute tabelog.com's data:
> see [Scope and fair use](#scope-and-fair-use).

## Tools

- **`search_restaurants`**: restaurants in a prefecture, optionally narrowed to a place and a
  genre, sorted like the site's own lists; returns one page (up to 20) and the total. See
  [Pages and radius](#pages-and-radius) and [Lunch and budget](#lunch-and-budget).
  The place is a Japanese name (see [Place names](#place-names)) or codes from
  `find_locations`. Your MCP client translates romaji: "yakitori around Ebisu station" becomes
  `prefecture=tokyo`, `location=恵比寿駅`, `genre=yakitori`, and the server searches
  `/tokyo/A1303/A130302/R1528/rstLst/yakitori/` (or, without a solver, 恵比寿駅's own page: see
  [Cloudflare challenges](#cloudflare-challenges)).
- **`search_around_point`**: restaurants around coordinates: the user's position, a landmark, an
  address. See [Around a point](#around-a-point).
- **`list_genres`**: the genre names `search_around_point` takes, each with its parent. See
  [Genres around a point](#genres-around-a-point).
- **`find_locations`**: looks one place up by its Japanese name, or lists the areas of a
  prefecture, the sub-areas of an area or the stations of a sub-area (see
  [Finding locations](#finding-locations)).
- **`get_restaurant_details`**: one restaurant's details, by the `id` or the URL a search returned
  (see [Restaurant details](#restaurant-details)).

### Choosing a search

The tools' descriptions tell the model which search fits; it follows the request and the reply, since it
cannot know beforehand whether a solver is set.

| | `search_restaurants` | `search_around_point` |
|---|---|---|
| Where | A name on tabelog.com's place tree (station, area, city, town) or its codes | Coordinates: the user's position, a landmark, an address, a shop |
| Genre | Its own slugs | Japanese names from `list_genres` (not interchangeable, never converted) |
| Lunch, station `radius`, `review_count` / `new_open` sorts | Yes | No |
| Distance | `radius` around a station (300 to 10000 m) | `distance` 100 to 5000 m, `distance_m` on each result; a box, not a circle, not nearest first |

- A place-tree name given only as "near" the user, where both fit: the model asks which search the
  user wants. A landmark, an address or a shop goes straight to the coordinates.
- `status: partial` (some requested criteria were not applied): the model tells the user which, and
  may offer the point search only with coordinates and only for a genre, the `standard` / `ranking` sort
  or a dinner budget, never for lunch, `radius`, `review_count` or `new_open`.
- `tabelog_blocked` on page 1: the model says the search failed and may offer the point search with
  coordinates. On a later page it says that page could not be retrieved and offers to try again: a
  point search is a different box in a different order and cannot continue the list.

### Restaurant details

`get_restaurant_details` takes `restaurant`: an id such as `13000001`, or the restaurant's
`https://tabelog.com/…` page URL. The reply has `status`, `id`, `url`, `name` and:

- `status: "complete"`: `details`, read from the restaurant's page: `address`, `opening_hours`,
  `closed_days`, `budget`, `phone`, `reservations` and `access`, and, when the page shows them,
  `seats`, `private_rooms`, `smoking`, `payment_methods`, `service_charge`, `parking`, `website` and
  `opened`. Each value is the page's text with its line breaks (opening hours are not split into
  days); what the page doesn't show is left out.
- `status: "partial"`: only `summary`, the restaurant as a recent search listed it. The full
  details could not be retrieved.

`summary` is also there on a complete reply when a recent search listed the restaurant. Errors
(see [Errors](#errors)): `restaurant_not_found` for an id or page tabelog.com doesn't have, and
`invalid_query` (with `fields: ["restaurant"]`) for a value that is neither an id nor a restaurant
URL.

What the server learns is kept in memory only, for `UMAI_MCP_RESTAURANT_CACHE_TTL` (12 hours by
default): the restaurants a search listed, up to 1000, and the pages it read.

### Pages and radius

`search_restaurants` returns 20 restaurants at a time. `page` (1 by default) asks for another: the
reply says its `page` and the `last_page` there is for these criteria, at most 60 (tabelog.com
serves 1,200 restaurants per search; `UMAI_MCP_SEARCH_MAX_PAGE` can lower that, not raise it). One call fetches
one page, so "more" is another call with the next page. A page that doesn't exist is an
`invalid_query` with `fields: ["page"]`. Pages after the first need the list page: when it can't be
retrieved the search fails with `tabelog_blocked` rather than showing page 1 again.

`radius` is the distance around a station in metres: 300, 500, 800 (the site's default), 1000,
3000, 5000 or 10000. 800 is accepted, but it is the site's default and it has no code to send, so it
is the same search as no radius. A radius is only for station searches (`invalid_query` with `fields: ["radius"]`
otherwise, or for another distance). With a name, give `kind: "station"` or a station's name: a name that is
then found to be something else fails the same way (before any restaurant page is fetched), and a `kind`
other than `station` fails before any request. Like the genre and the sort order, it is a criterion: the
reply's `criteria` says which radius was asked for and which one the results reflect.

### Lunch and budget

`meal: "lunch"` limits the search to lunch (`/tokyo/A1302/rstLst/lunch/udon/`). A lunch search lists
every lunch restaurant of the place: the server asks for "no budget limit" explicitly, because
tabelog.com's own lunch page for a place with no genre is limited to ¥2,000. With `meal` the `ranking`
sort is the site's lunch ranking.

`budget_min` and `budget_max` are amounts in yen: the dinner budget, or the lunch budget when `meal` is
`lunch`. They must be one of tabelog.com's budget bands: 1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000,
15000, 20000, 30000, 40000, 50000, 60000, 80000 or 100000. Any other amount, or a minimum above the
maximum, is an `invalid_query` with the `fields` at fault (`["budget_max"]`, or
`["budget_min", "budget_max"]` for the order); nothing is rounded. The tool lists the bands, so a
client can ask the user which one they mean for an amount in between.

`meal` and the budget are criteria, like the genre and the sort order: without a solver the server
can't ask for them, serves the place's own page, and says so (`status: "partial"`, with the criteria
asked for and those the results reflect).

### Around a point

`search_around_point` takes `latitude` and `longitude` in degrees and a `distance` in metres (100 to
5000, 500 by default), and lists the restaurants around that point, 20 at a time, with the total.
It has `page`, `sort` (`standard` or `ranking`), the dinner `budget_min` / `budget_max` (the bands
above), a broad `category` (`restaurant`, `ramen`, `cafe_sweets`, `bar`, `ryokan`, `other`) and a
`genre` (see [Genres around a point](#genres-around-a-point)). It has no lunch: use
`search_restaurants` for that, and for a station, area or city by name.
Each restaurant has its summary, as in `search_restaurants`, and `distance_m`: the metres from the
point.

The tool doesn't know where anyone is. For "near me" the model uses its host's location tool, if
there is one, or asks you; for "near Tokyo Tower" it uses the coordinates it knows or looks up. Nothing
is guessed.

- **A box, not a circle, and not nearest first.** The area searched is the circle's bounding box,
  widened to the grid below: at 500 m about 1.4 × 1.1 km (1.5 km², against the circle's 0.8 km²), at
  100 m about 450 × 560 m. Some restaurants lie beyond `distance` (`distance_m` says by how much),
  `total` counts the whole box, and the restaurants come in the site's own order, not by distance.
  In a dense area the total is in the hundreds or thousands (500 m around a big station: several
  thousand), so the tool's description tells the model to start with 100 m and offer a wider distance
  if too few restaurants come back. Sorting by distance and cutting to the exact circle are not done.
- **tabelog.com never sees your point.** It is sent only the box around the point, widened outward to
  a grid of 0.0025° (about 250 m), so the request holds no coordinate you gave. The point is not
  logged, cached, kept or put in an error either; distances are computed here, from the exact point.
- A point with no restaurants, such as one outside Japan, gives a total of 0. A page past the last one
  is an `invalid_query` naming `page`.
- **Only the first 1,200 results of a query can be read**, whatever the total says: the site serves
  no more (page 60 at 20 per page), and the tool's `last_page` stops there. To see the rest, narrow
  the search: a smaller `distance`, a `genre`, a budget.
- **A place can be in several categories and genres**, so the totals of sibling categories or genres
  do not add up to their parent's: around Tokyo Tower, 13 % of the places were in two or three of
  five categories. A `genre` or `category` means "has this".
- It reads the site's own map search, one request per search, with no solver. That endpoint is not a
  documented API and may change; if it does the tool answers `tabelog_unavailable`.

### Genres around a point

`search_around_point` takes a `genre`: a Japanese name exactly as
`list_genres` gives it (matched after Unicode normalisation, no near-name guessing: the model reads
the list). A genre sets its category, so a `category` that disagrees is an `invalid_query` naming
`genre`. `list_genres` takes no argument, sends no request and returns every genre with its parent
(a first-level genre's parent is its broad category), without codes. A name that is
under more than one parent is listed for each, and a search with it fails as
`genre_ambiguous` with the alternatives. The tools' descriptions tell the model to call `list_genres`
first when it does not know the name, once per conversation. `search_restaurants` keeps its own
genre slugs.

The genres are tabelog.com's data and are **not shipped**: the server learns them from the site's
category lists (the lists its own search form loads), in the background, and keeps them in
`genres.sqlite3` in `UMAI_MCP_DATA_DIR`.

- **The first crawl is about 140 requests**, one at a time at the usual pace: about 7 minutes at the
  default 3 s. It needs no solver. It reads the lists level by level and saves each as it arrives,
  so a name works as soon as its list is stored, and a stopped crawl resumes where it was. Until
  then a genre that is not stored yet answers `genres_loading`, with how far the crawl has got, and
  `list_genres` lists what is known and says it is incomplete.
- **It is repeated once per list age** (180 days), per list and not renewed by use. A stale list is
  still used, and fetched again in the background; the answer carries a `note` saying so, since a
  genre the site retired in the meantime may not filter.
- `UMAI_MCP_GENRE_MODE`: `startup` (the default) crawls when the server starts, so a server that
  runs always has the tree, and sends those requests even if genres are never used; `lazy` waits for
  the first genre search or `list_genres`. There is no off.
- **A list that fails is skipped and logged**, and the crawl goes on with the others (a hiccup
  costs one list). Nothing retries it on its own: a server nobody uses makes no further request. A
  genre search or `list_genres` call that finds a list missing or stale fetches those lists again,
  but not one that failed less than `UMAI_MCP_GENRE_RETRY_INTERVAL` (30 minutes, also the lowest
  value) ago. A name in a list that failed answers with the kind of the failure (`tabelog_blocked`,
  `tabelog_unreachable` or `tabelog_unavailable`), not `genre_not_found`.
- A genre the site does not know is silently ignored by its map search (the answer is unfiltered),
  so only codes from the stored tree are sent.

### Place names

A place name (`location` for `search_restaurants`, `name` for `find_locations`; both tools
resolve names the same way) must match exactly one place in the prefecture, as tabelog.com's own
search box suggests it: a station (恵比寿駅), a sub-area, a city or ward (中野区) or a town. There is no
guessing: no partial match, no "closest" place, no broader place.

- A name that several places share fails with `location_ambiguous` and lists them as
  `alternatives`, each with tabelog.com's spelling and its kind: `本町` in Tokyo gives
  `本町(東京都 渋谷区)`, `本町(東京都 中野区)` and others, all of kind `town`. Your MCP client
  asks you which one you mean, then sends that `name` back with its `kind`.
- A name that matches nothing fails with `location_not_found`, listing the other places
  tabelog.com suggested, if any (`上野` in Tokyo suggests `上野駅`).
- `kind` (`prefecture`, `area`, `sub_area`, `city`, `town` or `station`) keeps only that kind
  of place; it never completes a name: `恵比寿` with kind `station` doesn't find `恵比寿駅`.
- Areas (`A1303`) are reached by code only: tabelog.com doesn't suggest them by name.
- A new name costs one suggestion request and at most three redirect reads (about 3 s each);
  the answers are kept with the location catalogue and reused for 30 days
  (`UMAI_MCP_CATALOGUE_MAX_AGE`).

### Finding locations

`find_locations` takes a `prefecture` and one of:

- nothing: the prefecture's areas, e.g. `A1311` 上野・浅草・日暮里 for `tokyo`;
- `parent`, an area or sub-area code: its sub-areas (`A1311` → `A131101` 上野・御徒町・湯島…) or
  its stations (`A131101` → `R1157` 上野駅…); a station has none;
- `name`, with an optional `kind`: the one place that name means, with the codes above it, or
  the same `location_ambiguous` / `location_not_found` error as `search_restaurants`
  ([Place names](#place-names)). `神谷町駅` gives the station `R2744`, in sub-area `A130704` and
  area `A1307`.

```json
{"locations": [{"kind": "station", "code": "R1157", "name": "上野駅",
  "area": {"code": "A1311", "name": "上野・浅草・日暮里"},
  "sub_area": {"code": "A131101", "name": "上野・御徒町・湯島"}, "...": "..."}]}
```

Errors are the same JSON objects as a search's ([Errors](#errors)); `invalid_query` names
`prefecture`, `name`, `parent` or `kind`. Cities and towns are found by name only: tabelog.com
has no list to browse them.

### The location catalogue

tabelog.com places restaurants in a tree: prefecture → area (`A1303`, 渋谷・恵比寿・代官山) →
sub-area (`A130302`, 恵比寿) → station (`R1528`, 恵比寿駅). Only the 47 prefectures ship with the
server. Everything below them is learnt at runtime, from tabelog.com's location lists when you
browse a level, from the places names resolve to, and from the result pages searches fetch
anyway, and kept in a small SQLite catalogue (`catalogue.sqlite3` in `UMAI_MCP_DATA_DIR`). That
data is tabelog.com's: it stays on your machine and is never committed to this repository or
shipped in the image.

- Browsing a level costs one request the first time (about 3 s), none after. A sub-area not
  seen yet may cost two more: its area's list, and the prefecture's.
- A level's list is re-checked after 30 days (`UMAI_MCP_CATALOGUE_MAX_AGE`), the next time
  someone browses it; places no longer listed are removed with what is under them.
- An area and sub-area that the catalogue knows don't belong together fail without a request.

## Scope and fair use

umai-mcp is a personal, non-commercial project: one person looking up restaurants for
themselves through their own MCP client.

- **Personal use only.** It is not meant to redistribute, republish or resell tabelog.com's data
  (restaurant information, ratings, reviews, photos), or to build datasets from it. tabelog.com's
  [terms of use](https://tabelog.com/help/rules/) prohibit that. Do not run it as a shared or
  commercial service.
- **On demand, with one exception.** Pages are fetched only when a tool call needs them. The
  exception is the list of genre names `search_around_point` needs: about 140 small category lists,
  read in the background at the usual pace (about 7 minutes), once per 180 days, with no restaurant
  data in them. `UMAI_MCP_GENRE_MODE=lazy` waits for the first genre use instead of starting at
  launch, and nothing retries a failed list on its own. Fetched pages are cached in memory
  (`UMAI_MCP_CACHE_TTL`, 10 minutes by default) and are gone when the server stops. Only the
  location catalogue and the genre lists (place and genre names and codes, no restaurant data) are
  kept on disk, in your own data directory.
- **robots.txt.** The server never fetches paths that tabelog.com's
  [robots.txt](https://tabelog.com/robots.txt) disallows for all user agents. The rules are built
  in (last checked 2026-12-11) and updated when the site changes them.
- **Fair pacing.** At most one request at a time, at least 3 seconds apart by default
  (`UMAI_MCP_REQUEST_INTERVAL`, never less than 1 second).
- **Honest identification.** Direct requests identify the server as
  `umai-mcp/<version> (+https://github.com/erost/umai-mcp)`, not as a browser. There is no
  login: everything is anonymous.
- Always the Japanese site (it has more data than the translated editions), with `Accept-Language: ja`.

### For tabelog.com and Kakaku.com

If you represent tabelog.com or Kakaku.com and have concerns about this project, please
[open an issue](https://github.com/erost/umai-mcp/issues) or contact the maintainer through
[GitHub](https://github.com/erost). Concerns will be addressed promptly.

食べログ（株式会社カカクコム）の関係者の方で、本プロジェクトについてご懸念がございましたら、
[Issue](https://github.com/erost/umai-mcp/issues) または [GitHub](https://github.com/erost)
経由でメンテナーまでご連絡ください。速やかに対応いたします。

## Run with Docker

Released images are published to GHCR from version tags (`X.Y.Z` and `X.Y`; there is no `latest`).

Streamable HTTP (the image default) on `http://localhost:8000/mcp`:

```sh
docker run --rm -p 127.0.0.1:8000:8000 -v umai-mcp-data:/data ghcr.io/erost/umai-mcp:0.1.1
```

stdio, for MCP clients that launch the server themselves:

```json
{
  "mcpServers": {
    "umai": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm", "-e", "UMAI_MCP_TRANSPORT=stdio",
        "-v", "umai-mcp-data:/data", "ghcr.io/erost/umai-mcp:0.1.1"
      ]
    }
  }
}
```

The named volume `umai-mcp-data` keeps the location catalogue across runs. Without it, the
catalogue lives in the container and is lost with it, so place lookups start over.

### Docker compose

[`compose.yaml`](compose.yaml) runs the server over Streamable HTTP on `http://localhost:8000/mcp`,
with the catalogue on the named volume `umai-mcp-data`:

```sh
docker compose up -d
IMAGE=umai-mcp:dev docker compose up -d   # with a local `mise run docker:build`
```

#### Public endpoint

Hosted agents, such as Claude on the web, can only connect to an MCP server that is reachable
from the internet. umai-mcp has no authentication of its own: **do not expose it directly**, put
an authenticating proxy in front of it.

The example below uses [mcp-auth-proxy](https://github.com/sigbit/mcp-auth-proxy), which supports
common OIDC providers, with a
[GitHub OAuth app](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app),
and allows a single GitHub user. Keep it to yourself: see [Scope and fair use](#scope-and-fair-use).

Replace `umai.example.xyz` and `your-github-username` with your own, and set
`UMAI_GITHUB_CLIENT_ID` and `UMAI_GITHUB_CLIENT_SECRET` in a `.env` file next to the compose file
(do not commit it).

```yaml
name: umai-mcp

services:
  umai-mcp:
    container_name: umai-mcp
    image: ghcr.io/erost/umai-mcp:0.1.1
    environment:
      - UMAI_MCP_TRANSPORT=streamable-http
      - 'UMAI_MCP_ALLOWED_HOSTS=["umai-mcp:*","umai.example.xyz"]'
      - 'UMAI_MCP_ALLOWED_ORIGINS=["https://umai.example.xyz","http://localhost:*","http://127.0.0.1:*","http://[::1]:*"]'
    volumes:
      - ./umai-mcp/data:/data  # must be writable by uid 10001, see below
    networks:
      - umai-internal
    restart: unless-stopped

  mcp-auth-proxy:
    container_name: umai-proxy
    image: ghcr.io/sigbit/mcp-auth-proxy:2.11.5
    depends_on:
      - umai-mcp
    ports:
      - "127.0.0.1:33333:33333"
    volumes:
      - ./umai-proxy/data:/data
    command:
      - "--external-url=https://umai.example.xyz"
      - "--listen=:33333"
      - "--no-auto-tls=true"
      - "--github-client-id=${UMAI_GITHUB_CLIENT_ID}"
      - "--github-client-secret=${UMAI_GITHUB_CLIENT_SECRET}"
      - "--github-allowed-users=your-github-username"
      - "http://umai-mcp:8000"
    networks:
      - umai-internal
    restart: unless-stopped

networks:
  umai-internal:
    name: umai-mcp-internal
```

The catalogue is in `./umai-mcp/data`, so it is easy to back up. The server runs as uid 10001 and
must be able to write there; on Linux, create the directory before the first start:

```sh
mkdir -p umai-mcp/data
sudo chown -R 10001 umai-mcp/data
```

The proxy serves plain HTTP here (`--no-auto-tls`), so something in front of it must terminate
TLS. A [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/) does this without opening
any inbound port; it requires a domain. Point it at the proxy, never at umai-mcp itself.

### Cloudflare challenges

tabelog.com is behind Cloudflare, which answers some pages with a bot challenge instead of the
page: today every result list with a genre or a sort order (`…/rstLst/…`). A location's own page
(`/tokyo/A1303/A130302/R1528/` for 恵比寿駅) loads without a challenge and lists the place's
restaurants in the default order.

So, by default:

- every search by place works, at every depth (prefecture, area, sub-area, station), in the
  default order;
- a search with a genre or a sort order returns the place's restaurants in the default order
  instead, marked `partial`. The server never fetches the challenged list.

The server logs a warning at startup about this, and one for each search served without its
genre or sort order (`search.degraded`).

#### What a search returns

Every reply has `status` and `criteria`: what was asked for, and what the results reflect. Yakitori
around 恵比寿駅, ranked, with no solver:

```json
{
  "status": "partial",
  "criteria": {
    "requested": {"genre": "yakitori", "sort": "ranking", "radius": null, "meal": null, "budget_min": null, "budget_max": null},
    "applied": {"genre": null, "sort": "standard", "radius": null, "meal": null, "budget_min": null, "budget_max": null}
  },
  "path": "/tokyo/A1303/A130302/R1528/",
  "location_name": "恵比寿駅",
  "location": {"kind": "station", "code": "R1528", "name": "恵比寿駅", "...": "..."},
  "total": 1500,
  "page": 1,
  "last_page": 60,
  "restaurants": [{"id": "13000001", "name": "Restaurant 1", "rating": 3.52, "...": "..."}]
}
```

`total` and `restaurants` are then those of the place in general, not of yakitori places. With
everything applied, `status` is `complete` and `applied` equals `requested`. `location_name` is
the name as you gave it (`null` for codes); `location` is the place searched, with its codes and
tabelog.com's names. A city or town has `city` and `town` levels instead of `area`, `sub_area`
and `station`.

#### Errors

A search, a location lookup or a restaurant lookup that fails returns an error whose text is a JSON object: an `error` code, plus the
fields that code defines. There is no prose, and no URLs, status codes or internals (those go
to the server log as `search.failed`, `locations.failed` or `restaurant_details.failed`):

| Code | Fields | When |
|---|---|---|
| `location_ambiguous` | `alternatives` | several places have that name ([Place names](#place-names)) |
| `location_not_found` | `alternatives` (maybe `[]`) | no place has that name, or tabelog.com has no such place |
| `invalid_query` | `fields`: the arguments at fault | an argument is not valid: unknown prefecture, genre, sort, meal or kind; a page that doesn't exist; a radius that isn't one of the distances, or for a search with no station; a budget that isn't one of the bands, or a minimum above the maximum; malformed or mismatched codes; a name with codes |
| `restaurant_not_found` | none | tabelog.com has no restaurant with that id, or no page at that URL |
| `tabelog_unreachable` | none | tabelog.com can't be reached (network) |
| `tabelog_unavailable` | none | tabelog.com answers with an error, or something the server can't read |
| `tabelog_blocked` | none | even the place's own page is challenged, and can't be solved; for restaurant details, a restaurant no recent search listed, whose page can't be retrieved |

For example:

```json
{"error": "location_ambiguous", "alternatives": [{"name": "本町(東京都 渋谷区)", "kind": "town"}, {"name": "本町(東京都 中野区)", "kind": "town"}]}
{"error": "location_not_found", "alternatives": []}
{"error": "invalid_query", "fields": ["genre"]}
{"error": "tabelog_unreachable"}
```

### Metrics

With `UMAI_MCP_METRICS_PORT` set (and `UMAI_MCP_TRANSPORT=streamable-http`), the server serves
Prometheus metrics, in the text format, on that port. It is another port than the MCP one, bound to
`UMAI_MCP_HOST`; unset, nothing is served, and on `stdio` the setting is ignored with a warning.
Counting costs nothing to tool calls and sends no request to tabelog.com.

| Metric | Labels | |
|---|---|---|
| `umai_mcp_tool_calls_total` | `tool`, `outcome` | Calls by how they ended: `ok`, or the `error` code (`invalid_query`, `location_not_found`, `tabelog_unavailable`, `genres_loading`, ...), `unexpected` for a bug |
| `umai_mcp_tabelog_requests_total` | `kind`, `source`, `outcome` | Reads from tabelog.com, once however many HTTP requests they took. `kind`: `page`, `json`, `map`, `redirect`. `source`: `tool`, or `genre_crawl` for the background genre crawl. `outcome`: `ok`, `not_found`, `unreachable`, `upstream`, `unparseable`, `challenged`, `refused` |
| `umai_mcp_tabelog_cache_hits_total` | `kind` | Reads answered from the cache (not in the requests above) |
| `umai_mcp_challenges_total` | `result` | Challenges met by a read: `solved`, `solver_failed`, `still_challenged`, `solver_off`, `not_retried` (a solver is set but that kind of read never uses it). With a solver set, alert on `solver_failed` and `still_challenged` |
| `umai_mcp_store_size_bytes` | `store` | `catalogue` and `genres`: the database and its write-ahead log, read at each scrape |
| `umai_mcp_genre_tree_complete` | | 1 when the genre tree is complete, else 0 |
| `process_cpu_seconds_total`, `process_resident_memory_bytes` | | The process's CPU time and memory: **Linux only** (none on macOS) |

No response times or histograms, and no label ever holds a coordinate, name, query, id or path.
`unparseable` counts only a JSON read whose answer is not JSON; a page or map that no longer parses
shows as the tool outcome `tabelog_unavailable`, so alert on that.

```yaml
scrape_configs:
  - job_name: umai-mcp
    static_configs:
      - targets: ["umai-mcp:9100"]   # UMAI_MCP_METRICS_PORT=9100
```

The endpoint has no authentication or TLS and serves any path: keep it on a private network and
**do not expose the port publicly**. [`compose.yaml`](compose.yaml) does not publish it; a Prometheus
on the same compose network reaches it by the service name.

### Configuration

| Variable | Default | |
|---|---|---|
| `UMAI_MCP_TRANSPORT` | `stdio` (`streamable-http` in the image) | `stdio` or `streamable-http` |
| `UMAI_MCP_HOST` / `UMAI_MCP_PORT` | `127.0.0.1` / `8000` (`0.0.0.0` in the image) | HTTP bind address |
| `UMAI_MCP_ALLOWED_HOSTS` | `["localhost:*","127.0.0.1:*","[::1]:*"]` | JSON list of accepted `Host` headers |
| `UMAI_MCP_ALLOWED_ORIGINS` | `["http://localhost:*",...]` | JSON list of accepted `Origin` headers |
| `UMAI_MCP_LOG_LEVEL` | `INFO` | |
| `UMAI_MCP_LOG_FORMAT` | `auto` | `auto`, `json` or `console` (logs go to stderr) |
| `UMAI_MCP_SOLVER_MODE` | `off` | On a challenge: `off` fails the fetch (searches use the place's own page instead); `solve` retries it through the solver; `reuse` also replays the solver's cookies on later requests (currently no benefit on tabelog.com: prefer `solve`) |
| `UMAI_MCP_SOLVER_URL` | unset | Endpoint of a FlareSolverr-compatible solver; required unless the mode is `off`, rejected when it is |
| `UMAI_MCP_SOLVER_TIMEOUT` | `60` | Seconds the solver may spend on one challenge |
| `UMAI_MCP_REQUEST_INTERVAL` | `3` | Minimum seconds between requests to tabelog.com (at least `1`) |
| `UMAI_MCP_CACHE_TTL` | `600` | Seconds a page stays cached; `0` disables the cache |
| `UMAI_MCP_SEARCH_MAX_PAGE` | `60` | The highest page a search may ask for, from `1` to `60` (all tabelog.com serves) |
| `UMAI_MCP_RESTAURANT_CACHE_TTL` | `43200` | Seconds the restaurants a search listed, and the pages read for their details, are kept in memory; `0` keeps nothing |
| `UMAI_MCP_DATA_DIR` | **required**, no default (`/data` in the image) | Directory where the server keeps what it learns (the location catalogue), across restarts. The server stops at startup without it. `mise run run` uses `./data` |
| `UMAI_MCP_CATALOGUE_MAX_AGE` | `2592000` | Seconds (30 days) a location list, or a name's suggestions, stays current before it is fetched again |
| `UMAI_MCP_METRICS_PORT` | unset (off) | Port of the [metrics](#metrics) endpoint, `1` to `65535`, with `streamable-http` |
| `UMAI_MCP_GENRE_MODE` | `startup` | When the genre tree is learnt: `startup` crawls in the background at launch, `lazy` at the first genre use. No `off` |
| `UMAI_MCP_GENRE_MAX_AGE` | `15552000` | Seconds (180 days) a genre list stays current, from its fetch; a stale list is still used and refreshed in the background |
| `UMAI_MCP_GENRE_RETRY_INTERVAL` | `1800` | Seconds before a genre list that failed is tried again, and only when a genre search or `list_genres` asks. At least `1800` |

When exposing the HTTP transport under another hostname, add it to `UMAI_MCP_ALLOWED_HOSTS`.

A solver gets past tabelog.com's bot protection. It is off by default; whether to enable it is
your decision, and the [scope](#scope-and-fair-use) above applies either way: the server keeps
the same pace, cache and robots.txt limits.

## Development

Requires [mise](https://mise.jdx.dev) and Docker.

```sh
mise install        # pinned toolchain (Python, uv, ...)
mise run setup      # dependencies + git pre-commit hook
mise run check      # lint, typecheck, tests
mise run docker:build && mise run docker:smoke
mise run test -m live    # opt-in: real requests to tabelog.com (see tests/live/)
```

`UMAI_MCP_DATA_DIR` is required: the server stops at startup without it, with one line saying so.
`mise run run` sets it to `./data` (git-ignored). To run from a checkout in an MCP client:

```json
{
  "mcpServers": {
    "umai": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/umai-mcp", "umai-mcp"],
      "env": { "UMAI_MCP_DATA_DIR": "/path/to/umai-data" }
    }
  }
}
```

Parser fixtures in `tests/fixtures/html/` are synthetic: they keep the structure the
parser reads from a real page, with generated names, ids and numbers. Location codes
(`A1311`, `R1157`) are kept, location names are generated. `capture_fixture.py`
saves the real page to the gitignored `tests/fixtures/raw/` and synthesizes the fixture from
it; list pages are challenged, so capturing them needs a solver configured (a place's own
page, like `/tokyo/A1303/A130302/R1528/`, doesn't), e.g.
after tabelog.com changes its markup:

```sh
UMAI_MCP_SOLVER_MODE=solve UMAI_MCP_SOLVER_URL=http://127.0.0.1:8191 \
  uv run python scripts/capture_fixture.py '/tokyo/A1302/rstLst/udon/' restaurant_list_standard --items 5
uv run python scripts/synthesize_fixture.py restaurant_list_standard --items 5   # again, offline
mise run test --snapshot-update   # then review the snapshot diff
```

Options: `--items N` (keep the first N restaurants), `--total N` (result count), `--seed N`
(random values), `--name FORMAT` (default `Restaurant {n}`).

See [AGENTS.md](AGENTS.md) for the stack, conventions and all tasks.

## Releasing

1. In a pull request, bump `version` in `pyproject.toml` and add its section to [`CHANGELOG.md`](CHANGELOG.md), then merge it.
2. Optionally dry-run the checks first: `TAG=v0.1.0 COMMIT=origin/main mise run release:verify`.
3. Tag the merge commit and push the tag: `git tag v0.1.0 && git push origin v0.1.0`.
4. The `release` workflow verifies the tag (including that `CHANGELOG.md` has its section), builds and smoke-tests the image for each platform, publishes it to GHCR, and then creates the GitHub Release with the changelog section as its notes.

## License

[MIT](LICENSE)
