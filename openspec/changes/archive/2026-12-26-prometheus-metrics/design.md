# Design

## D1. Own port, one setting

The endpoint runs on its own port, started by the lifespan with `prometheus_client.start_http_server(port, addr=settings.host, registry=…)` (a thread in the server's process, serving text on any path). A separate port keeps it off the one MCP clients use, which matters when that one is exposed. `UMAI_MCP_METRICS_PORT` (1–65535) is the only setting: unset is off. It binds to `UMAI_MCP_HOST`, so the image (which sets `0.0.0.0`) is scrapable by a Prometheus on the same network; `compose.yaml` does not publish the port, and the README says so. On stdio the setting is ignored with a log warning (maintainer, 2026-12-26: no metrics on stdio). The lifespan keeps the server that `start_http_server` returns and shuts it down and closes it in its teardown, so the port is released with the server (a second server in one process, as in tests, can bind it again). A port that is taken fails startup with the OS error, as the MCP port does. An invalid value is rejected by the settings like `UMAI_MCP_PORT` (a validation error naming the field `metrics_port`).

## D2. A registry of our own

A dedicated `CollectorRegistry`, not the global one, so the default Python, platform and garbage-collector collectors are not exposed ("basic system metrics only"). `ProcessCollector` is added for CPU and memory, wrapped in a few lines that keep only `process_cpu_seconds_total` and `process_resident_memory_bytes`: the collector has no filter and also exposes virtual memory, start time and file descriptors, which "basic only" leaves out. It reads `/proc`, so it yields nothing on macOS, which is accepted (maintainer: the standard library, no corner cases, less code). Counting is always on and costs a dictionary update; the endpoint is the only thing the setting switches, so no code path depends on whether metrics are enabled.

## D3. Tool calls

One decorator, applied where each tool is registered, counts a call when it ends: `ok`, or the `error` code of its typed failure result (`invalid_query`, `location_not_found`, `location_ambiguous`, `restaurant_not_found`, `tabelog_unreachable`, `tabelog_unavailable`, `tabelog_blocked`; the genre errors of #74 are read the same way). It reads the result, so it needs no change to each tool's body, and it never raises: a failure to count must not fail a call. A call the framework rejects before the handler runs (arguments that do not match the schema) is not counted; that is the transport's error, not a tool outcome.

## D4. Reads from tabelog.com

The four reads of `TabelogClient` (`fetch_page`, `fetch_json`, `fetch_map`, `read_redirect`) each count once when they end, with their `kind`: a read answered from the cache is a cache hit, not a request. The solver's retry of a challenged read is part of that read, not a second one. `outcome` comes from the error type: `NotFoundError` is `not_found`, `NetworkError` `unreachable`, `UpstreamError` `upstream`, `ParseError` `unparseable`, `ChallengeBlockedError` `challenged`, `InvalidPathError` `refused` (the path is one the client will not send, so nothing leaves). Any other `TabelogError` is `upstream`.

`unparseable` has a limit that the README states: the client raises `ParseError` only for a JSON read whose answer is not JSON. A page or map that does not parse fails later, in the parsers, after the read returned and was counted `ok`; it shows only as the tool outcome `tabelog_unavailable`. Counting it where it is seen would put the metrics into every parser, which is more than "basic"; an operator who wants the site-shape signal alerts on that tool outcome.

`source` says who asked: `tool` by default, `genre_crawl` for the crawl of #74. It is a `contextvars.ContextVar` that the crawl's task sets once, so the client needs no argument for it and tool code is unchanged. Until the crawl exists only `tool` appears.

## D5. Challenges

A challenge is counted once per read, where the client decides what to do with it, and not from `ChallengeCause`: `_check_direct` (JSON, map and redirect reads, which never go through the solver) sets the cause `solver_failed` whenever a solver is configured, though it never ran, so reading the cause would raise a false failure. `solver_failed` and `still_challenged` are counted in `_solve`, which is where the solver runs, and so is `solved`. `solver_off` is counted when none is configured, and `not_retried` when one is configured and the read is a kind that never uses it. With a solver configured `solver_failed` and `still_challenged` are the failures to alert on; with none only `solver_off` appears. The solver's address and messages are never labels.

## D6. Store sizes

A custom collector reads the size of each store file when the endpoint is scraped, so there is no polling thread and nothing to keep in step. `store` is `catalogue` here; the genre tree adds `genres`. The catalogue is opened in WAL mode, so recent writes sit in `catalogue.sqlite3-wal` until a checkpoint and the main file alone would look flat while the store grows: the size is the database file plus its `-wal` file (the `-shm` index is not data and is left out). A store whose file does not exist is left out.

## D6b. The genre tree

The metrics and the genre tree (#74, PR #78) are two changes that can be implemented in either order. This one owns the whole of what the metrics say about the tree, in its spec: `source="genre_crawl"`, the `genres` store and `umai_mcp_genre_tree_complete`. Whichever is implemented second adds the hook: if the crawl exists when the metrics are built, the metrics change sets the source in the crawl's task and adds the store and the gauge; if the metrics exist when the crawl is built, the genre change does. Both task lists have the item, so neither is forgotten.

## D7. Nothing private in a label

Every label value comes from a closed set in code (tool names, error codes, the four kinds, two sources, seven outcomes, five challenge results, store names). No value is ever built from a request, so a coordinate, name, query or id cannot reach a metric; `search_around_point`'s rule that the exact position appears in no log, error, cache key or stored value extends to metrics. A test calls every tool with such values and checks the whole exposition.

## D8. The dependency

`prometheus_client` is the official client: pure Python (a universal wheel, so Python 3.15 is covered), no transitive dependencies, and it writes the text format. Writing the format by hand was considered and dropped (maintainer's choice: less code to maintain).

## Risks / Trade-offs

- The process metrics are Linux only; development on macOS shows none.
- `start_http_server` serves any path and has no authentication or TLS: it is meant for a private network. The README says the port must not be exposed publicly.
- The client counts in its read methods, so a new read method must count too; a test asserts that every public `fetch_*` and `read_redirect` is counted.
- A tool call that raises something other than a typed failure is counted with outcome `unexpected`, so a bug shows up (the decorator re-raises it).
