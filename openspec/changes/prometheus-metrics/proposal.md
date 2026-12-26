# Proposal

## Why

Issue #80. The server is meant to run unattended and be self-hosted, and nothing tells its operator how it is doing: when tabelog.com starts to challenge or refuse requests, when a solver stops working, when a tool starts to fail, or when the stores grow, the only evidence is stderr logs. A self-hoster who runs Prometheus can't alert on any of it. Response times are not wanted; the questions are how the tools end, how the requests to tabelog.com fail, and how big the process and its data are.

## What Changes

- **New capability `metrics`**: counters and gauges in Prometheus' text format, on their own port. `UMAI_MCP_METRICS_PORT` unset (the default) means off; a port means on. The port is separate from the one MCP clients use, so it is not exposed by accident. It binds to `UMAI_MCP_HOST`. On stdio the setting is ignored with a warning, since a stdio server is the child of one client and there is nothing to scrape.
- **Tool calls**: `umai_mcp_tool_calls_total{tool, outcome}`, `outcome` being `ok` or the tool's error code.
- **Reads from tabelog.com**: `umai_mcp_tabelog_requests_total{kind, source, outcome}` (`kind` page, json, map or redirect; `source` `tool` or `genre_crawl`; `outcome` ok, not_found, unreachable, upstream, unparseable (JSON reads only), challenged or refused) and `umai_mcp_tabelog_cache_hits_total{kind}`.
- **Challenges**: `umai_mcp_challenges_total{result}`, `result` being `solved`, `solver_failed`, `still_challenged`, `solver_off` or `not_retried` (a solver is configured but the read never uses it), so the failures of a configured solver are counted and no read that never ran it is blamed on it.
- **Process and data**: only the process CPU and resident memory of `prometheus_client` (Linux only), and `umai_mcp_store_size_bytes{store}` (database plus write-ahead log) read at each scrape. No Python runtime, platform or garbage-collector metrics, and no response times.
- Labels hold only fixed values, never a coordinate, name, query, id, path or address. The `genre_crawl` source, the `genres` store and `umai_mcp_genre_tree_complete` are in this spec, and whichever of this change and the genre change (#74, PR #78) is implemented second adds the link; both task lists carry it.
- New dependency: `prometheus_client`.
- **Not in this change**: response times, histograms, traces, dashboards, alert rules, push gateways, metrics on stdio.

## Capabilities

### New Capabilities
- `metrics`: the Prometheus metrics, their labels, the port and the settings that enable them.

### Modified Capabilities

None. The counters hook into the client and the tools without changing what either does.

## Impact

- New: `metrics.py` (the registry, the counters, the store-size collector and the endpoint), `prometheus_client` in `pyproject.toml` and the lock.
- `tabelog/client.py` (counts reads, cache hits and challenges), `tools/` (one decorator per tool), `config.py` (`metrics_port`), `server.py` (starts the endpoint in the lifespan), README, `AGENTS.md` layout.
- No tool changes, no new requests to tabelog.com, no change to any tool's answer.
