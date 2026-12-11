# tabelog-mcp

An [MCP](https://modelcontextprotocol.io) server to search restaurants on [tabelog.com](https://tabelog.com).

> Early stage: the server runs but exposes no tools yet.

## Run with Docker

Released images are published to GHCR from version tags (`X.Y.Z` and `X.Y`; there is no `latest`).

Streamable HTTP (the image default) on `http://localhost:8000/mcp`:

```sh
docker run --rm -p 127.0.0.1:8000:8000 ghcr.io/erost/tabelog-mcp:0.1.0
```

stdio, for MCP clients that launch the server themselves:

```json
{
  "mcpServers": {
    "tabelog": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "-e", "TABELOG_MCP_TRANSPORT=stdio", "ghcr.io/erost/tabelog-mcp:0.1.0"]
    }
  }
}
```

### With FlareSolverr (docker compose)

tabelog.com is behind Cloudflare, which answers some pages (restaurant pages, reviews) with a bot
challenge instead of the page. Without help, those fetches fail with a clear "blocked by a
Cloudflare challenge" error. [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr) runs a
real browser that gets past the challenge. [`compose.yaml`](compose.yaml) runs it next to the
server:

```sh
docker compose up -d                              # http://localhost:8000/mcp
IMAGE=tabelog-mcp:dev docker compose up -d        # with a local `mise run docker:build`
```

For stdio, run FlareSolverr yourself and point the server at it:

```sh
docker run -d --name flaresolverr -p 127.0.0.1:8191:8191 ghcr.io/flaresolverr/flaresolverr:v3.5.2
```

and add `"-e", "TABELOG_MCP_FLARESOLVERR_MODE=solve", "-e", "TABELOG_MCP_FLARESOLVERR_URL=http://host.docker.internal:8191"`
to the `docker run` arguments above (on Linux also `"--add-host", "host.docker.internal:host-gateway"`).

> [!IMPORTANT]
> Using FlareSolverr bypasses tabelog.com's bot protection. It is off by default and meant for
> personal, low-volume use: the server keeps the same pace and cache limits either way. Whether
> to enable it is your decision.

| `TABELOG_MCP_FLARESOLVERR_MODE` | On a challenge | Trade-off |
|---|---|---|
| `off` (default) | the fetch fails | never bypasses; challenged pages are unavailable |
| `solve` | retried through FlareSolverr, fresh browser each time | a few seconds per challenged page |
| `reuse` | as `solve`, then FlareSolverr's cookies are replayed on later requests | those requests send FlareSolverr's browser User-Agent; **currently no benefit on tabelog.com** (below) |

**Use `solve` for tabelog.com.** Measured on 2026-12-04: FlareSolverr's browser is not challenged
at all, so Cloudflare issues no `cf_clearance` cookie, and every replayed request to a protected
page is challenged again. `reuse` then costs one extra request per page and gains nothing. It
stays available in case Cloudflare's setup for the site changes. A solved page takes about
7–20 seconds; pages that are not challenged (for example `/tokyo/` and photo lists) stay fast.

### How the server uses tabelog.com

- Always the Japanese site (it has more data than the translated editions), with `Accept-Language: ja`.
- Identifies itself as `tabelog-mcp/<version>` (except replayed requests in `reuse` mode).
- At most one request at a time, at least `TABELOG_MCP_REQUEST_INTERVAL` seconds apart; pages are
  cached in memory for `TABELOG_MCP_CACHE_TTL` seconds.
- Never fetches paths that tabelog.com's robots.txt disallows. No login: everything is anonymous.

### Configuration

| Variable | Default | |
|---|---|---|
| `TABELOG_MCP_TRANSPORT` | `stdio` (`streamable-http` in the image) | `stdio` or `streamable-http` |
| `TABELOG_MCP_HOST` / `TABELOG_MCP_PORT` | `127.0.0.1` / `8000` (`0.0.0.0` in the image) | HTTP bind address |
| `TABELOG_MCP_ALLOWED_HOSTS` | `["localhost:*","127.0.0.1:*","[::1]:*"]` | JSON list of accepted `Host` headers |
| `TABELOG_MCP_ALLOWED_ORIGINS` | `["http://localhost:*",...]` | JSON list of accepted `Origin` headers |
| `TABELOG_MCP_LOG_LEVEL` | `INFO` | |
| `TABELOG_MCP_LOG_FORMAT` | `auto` | `auto`, `json` or `console` (logs go to stderr) |
| `TABELOG_MCP_FLARESOLVERR_MODE` | `off` | `off`, `solve` or `reuse` (see above) |
| `TABELOG_MCP_FLARESOLVERR_URL` | unset | FlareSolverr endpoint; required unless the mode is `off`, rejected when it is |
| `TABELOG_MCP_FLARESOLVERR_TIMEOUT` | `60` | Seconds FlareSolverr may spend on one challenge |
| `TABELOG_MCP_REQUEST_INTERVAL` | `3` | Minimum seconds between requests to tabelog.com (at least `1`) |
| `TABELOG_MCP_CACHE_TTL` | `600` | Seconds a page stays cached; `0` disables the cache |

When exposing the HTTP transport under another hostname, add it to `TABELOG_MCP_ALLOWED_HOSTS`.

## Development

Requires [mise](https://mise.jdx.dev) and Docker.

```sh
mise install        # pinned toolchain (Python, uv, ...)
mise run setup      # dependencies + git pre-commit hook
mise run check      # lint, typecheck, tests
mise run docker:build && mise run docker:smoke
mise run test -m live    # opt-in: real requests to tabelog.com (see tests/live/)
```

Parser fixtures in `tests/fixtures/html/` are synthetic: they keep the structure the
parser reads from a real page, with generated names, ids and numbers. `capture_fixture.py`
saves the real page to the gitignored `tests/fixtures/raw/` and synthesizes the fixture from
it; list pages are challenged, so capturing needs the solver configured (see above), e.g.
after tabelog.com changes its markup:

```sh
TABELOG_MCP_FLARESOLVERR_MODE=solve TABELOG_MCP_FLARESOLVERR_URL=http://127.0.0.1:8191 \
  uv run python scripts/capture_fixture.py '/tokyo/A1302/rstLst/udon/' restaurant_list_standard --items 5
uv run python scripts/synthesize_fixture.py restaurant_list_standard --items 5   # again, offline
mise run test --snapshot-update   # then review the snapshot diff
```

Options: `--items N` (keep the first N restaurants), `--total N` (result count), `--seed N`
(random values), `--name FORMAT` (default `Restaurant {n}`).

See [AGENTS.md](AGENTS.md) for the stack, conventions and all tasks.

## Releasing

1. Bump `version` in `pyproject.toml` in a pull request and merge it.
2. Optionally dry-run the checks first: `TAG=v0.1.0 COMMIT=origin/main mise run release:verify`.
3. Tag the merge commit and push the tag: `git tag v0.1.0 && git push origin v0.1.0`.
4. The `release` workflow verifies the tag, builds and smoke-tests the image for each platform, and only then publishes it to GHCR.

## License

[Apache-2.0](LICENSE)
