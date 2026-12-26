# AGENTS.md

Guidelines for anyone (human or agent) changing this repository. The decisions
behind them are in
`openspec/changes/archive/2026-12-01-define-tech-stack-and-architecture/design.md`.

## Stack

| Concern | Use | Notes |
|---|---|---|
| Language | Python 3.15.2 | Modern syntax only: `type` aliases, PEP 695 generics, `X \| Y`, `match`. No `from __future__ import annotations`. |
| MCP | `mcp` 2.x, `mcp.server.MCPServer` | Transports: `stdio` and `streamable-http`. |
| HTTP client | `httpx2` | Only in `tabelog/client.py`. Tests use `httpx2.MockTransport`. |
| HTML parsing | `selectolax.lexbor.LexborHTMLParser` | Normalise text with `tabelog.text.normalize_text` (NFKC). |
| Models / config | `pydantic` v2, `pydantic-settings` | Settings come from `UMAI_MCP_*` env vars. |
| Logging | `structlog` via `umai_mcp.log` | stderr only. |
| Metrics | `prometheus_client` via `umai_mcp.metrics` | Own registry; label values only from closed sets, never from a request. A new read in `TabelogClient` or a new tool must be counted. |
| Packaging | uv (`uv.lock`), `uv_build` backend | |
| Lint / format | ruff (`select = ["ALL"]`) | |
| Types | pyright, strict | |
| Tests | pytest, pytest-cov (≥ 90 %), syrupy, anyio | |
| Toolchain | mise (`mise.toml`) | Exact versions only, never `latest` or partial versions. Also sets the Docker base images' Python and uv versions. |

## Banned APIs (enforced by ruff `TID251`)

| Don't use | Use instead |
|---|---|
| `mcp.server.fastmcp` (v1 `FastMCP`) | `mcp.server.MCPServer` |
| `mcp.server.sse` (SSE transport) | `stdio` or `streamable-http` |
| `requests`, `httpx`, `aiohttp`, `urllib.request` | `httpx2` |
| `bs4`, `lxml`, `parsel` | `selectolax.lexbor` |
| `print` | `structlog` (stderr) |

Lifting a ban requires a design decision in an OpenSpec change.

## Layout and layering

```
src/umai_mcp/
  __main__.py   entry point (transport from settings)
  config.py     Settings
  log.py        logging setup
  metrics.py    Prometheus metrics: the registry, the counters, the `counted` tool decorator, store sizes
  app.py        AppContext: what the lifespan shares with tools (client, catalogue, resolver)
  server.py     builds the MCPServer, registers tools
  tools/        MCP tool adapters (thin)
    errors.py     typed JSON error results, shared by the tools
    search.py     search_restaurants
    locations.py  find_locations
    restaurant_details.py  get_restaurant_details
    point.py      search_around_point
    genres.py     list_genres
  tabelog/
    client.py   the only module that does network I/O (TabelogClient)
    errors.py   typed errors (TabelogError and subclasses): fetch, query, parse
    models.py   pydantic domain models (Page, SearchQuery, Location, SearchResults, ...)
    search.py   restaurant search: query -> list path -> results, with the catalogue (run_search)
    point.py    search around a point: coordinates -> snapped box -> the map's answer -> results
    restaurants.py      one restaurant by id: ref parsing, the id's redirect, RestaurantMemory, get_restaurant
    catalogue.py        LocationCatalogue: learns, keeps and lists locations (JSON lists via the client)
    locations_api.py    the JSON location lists: which one a level needs, and readers (no I/O)
    resolver.py         LocationResolver: exact names through suggestions and redirects
    paths.py            location paths and codes (links, breadcrumbs, redirects)
    catalogue_store.py  SQLite storage of the catalogue in UMAI_MCP_DATA_DIR (required; in memory only in tests)
    genres.py           GenreCatalogue: the genre tree learnt by a background crawl, its failures and ages, name resolution
    genre_store.py      SQLite storage of the genre lists (genres.sqlite3 in UMAI_MCP_DATA_DIR, its own file and version)
    text.py     text normalisation
    parsers/    pure functions: HTML -> models, no I/O
      restaurant_list.py   list page (`…/rstLst/…`) -> SearchResults
      breadcrumb.py        the location breadcrumb, read by restaurant_list
      point_map.py         the map's XML answer (`/xml/rstmap?…`) -> MapAnswer
      genre_list.py        a category list (`/xml/list_category1?…`) -> its genres
      restaurant_page.py   restaurant page (`/<prefecture>/<area>/<sub-area>/<id>/`) -> RestaurantPage
tests/
  unit/         fast, offline (the default run)
  fixtures/html synthetic pages (real structure, generated values)
  fixtures/xml  synthetic map answers (real structure, generated names, ids and coordinates)
  fixtures/json synthetic JSON answers (suggestions, location lists): real shapes and codes, generated names
  fixtures/raw  real captures, gitignored: never committed
  live/         marked `live`, hits tabelog.com, opt-in (`-m live`)
scripts/        dev/CI helpers: image smoke test, capture_fixture.py + synthesize_fixture.py (fixtures)
compose.yaml    the server over Streamable HTTP
```

