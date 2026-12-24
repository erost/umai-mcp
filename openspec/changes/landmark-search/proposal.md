# Proposal

## Why

Issue #38: people ask for restaurants "near Tokyo Tower" or "around Senso-ji". The server knows only areas, sub-areas, stations, cities and towns, so the agent has to turn a landmark into a station from its own knowledge, which fails for less famous landmarks (東京タワー: 5 requests, nothing found, 2026-12-15).

tabelog.com has its own landmark data, and research for this proposal (2026-12-24, see design Context) shows it is cheaper to use than the area lists:
- **Spots** (`/tokyo/S7/S111538/`, 東京タワー) and **premises** (`/tokyo/P002691/`, JR上野駅) are pages that list the restaurants around them, 20 per page with a total, in the markup the list parser already reads.
- Their plain paths answer **without a solver**, including `?PG=2` and the sort parameters, unlike the genre lists, which are challenged.
- Each carries a breadcrumb with its nearest station.
- The site's suggestions do **not** know landmarks (`[]` for 東京タワー and 浅草寺), but each prefecture has category index pages that list its spots, 20 per page.

## What Changes

- **Landmarks are places**: a `spot` and a `premise` join the kinds of place. A name that the site's suggestions don't know is looked up among the prefecture's spots (exact match, like every other name), and the spots found are kept in the catalogue.
- **Search around a landmark**: `search_restaurants` takes a landmark by name (`location`, with `kind` `spot` or `premise`) or by code, and fetches its page, with `page` and `sort`. The result names the landmark, and its nearest station when the page gives one.
- **Filters it can't apply are reported**: genre, meal and budget are not applied to a landmark's listing (they need the challenged list form). A search that asks for them is `partial`, as for any criterion the page can't apply; the model is told which. A radius is rejected as an invalid query, since a landmark is not a station.
- **A landmark with no entry**: the lookup fails as `location_not_found` with the nearest places it knows, so the model can suggest a station or an area.
- **Behaviour changes for existing clients**: none that break. A name that matched nothing and now matches a landmark returns results instead of `location_not_found`.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `location-catalogue`: spots and premises as places; names resolved through the prefecture's spot index pages when the suggestions don't know them; spots learnt from those pages.
- `restaurant-search`: searching around a landmark; its criteria and its results.

## Impact

- Code: `tabelog/models.py` (kinds, landmark codes), `tabelog/paths.py` (spot and premise paths), a spot index reader in `tabelog/parsers/`, `tabelog/resolver.py` and the catalogue (names and storage), `tabelog/search.py` (the landmark path), `tools/search.py` and `tools/locations.py` (kinds, descriptions).
- Tests: a synthetic spot index fixture and a synthetic spot page fixture, snapshots, resolver and search tests, tool tests; a live test.
- Docs: the README's place names section.
- Requests: a landmark search is one request for its page; a name lookup is a bounded number of index pages (design D3), once per landmark, because what is learnt is kept.
- Settings: a cap on the index pages one lookup may fetch.
- Out of scope: geocoding with external map services; distances computed by the server; the genre, budget and meal filters for landmarks; premises discovered by name (they have no index, design D2).
