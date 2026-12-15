# Proposal

## Why

Searches only take location codes today (`tokyo` / `A1302` / `A130204`). A person asks for places by name: "yakitori restaurants around Ebisu station" means Tokyo, the Ebisu area, Ebisu station. Nothing in the server can turn 恵比寿駅 into its codes. Nothing can check an area and sub-area pair without asking tabelog.com, and stations can't be searched at all. Issue #14 asks for a location catalogue that fixes this without adding requests to tabelog.com.

Issue #14 suggested shipping areas, sub-areas and stations as a pre-built data file. That changes here: that data belongs to tabelog.com and is not committed to the repository. Only the 47 prefectures stay in code, since they are public facts and already there. Everything below a prefecture is learnt at runtime from pages the server fetches. It is kept in a data directory that can be mounted read-write into the container, so it survives restarts.

## What Changes

- New **location catalogue**: prefectures (from code) plus areas, sub-areas and stations learnt at runtime, each with its code, Japanese name, kind, parent and the time it was last confirmed.
  - It learns from location pages: prefecture, area and sub-area top pages, which load without a Cloudflare challenge. It also learns from result pages that searches fetch anyway, without extra requests.
  - It is stored in SQLite (stdlib) inside `UMAI_MCP_DATA_DIR`. When that setting is unset, it is kept in memory only. The container image sets it to `/data`, and `compose.yaml` mounts a named volume there.
  - It is advisory. A location it doesn't know is never rejected locally. A location the site answers "not found" for is removed. An area and sub-area (or sub-area and station) pair that a recently confirmed entry contradicts is rejected locally as not found.
  - Entries older than a maximum age (default 30 days) are re-checked the next time they are browsed. They are never used to reject a query.
- **Name resolution**: Japanese names (NFKC) are matched against the catalogue within a prefecture. When a name is not yet known, the server fetches the location pages needed to find it, preferring branches whose names match, and stops after a request budget (default 5). The MCP client translates romaji (Ebisu → 恵比寿). The server adds no romanisation dependency.
- **Stations in searches**: `SearchQuery` gains an optional station code (`R` + digits), which needs a sub-area. The path becomes `/<pref>/<area>/<sub-area>/<station>/rstLst/…`.
- **MCP tools**, the first ones the server registers:
  - `search_restaurants`: takes either location codes or a location name.
  - `find_locations`: looks up a name, or lists the children of a location, so the client can browse areas, sub-areas and stations.
- Supersedes parts of issue #14: there is no pre-baked data file and no crawl task. The in-memory-only runtime updates become persistent storage in the data directory.

## Capabilities

### New Capabilities
- `location-catalogue`: what locations are known, how they are learnt from fetched pages, kept, re-checked and removed, where they are stored, how Japanese names resolve to codes, and the `find_locations` tool.

### Modified Capabilities
- `restaurant-search`:
  - Station codes in the search location.
  - The search location can be given by name.
  - Pairs the catalogue knows to be wrong fail without a request.
  - Successful and not-found searches update the catalogue.
  - The `search_restaurants` MCP tool.

## Impact

- Code:
  - New `tabelog/catalogue.py`, a SQLite store and a location page parser in `tabelog/parsers/`.
  - `models.py` gains location models, a station field on `SearchQuery` and prefecture Japanese names.
  - `search.py` adds station segments and name resolution.
  - `tools/` gains the first two tools.
  - In `server.py`, the lifespan context becomes an object holding the client and the catalogue.
  - `config.py` gains data dir, maximum age and fetch budget settings.
- Container: the `Dockerfile` creates `/data` owned by `app` and sets `UMAI_MCP_DATA_DIR=/data`. `compose.yaml` adds a named volume. The smoke test checks that the catalogue is written.
- Fixtures: new synthetic location page fixtures with generated names and codes, and a synthesis step in `scripts/synthesize_fixture.py`. No real tabelog.com location data is committed.
- Dependencies: none new (`sqlite3` is in the standard library).
- Requests to tabelog.com: none added to searches made by code. A search or lookup by a name that isn't known yet costs up to the fetch budget in location page requests, 3 s apart. Later lookups in the same branch come from the catalogue.
