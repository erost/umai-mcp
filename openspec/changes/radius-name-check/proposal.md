# Proposal

## Why

Issue #62: `search_restaurants` rejects a `radius` for a place that is not a station only after it has looked the name up on tabelog.com. A radius with the name `中野区` (a city) sends the suggestion request and the redirect before it fails with `invalid_query` and `fields: ["radius"]`. With codes it fails with no request.

The spec says a radius for a search with no station fails "before any request". That can't hold for every name: whether a name is a station is known only once it is resolved. But part of the cost is avoidable (a `kind` other than `station` already says it isn't a station), and the spec should say plainly what it promises for a name. The same ordering problem for budgets was fixed in #61; the radius is the one left.

## What Changes

- A radius with a name and a `kind` other than `station` fails as an invalid query naming `radius` before any request.
- A radius with a name and no `kind` is checked once the name is resolved: it fails the same way when the place is not a station, before any restaurant page is fetched. Resolving the name MAY send requests first, as for any name.
- The requirement says so, instead of promising "before any request" in every case.
- **Behaviour changes for existing clients**: a radius with a name and a `kind` other than `station` now costs no request. Nothing else changes: same error, same fields.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `restaurant-search`: when a radius that doesn't fit the place is rejected, for a name.

## Impact

- Code: `tabelog/search.py` (`run_search` checks the radius against `kind` before it resolves a name).
- Tests: `run_search` and tool tests for a name with a `kind` other than `station`, and for a name resolved to a city.
- Docs: the README's radius paragraph.
- Dependencies, settings, tool schemas, requests for a valid search: unchanged.
- Out of scope: guessing from the name's text (a trailing 駅) whether it is a station.
