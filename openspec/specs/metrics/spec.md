# metrics Specification

## Purpose

Lets an operator watch the server with Prometheus: how the tools end, how the reads from tabelog.com fail, how the challenges go, and how big the process and its data are.

## Requirements

### Requirement: Metrics are served on their own port
When `UMAI_MCP_METRICS_PORT` is set and the transport is `streamable-http`, the server SHALL serve the metrics in Prometheus' text format on that port, bound to `UMAI_MCP_HOST`. Unset, it SHALL open no extra port. On `stdio` the setting SHALL be ignored with a logged warning. The endpoint SHALL NOT be on the port MCP clients use, and SHALL change no tool's behaviour or add any request to tabelog.com.

#### Scenario: Off by default
- **WHEN** the server starts without `UMAI_MCP_METRICS_PORT`
- **THEN** it opens no port besides the MCP one

#### Scenario: Scraping
- **GIVEN** `UMAI_MCP_METRICS_PORT` is set on `streamable-http`
- **WHEN** the port is requested
- **THEN** it answers with the text format, and the MCP port does not serve the metrics

#### Scenario: Stdio
- **WHEN** the server starts on `stdio` with `UMAI_MCP_METRICS_PORT` set
- **THEN** it starts no endpoint, logs a warning that names the setting, and writes nothing to stdout

#### Scenario: A port that is not valid
- **WHEN** `UMAI_MCP_METRICS_PORT` is `0` or `70000`
- **THEN** startup fails with a validation error that names the setting, as for the other settings

### Requirement: Only these metrics are exposed
The exposition SHALL hold the metrics of this capability, all named `umai_mcp_*` except the process ones, and SHALL NOT hold the Python runtime, garbage-collector or platform metrics, response times or any histogram. Of the process metrics it SHALL hold only `process_cpu_seconds_total` and `process_resident_memory_bytes`, as the standard client gives them, and they are absent where the system gives none.

#### Scenario: The exposition
- **WHEN** the endpoint is scraped
- **THEN** every metric is one of those below, or the process CPU or memory, and there is no `process_open_fds`, `process_virtual_memory_bytes` or `process_start_time_seconds`

### Requirement: Tool calls are counted by outcome
`umai_mcp_tool_calls_total{tool, outcome}` SHALL go up by one when a tool call ends, with `tool` its name and `outcome` `ok` or the `error` code of its failure result. A call that ends in a bug SHALL count `unexpected`. Counting SHALL NOT fail or change a call.

#### Scenario: A tool ends in an error
- **WHEN** `search_restaurants` ends with `invalid_query`
- **THEN** the counter for that tool and that outcome goes up by one, and no other changes

#### Scenario: A tool succeeds
- **WHEN** `get_restaurant_details` returns a restaurant
- **THEN** its counter with outcome `ok` goes up by one

### Requirement: Reads from tabelog.com are counted by kind, source and outcome
`umai_mcp_tabelog_requests_total{kind, source, outcome}` SHALL go up by one for each read the client sends or refuses, once however many HTTP requests it took. `kind` is `page`, `json`, `map` or `redirect`; `source` is `tool` unless background work marks its reads, as the genre crawl does with `genre_crawl`; `outcome` is `ok`, `not_found`, `unreachable`, `upstream`, `unparseable` (a JSON read whose answer is not JSON), `challenged` or `refused`.

#### Scenario: A failed read
- **WHEN** a page read fails on the network, and a map read is answered with an HTTP error
- **THEN** one `unreachable` with kind `page` and one `upstream` with kind `map` are counted, each with source `tool`

#### Scenario: A background read
- **WHEN** a read is made by work that marks its source as `genre_crawl`
- **THEN** it is counted with that source, and the reads made for tool calls are not

#### Scenario: A path the client refuses
- **WHEN** a read is asked for a path that robots.txt disallows
- **THEN** no request is sent and one `refused` is counted

### Requirement: Cache hits are counted
`umai_mcp_tabelog_cache_hits_total{kind}` SHALL go up by one when a read is answered from the client's cache; such a read SHALL NOT be counted in `umai_mcp_tabelog_requests_total`.

#### Scenario: A cached read
- **GIVEN** a page was read a moment ago
- **WHEN** it is read again
- **THEN** the hit counter for its kind goes up by one and the request counter does not change

### Requirement: Challenges are counted by result
`umai_mcp_challenges_total{result}` SHALL go up by one for each challenge a read meets: `solved` when a solver gets past it, `solver_failed` when it fails, `still_challenged` when the site challenges again after solving, `solver_off` when no solver is configured, `not_retried` when one is configured but the read is of a kind that never goes through it (JSON, map and redirect reads). `solver_failed` SHALL be counted only when the solver ran. The solver's address or messages SHALL NOT be labels.

#### Scenario: A solver failure
- **GIVEN** a solver is configured
- **WHEN** it fails to solve a challenge
- **THEN** `solver_failed` goes up by one

#### Scenario: A read that never uses the solver
- **GIVEN** a solver is configured
- **WHEN** a map read is answered with a challenge
- **THEN** `not_retried` goes up by one, and `solver_failed` does not

#### Scenario: No solver
- **GIVEN** no solver is configured
- **WHEN** a challenge is met
- **THEN** `solver_off` goes up by one and no solver failure is counted

### Requirement: Store sizes are read at each scrape
`umai_mcp_store_size_bytes{store}` SHALL be the size in bytes of each store in the data directory when the endpoint is scraped, the database file and its write-ahead log together, `store` being `catalogue` or, once the server keeps a genre tree, `genres`. A store that does not exist SHALL be left out.

#### Scenario: Sizes
- **WHEN** the endpoint is scraped after the catalogue has learnt locations
- **THEN** the size of `catalogue.sqlite3` and its `-wal` file together is shown, and a later scrape shows its new size

### Requirement: The genre tree is reported once it exists
When the server keeps a genre tree, `umai_mcp_genre_tree_complete` SHALL be 1 when the tree is complete and 0 when it is not, and the reads of its crawl SHALL carry source `genre_crawl`. Where there is no genre tree the metric SHALL NOT be exposed.

#### Scenario: Incomplete tree
- **GIVEN** the genre tree has failed lists
- **WHEN** the endpoint is scraped
- **THEN** `umai_mcp_genre_tree_complete` is 0

#### Scenario: No genre tree
- **GIVEN** the server keeps no genre tree
- **WHEN** the endpoint is scraped
- **THEN** the metric is absent

### Requirement: Labels hold only fixed values
Every label value SHALL come from a fixed set in the code. A coordinate, name, query, restaurant id, path or address SHALL NOT appear in any metric name, label or value.

#### Scenario: Private values
- **WHEN** every tool is called with coordinates, names, queries and ids
- **THEN** none of them is in the exposition

### Requirement: The metrics are documented
The README SHALL list the setting, each metric with its labels, a scrape example, that the port must not be exposed publicly, that the process metrics need Linux, and that `unparseable` covers only JSON reads. It SHALL name the challenge metric as a metric only, saying nothing about running a solver.

#### Scenario: The README
- **WHEN** the README is read
- **THEN** it has the setting, the metrics, the example and the warning
