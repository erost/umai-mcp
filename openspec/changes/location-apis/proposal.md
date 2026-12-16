# Proposal

Depends on: `exact-location-names` (PR #40), which depends on `search-without-solver` (PR #39). This change modifies requirements that `exact-location-names` adds, so it must be archived after it.

## Why

After `exact-location-names`, `search_restaurants` resolves names exactly through tabelog.com's suggestions, but `find_locations` still learns locations by crawling HTML location pages within a fetch budget. Its name lookup still ranks partial matches and can stop incomplete, so the two tools would disagree about what a name means. Issue #35 asks that `find_locations` browse the location tree through tabelog.com's JSON location lists and look names up with the same resolver. Those lists answer without a Cloudflare challenge (checked 2026-12-16): `area1-list` (a prefecture's areas), `area2-list` (an area's sub-areas) and `station-list` (a sub-area's stations).

## What Changes

- **Browsing through JSON lists**: `find_locations` with no parent lists the prefecture's areas from `area1-list`, with an area lists its sub-areas from `area2-list`, and with a sub-area lists its stations from `station-list`. Each level takes one request, made only when asked for and then cached.
- **Name lookups through the resolver**: `find_locations` with a name uses the exact resolver from `exact-location-names`, with the same optional `kind`. Both tools now agree on every name.
- **Typed errors for `find_locations`**: it reports failures as the same typed JSON as `search_restaurants`, including `location_ambiguous` and `location_not_found` with `alternatives`.
- **Crawl removed, with no fallback**:
  - the catalogue's ranked lookup, its crawl and the fetch budget (`UMAI_MCP_CATALOGUE_FETCH_BUDGET`, removed from `Settings` and from the README's configuration table);
  - the location-page reading (child links of prefecture, area and sub-area pages), its fixtures, snapshots and synthesis step.

  Breadcrumb reading and location path helpers stay, because search results and fixture synthesis use them.
- **Behaviour changes for existing clients**:
  - **BREAKING**: `find_locations` with a name returns one exact location or a typed error, no longer a ranked list. `incomplete` is removed from its reply.
  - **BREAKING**: `find_locations` error texts change to typed JSON.
  - **BREAKING**: `UMAI_MCP_CATALOGUE_FETCH_BUDGET` is no longer read. Nothing has been published, so there's no changelog entry and no startup warning.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `location-catalogue`:
  - locations are learnt from tabelog's location lists, not from location pages;
  - the re-check after the maximum age lists again;
  - one resolver for both tools;
  - `find_locations` browses levels, resolves names and reports typed errors;
  - the ranked lookup and the budgeted crawl are removed.
- `tabelog-access`: location lists are fetched as JSON.

## Impact

- Code:
  - `tabelog/catalogue.py`: listing from the JSON lists; the ranked lookup and crawl are removed.
  - `tabelog/parsers/location_page.py`: page parsing is removed, while breadcrumb and path helpers move to a module the restaurant list parser and the synthesis script import.
  - `tools/locations.py`: the resolver, typed errors, the reply without `incomplete`, and the description.
  - `config.py`: `catalogue_fetch_budget` is removed.
  - `scripts/synthesize_fixture.py`: the location page step is removed.
- Fixtures and tests:
  - `tests/fixtures/html/location_*.html`, `test_location_page.py`, `test_location_fixtures.py` and their snapshots are removed.
  - Synthetic JSON fixtures are added for the three lists.
- Data: the cache file's tables change without raising its format version. Nothing has been published, so local files are deleted.
- Docs: the README's configuration table and its `find_locations` section.
- Dependencies: none.
- Requests to tabelog.com: browsing takes one request per uncached level, and name lookups follow `exact-location-names`.
