# Proposal

## Why

Issue #94. The client's 10-minute page cache (`TabelogClient._cache`) stores each successful response as the full HTML string, keyed by path, and is capped at 128 entries (`CACHE_MAX_ENTRIES`, `add-tabelog-access` design). List and restaurant pages are heavy — hundreds of KB — so the entry cap lets a long-lived server hold tens of MB of raw HTML whatever memory limit the container has, and it bounds entries rather than memory. Most of that text is navigation, scripts and ads; the data used after parsing is a few KB. The merged `tabelog-access` spec requires the TTL cache but says nothing about its capacity.

## What Changes

- Store each cached page's text `zlib`-compressed in memory and decompress it on a hit. `Page`, the client API and every caller stay unchanged.
- Bound the cache by the compressed bytes it holds (`CACHE_MAX_BYTES`, 16 MiB) instead of by entry count: drop the oldest-inserted entries until the total fits, and do not cache a single page larger than the budget.
- Keep every other cache rule as it is: `UMAI_MCP_CACHE_TTL` (0 disables), only successful fetches cached, hits served without a request, concurrent identical fetches deduped under the lock, and the cache owned by `TabelogClient`.
- No capability spec changes: the bound is memory policy, compression is internal, and the spec says nothing about capacity. The change sets `skip_specs: true` and records the superseded design decision in `design.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. No spec-level behaviour changes; `skip_specs: true`.

## Impact

- `src/umai_mcp/tabelog/client.py`: cache entry, compression, byte accounting and eviction; `tests/unit/test_client.py`.
- Supersedes the "size cap (default 128 entries, oldest-inserted evicted)" decision in `openspec/changes/archive/2026-12-08-add-tabelog-access/design.md`, also mentioned as "10 minutes and 128 pages" in `openspec/changes/archive/2026-12-23-restaurant-details/design.md`.
- No new dependency (`zlib` is stdlib), no request or parsing change, no metric or spec change.
