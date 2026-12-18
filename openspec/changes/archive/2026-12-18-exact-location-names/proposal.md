# Proposal

Depends on: `search-without-solver` (PR #39). This change modifies requirements that change adds, so it must be archived after it.

## Why

`search_restaurants` resolves a location name with the catalogue, which crawls location pages within a fetch budget. When the budget runs out, the search quietly runs on the closest partial match. If 上野駅 isn't found in time, the whole area 上野・浅草・日暮里 is searched, and the reply doesn't say so. Stations whose names aren't in an area name (神谷町駅) are often not found at all. Issue #34 asks that a name is searched only when it matches one place exactly, and that the tool never guesses.

tabelog.com has no partial search, only autocomplete. Its location suggestions and its search form's redirect give any suggested place's full path in two requests, without a Cloudflare challenge (findings and corrections in the comments on #34, checked 2026-12-16). Suggestions cover prefectures, cities and wards, towns, stations and some sub-areas, each with a type. The type can't be told from the name: in Hiroshima alone, 府中町 is a sub-area, a town and a district of 府中市.

## What Changes

- **Exact resolution through suggestions**: a location name is resolved with tabelog.com's suggestions and the search form's redirect, not with the catalogue's crawl. A name is searched only when exactly one suggested place matches it in the requested prefecture. The closest-partial-match fallback goes.
- **`kind` filter**: `search_restaurants` gets an optional `kind` (`prefecture`, `area`, `sub_area`, `city`, `town`, `station`). It's a pure filter: exact name and exact kind. A `{name, kind}` pair from an error's alternatives can always be sent back unambiguously.
- **Typed errors**: every tool error becomes typed JSON in the error result's text, with the same shape every time and no prose, e.g. `{"error": "tabelog_unreachable"}`. This replaces `search-without-solver`'s "code followed by plain words". `location_ambiguous` (new) and `location_not_found` carry `alternatives: [{name, kind}]`, built from tabelog's suggestions.
- **Cities and towns**: names can resolve to cities and wards (`/tokyo/C13114/`) and towns (`/tokyo/C13114/C36655/`), which become location kinds that a search can target.
- **Resolver cache**: suggestions and redirect targets are cached at runtime and never committed. A repeat lookup, or a name sent back from alternatives, sends no request.
- **Model guidance**: the tool description tells the model to ask the user which place they mean, or for the prefecture, when a name is ambiguous or not found, and to send an alternative back with its `name` and `kind`.
- **Behaviour changes for existing clients**:
  - **BREAKING**: a name that isn't an exact match now fails with `location_not_found` or `location_ambiguous` instead of searching the closest match. For example, `上野` no longer searches the area 上野・浅草・日暮里.
  - **BREAKING**: tool error texts change from `code: words` to JSON.
  - **BREAKING**: `other_matches` is removed from the `search_restaurants` reply.
  - `search_restaurants` gains an optional argument. `find_locations` is unchanged in this change (#35).

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `location-catalogue`:
  - exact name resolution through suggestions and redirects, with the `kind` filter, the prefecture check, ambiguity and not-found outcomes with alternatives, a bound on requests, and the resolver cache;
  - the catalogue's crawl-based name lookup is limited to `find_locations` until #35 replaces it.
- `restaurant-search`:
  - searching by name uses exact resolution and accepts `kind`;
  - cities and towns as search targets;
  - typed JSON errors with alternatives;
  - the tool description's guidance.
- `tabelog-access`:
  - location suggestions are fetched as JSON;
  - search-form redirects are read without being followed.

## Impact

- Code:
  - `tabelog/client.py`: two new methods, one for JSON and one for reading a redirect.
  - A new `tabelog/resolver.py`: suggestions, matching, redirects and the cache.
  - `tabelog/catalogue_store.py`: tables for the resolver cache.
  - `tabelog/models.py`: city and town kinds and codes, `Location` levels, the `alternatives` model.
  - `tabelog/search.py`: name resolution through the resolver; paths for cities and towns.
  - `tools/search.py`: the `kind` argument, the JSON error results, and the description.
- Data: the cache file gets new tables without raising its format version. Nothing has been published, so local files are deleted.
- Tests: unit tests per scenario with `httpx2.MockTransport`, and JSON fixtures for suggestions with generated names and ids. The live tests gain a suggestion lookup and a redirect.
- Dependencies: none.
- Requests to tabelog.com: resolving a new name takes one suggestion request plus at most three redirects (usually one). A cached name takes none. The search itself follows `search-without-solver`.
