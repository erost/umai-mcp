# Design

## D1. Own port, one setting

The endpoint runs on its own port, started by the lifespan with `prometheus_client.start_http_server(port, addr=settings.host, registry=…)` (a thread in the server's process, serving text on any path). A separate port keeps it off the one MCP clients use, which matters when that one is exposed. `UMAI_MCP_METRICS_PORT` (1–65535) is the only setting: unset is off. It binds to `UMAI_MCP_HOST`, so the image (which sets `0.0.0.0`) is scrapable by a Prometheus on the same network; `compose.yaml` does not publish the port, and the README says so. On stdio the setting is ignored with a log warning (maintainer, 2026-12-26: no metrics on stdio). A port that is taken fails startup with the OS error, as the MCP port does.

## D2. A registry of our own

A dedicated `CollectorRegistry`, not the global one, so the default Python, platform and garbage-collector collectors are not exposed ("basic system metrics only"). Only `ProcessCollector` is added for CPU and memory; it reads `/proc`, so it yields nothing on macOS, which is accepted (maintainer: the standard library, no corner cases, less code). Counting is always on and costs a dictionary update; the endpoint is the only thing the setting switches, so no code path depends on whether metrics are enabled.

## D3. Tool calls

One decorator, applied where each tool is registered, counts a call when it ends: `ok`, or the `error` code of its typed failure result (`invalid_query`, `location_not_found`, `location_ambiguous`, `restaurant_not_found`, `tabelog_unreachable`, `tabelog_unavailable`, `tabelog_blocked`; the genre errors of #74 are read the same way). It reads the result, so it needs no change to each tool's body, and it never raises: a failure to count must not fail a call. A call the framework rejects before the handler runs (arguments that do not match the schema) is not counted; that is the transport's error, not a tool outcome.

## D4. Reads from tabelog.com

The four reads of `TabelogClient` (`fetch_page`, `fetch_json`, `fetch_map`, `read_redirect`) each count once when they end, with their `kind`: a read answered from the cache is a cache hit, not a request. The solver's retry of a challenged read is part of that read, not a second one. `outcome` comes from the error type: `NotFoundError` is `not_found`, `NetworkError` `unreachable`, `UpstreamError` `upstream`, `ParseError` `unparseable`, `ChallengeBlockedError` `challenged`, `InvalidPathError` `refused` (the path is one the client will not send, so nothing leaves). Any other `TabelogError` is `upstream`.

`source` says who asked: `tool` by default, `genre_crawl` for the crawl of #74. It is a `contextvars.ContextVar` that the crawl's task sets once, so the client needs no argument for it and tool code is unchanged. Until the crawl exists only `tool` appears.

## D5. Challenges

A challenge is counted where the client raises for it, once per read: `solver_off` when none is configured, `solver_failed` and `still_challenged` from the solver's outcome (the client already has these as `ChallengeCause`), and `solved` when the solver gets past it. With a solver configured the first two are the failures to alert on; with none only `solver_off` appears. The solver's address and messages are never labels.

## D6. Store sizes

A custom collector reads the size of each store file when the endpoint is scraped, so there is no polling thread and nothing to keep in step. `store` is `catalogue` here; the genre change adds `genres`. The file is `<data_dir>/catalogue.sqlite3`, and a size of a file that does not exist is left out.

## D7. Nothing private in a label

Every label value comes from a closed set in code (tool names, error codes, the four kinds, two sources, seven outcomes, four challenge results, store names). No value is ever built from a request, so a coordinate, name, query or id cannot reach a metric; `search_around_point`'s rule that the exact position appears in no log, error, cache key or stored value extends to metrics. A test calls every tool with such values and checks the whole exposition.

## D8. The dependency

`prometheus_client` is the official client: pure Python (a universal wheel, so Python 3.15 is covered), no transitive dependencies, and it writes the text format. Writing the format by hand was considered and dropped (maintainer's choice: less code to maintain).

## Risks / Trade-offs

- The process metrics are Linux only; development on macOS shows none.
- `start_http_server` serves any path and has no authentication or TLS: it is meant for a private network. The README says the port must not be exposed publicly.
- The client counts in its read methods, so a new read method must count too; a test asserts that every public `fetch_*` and `read_redirect` is counted.
- A tool call that raises something other than a typed failure is counted with outcome `unexpected`, so a bug shows up (the decorator re-raises it).
