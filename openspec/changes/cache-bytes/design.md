# Design

## Context

`TabelogClient._cache` is `dict[str, tuple[float, Page]]`: TTL expiry on read, a cap of 128 entries, oldest-inserted evicted (dict order), only successful fetches stored, shared by `fetch_page`, `fetch_json` and `fetch_map`, and checked under the request lock (`add-tabelog-access` design D1; `exact-location-names` D1). The merged `tabelog-access` requirement *Successful pages are cached* fixes the TTL and path semantics but states no capacity.

## D1. Compress the stored text

Store `zlib.compress(page.html.encode("utf-8"))` in the cache entry and rebuild the `Page` on a hit (path from the key; final URL and `fetched_via` kept beside the compressed bytes; HTML from `zlib.decompress(...).decode()`). Every `Page` field comes back with the value it was fetched with, so parsers, tools and tests see no difference. Compressing a page and decompressing a hit each cost a few milliseconds, against the 3 s paced request a hit avoids. HTML compresses well, so the memory per entry drops by several times.

Rejected for now: caching parsed results instead of pages. Most domains already keep their parsed data in a longer-lived store (genre lists 180 days, location lists and resolver cache 30 days, restaurant details 12 h); moving the 10-minute cache would also change the `tabelog-access` ("pages" in the cache) and `metrics` ("answered from the client's cache") requirements and re-home concurrent dedupe. That is a larger change than the memory problem calls for.

## D2. Bound by bytes, not by entries

`CACHE_MAX_BYTES = 16 * 1024 * 1024` is the total compressed bytes the cache holds. On `_remember`, drop the same path if present, insert the new entry (so a refreshed page becomes newest, as today), then drop oldest-inserted entries while the total exceeds the budget. A page whose compressed text alone exceeds the budget is returned to the caller but not stored. Expired entries dropped on lookup subtract their bytes. The budget is a module constant, like `CACHE_MAX_ENTRIES` was, not a setting.

The policy stays FIFO (oldest-inserted), not LRU, so behaviour only differs in how much fits. At the old limit, 128 large pages could be tens of MB; the 16 MiB budget holds the same number of typical compressed pages or more, and JSON/map answers cost almost nothing.

## D3. Unchanged behaviour

TTL expiry, `cache_ttl = 0` disabling the cache, "failed fetches are not cached", the `ReadCount` hit metrics and their `kind` labels, concurrent-fetch dedupe, and the cache's ownership in `TabelogClient` all stay. `_cached` returns a fresh `Page` reconstructed from the entry; pydantic equality makes it equal to the fetched page, which the existing tests rely on.

## Risks

- Per-page zlib cost: milliseconds, bounded by page size; negligible next to the paced request.
- The number of retained pages now depends on their compressed size: more small answers fit, fewer huge pages. An evicted path is simply fetched again, the same contract the entry cap had.
- `zlib` is stdlib; no packaging risk.