- Tools reach tabelog.com only through `TabelogClient` (via the server lifespan context): `fetch_page` for pages, `fetch_json` for the JSON location lists and suggestions, `fetch_map` for the map's XML answer, `read_redirect` for the search form's redirect. It keeps pages Japanese, paces and caches requests, honours robots.txt and handles Cloudflare challenges; never build URLs or HTTP clients elsewhere. Search paths are built only by `tabelog/search.py` from a validated `SearchQuery`, map paths only by `tabelog/point.py`. Location list paths are built only by `tabelog/locations_api.py`, genre list paths only by `tabelog/genres.py`.
- Dependencies point one way: `tools → tabelog`. Nothing in `tabelog/` imports from `tools/` or `server.py`.
- Every parser ships with an HTML fixture in `tests/fixtures/html/` and a syrupy snapshot test. Fixtures are synthetic: capture with `scripts/capture_fixture.py`, which keeps the real page in the gitignored `tests/fixtures/raw/` and writes a fixture with only what the parser reads and generated names, ids and numbers (`scripts/synthesize_fixture.py`). Never commit a real tabelog.com page, and never save fixtures from a browser. A new parser exports its selectors as `SELECTORS` and gets a synthesis step in `synthesize_fixture.py`. Readers of JSON answers (`locations_api.py`, `resolver.py`) are not HTML parsers: they get hand-written synthetic fixtures in `tests/fixtures/json/`, with generated names, and a test that no fixture holds a real answer.
- Never write to stdout: with the stdio transport it carries the JSON-RPC stream.
- Only the 47 prefectures are in code. Areas, sub-areas and stations are tabelog.com's data: they are learnt at runtime into the catalogue and never committed, as data files or in fixtures (fixtures keep location codes but generate names). The same goes for the genre tree below the six broad categories: learnt at runtime into `genres.sqlite3`, and fixtures generate its names and codes.

## Commands

Everything goes through mise tasks; CI runs the same ones.

| Command | What it does |
|---|---|
| `mise install` | Install the pinned toolchain |
| `mise run setup` | `uv sync` and install the git pre-commit hook (runs `lint`) |
| `mise run fmt` | Format and apply safe lint fixes |
| `mise run lint` | ruff check + format check |
| `mise run typecheck` | pyright (strict) |
| `mise run test` | pytest with coverage gate (extra args go to pytest) |
| `mise run check` | lint + typecheck + test |
| `mise run run` | Run the server locally (stdio by default) |
| `mise run docker:build` | Build the image `umai-mcp:dev` (`PLATFORM=` for another platform) |
| `mise run docker:smoke` | Smoke-test an image over both transports (`IMAGE=...`) |
| `mise run compose:config` | Validate `compose.yaml` |
| `mise run release:verify` | Check a release tag (`TAG=vX.Y.Z`; add `COMMIT=<rev>` before tagging) |
| `mise run docker:publish` | Multi-arch build; pushes only with `PUSH=true` (CI) |

**Run `mise run check` before considering any change finished.**

## Dependencies

- Add libraries with `uv add` (or `uv add --dev`), never by hand-editing the lock.
- A new dependency must ship Python 3.15 wheels and be justified in the change's design.
- Tools go in `mise.toml` with an exact version.

## CI/CD

- `ci.yml` runs on pull requests and `main`: `check`, `docker:build`, `docker:smoke`. It never publishes.
- `release.yml` runs only on `vX.Y.Z` tags: `release:verify`, `check`, build and smoke-test each platform, then publishes
  `ghcr.io/erost/umai-mcp:X.Y.Z` and `:X.Y` (amd64 + arm64, provenance + SBOM). There is no `latest` tag.
- Releasing: bump `version` in `pyproject.toml` and add the release to `CHANGELOG.md` in a PR, merge, then tag the merge commit `vX.Y.Z` and push the tag.
- Workflows only set up the environment; project logic belongs in mise tasks.
- `main` is protected and requires CI; only maintainers may push `v*` tags.

## Specs

Changes follow OpenSpec (`openspec/`). Use the GitHub issue form to describe a change,
then `/opsx:propose`. Specs describe behaviour; tooling-only changes set `skip_specs: true`.
