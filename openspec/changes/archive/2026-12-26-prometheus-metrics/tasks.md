# Tasks

## 1. Registry and endpoint

- [x] 1.1 `uv add prometheus_client`; check the wheel is universal and covers Python 3.15
- [x] 1.2 `metrics.py`: the dedicated registry, the counters of D3–D5 with their closed label values, `ProcessCollector` wrapped to keep only CPU and resident memory, the `source` context variable and the store-size collector (database plus `-wal`)
- [x] 1.3 `UMAI_MCP_METRICS_PORT` in `Settings` (1–65535, unset is off)
- [x] 1.4 The lifespan starts the endpoint on `settings.host` when the port is set and the transport is `streamable-http`; on stdio it logs a warning and starts nothing. The returned server is shut down and closed in the lifespan's teardown

## 2. Counting

- [x] 2.1 The tool-call decorator on each tool: `ok` or the error code, `unexpected` for a bug; it never raises of its own
- [x] 2.2 The client counts each read once with its `kind`, `source` and `outcome`, and each cache hit with its `kind`
- [x] 2.3 The client counts each challenge once per read: `solved`, `solver_failed` and `still_challenged` in `_solve`, `solver_off`, and `not_retried` for the reads that never use the solver (not from `ChallengeCause`)

## 3. Tests

- [x] 3.1 Every scenario, with a mock transport for the client and the tools called as a client would; the endpoint scraped on a free port
- [x] 3.2 A test that calls every tool with coordinates, names, queries and ids and checks that none is in the exposition
- [x] 3.3 A test that every public read method of the client is counted
- [x] 3.4 The exposition holds only the metrics of this change (no `python_*`, no `process_*` but CPU and resident memory, no `platform`); the port is free again after the server stops

## 4. Docs and checks

- [x] 4.1 README: the setting, the metrics and their labels, a Prometheus scrape example, "do not expose the port publicly", Linux-only process metrics, compose not publishing the port; AGENTS.md layout (`metrics.py`)
- [x] 4.2 `mise run check`, `docker:build` and `docker:smoke`; the image answers on the metrics port when it is set

## 5. The genre tree

- [x] 5.1 Whichever of this change and `genre-filters` (#74) is implemented second adds the link: the crawl's task sets the `source` context variable to `genre_crawl`, the `genres` store (database plus `-wal`) is in the size collector, and `umai_mcp_genre_tree_complete` is exposed only when the tree exists; tests for each
