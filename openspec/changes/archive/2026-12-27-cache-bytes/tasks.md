# Tasks

## 1. Client cache

- [x] 1.1 `client.py`: store cached page text `zlib`-compressed and rebuild the `Page` on a hit, with final URL and `fetched_via` kept in the entry (D1)
- [x] 1.2 `client.py`: replace `CACHE_MAX_ENTRIES` with a `CACHE_MAX_BYTES` budget over compressed entries; evict oldest-inserted entries until the total fits; skip storing a page larger than the budget; release bytes when an expired entry is dropped (D2)
- [x] 1.3 Keep TTL, zero-TTL, only-successful-fetches, hit metrics and concurrent dedupe unchanged (D3)

## 2. Tests

- [x] 2.1 `tests/unit/test_client.py`: replace the entry-cap eviction test with a byte-budget eviction test; add tests for a hit returning the same page, a page larger than the budget not kept, and an expired entry releasing its bytes
- [x] 2.2 Run the client tests and the whole unit suite, and lint and format the changed files

## 3. Verification

- [x] 3.1 `mise run check` (via CI where mise is not on the host)
