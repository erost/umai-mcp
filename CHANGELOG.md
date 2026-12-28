# Changelog

All notable changes to umai-mcp are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html); until 1.0.0 a minor version may change
tools, arguments or settings.

## [0.1.1] - 2026-12-28

No changes to tools, arguments or settings.

### Changed

- The in-memory page cache compresses pages and is capped by size (16 MiB of compressed text)
  instead of by count (128 pages), to bound the memory it uses.
- Updated dependencies: `mcp` 2.4.1 and `httpx2` 2.18.2.

### Fixed

- A qualified place name now reuses the cached suggestions for its base name instead of asking
  tabelog.com again.
- Expired suggestions are removed from the location catalogue instead of piling up.

### Documentation

- The README shows how to expose the server to hosted agents behind an authenticating proxy, with a
  Docker Compose example.

## [0.1.0] - 2026-12-26

First release: an unofficial MCP server to search restaurants on tabelog.com, over `stdio` or
Streamable HTTP, published as a multi-architecture image (`ghcr.io/erost/umai-mcp`).

### Tools

- `search_restaurants`: restaurants in a prefecture, narrowed to a place (a Japanese name, or codes
  from `find_locations`), a genre, a sort (`standard`, `ranking`, `review_count`, `new_open`), an
  optional `lunch` meal, a budget band and a station `radius`; 20 per page. Every answer says whether all the
  requested criteria were applied (`status`, `criteria`).
- `search_around_point`: restaurants around coordinates (the user's position, a landmark, an
  address), with a `distance` of 100 to 5000 m, a broad `category`, a `genre`, a `standard` or
  `ranking` sort and a dinner budget; each result has `distance_m`. tabelog.com is sent only a box
  snapped to a 250 m grid, never the exact point.
- `list_genres`: the genre names `search_around_point` takes, each with its parent.
- `find_locations`: looks a place up by its Japanese name, or lists the areas, sub-areas and
  stations below a place.
- `get_restaurant_details`: one restaurant's details, by the id or URL a search returned.
- The tool descriptions and the server instructions tell the model which search fits (a place by
  name or coordinates), when to ask the user, and what to offer when a search comes back partial or
  blocked.

### Learning and keeping what the site knows

- Areas, sub-areas and stations are learnt as they are used into a SQLite catalogue; the genre tree
  is learnt by a background crawl (about 140 requests, once per 180 days) into its own database. No
  tabelog.com data ships with the server.
- `UMAI_MCP_DATA_DIR` is required: the server stops at startup, with one line, without it. The
  image uses `/data`.
- Settings for the crawl: `UMAI_MCP_GENRE_MODE` (`startup` or `lazy`), `UMAI_MCP_GENRE_MAX_AGE` and
  `UMAI_MCP_GENRE_RETRY_INTERVAL`; a failed list is skipped and retried only when a genre search or
  `list_genres` asks for it.

### Access to tabelog.com

- One request at a time, 3 s apart by default (`UMAI_MCP_REQUEST_INTERVAL`, never less than 1 s),
  with an in-memory page cache, robots.txt rules built in, and honest identification; anonymous,
  Japanese site only.
- When tabelog.com challenges a request, a search falls back to the place's own page, or can retry
  through a solver you configure (`UMAI_MCP_SOLVER_MODE`, `UMAI_MCP_SOLVER_URL`); it is off by
  default.

### Operations

- Optional Prometheus metrics on their own port (`UMAI_MCP_METRICS_PORT`, `streamable-http` only):
  tool outcomes, reads from tabelog.com by kind, source and outcome, cache hits, challenges, store
  sizes, whether the genre tree is complete, and process CPU and memory (Linux).
- Structured logs on stderr only (`UMAI_MCP_LOG_LEVEL`, `UMAI_MCP_LOG_FORMAT`); nothing is written
  to stdout, which carries the `stdio` transport.

[0.1.1]: https://github.com/erost/umai-mcp/releases/tag/v0.1.1
[0.1.0]: https://github.com/erost/umai-mcp/releases/tag/v0.1.0
