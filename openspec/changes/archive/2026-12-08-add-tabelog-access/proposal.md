# Proposal

## Why

Every future tool (search, restaurant details, reviews) needs to fetch tabelog.com pages, and today `tabelog/client.py` is only a bare `httpx2` client factory (issue #6). A probe on 2026-12-04 showed that tabelog.com sits behind Cloudflare: with the project's honest User-Agent, some paths (`/robots.txt`, `/tokyo/`, `/en/`) return 200, while others (`/`, a restaurant page, its review list) return `403` with `cf-mitigated: challenge` and a "Just a moment..." JS challenge page. We need one reliable, polite way to get Japanese-language pages before building any features on top.

The server is for personal use. It makes the same low-volume lookups a person would make in a browser, driven from a chat interface. It is not a crawler or an indexer.

## What Changes

- Add a page-fetching layer in `tabelog/client.py` that every tool will use:
  - **Japanese always:** builds URLs without a locale prefix (rejects `/en/`, `/cn/`, `/tw/`, `/kr/` and similar), sends `Accept-Language: ja`, and keeps the honest `tabelog-mcp/<version>` User-Agent.
  - **Polite by default:** at most one request in flight, a minimum delay between requests (default 3 s, configurable), and a small in-memory TTL cache so repeated lookups don't hit the site again. It never fetches paths that robots.txt disallows for `*` (a static list).
  - **Detects Cloudflare challenges:** recognises a `403` with `cf-mitigated: challenge` (or the challenge page markup) and tells it apart from ordinary HTTP errors.
  - **Optional FlareSolverr fallback**, selected by `TABELOG_MCP_FLARESOLVERR_MODE`:
    - `off` (default): a challenged request fails with a typed `ChallengeBlockedError`.
    - `solve`: a challenged request is retried once through FlareSolverr (`POST /v1`, `request.get`), with a fresh browser each time.
    - `reuse`: like `solve`, but the clearance cookies and User-Agent that FlareSolverr returns are kept in memory and replayed on later direct requests, so most pages skip the solver. If the cookie is challenged it is dropped and the page is solved again.

    When the solver fails, the fetch raises `ChallengeBlockedError`.
  - **Typed errors** for blocked, not found, rate limited / server error, and transport failure, so tools can return clear messages.
- Add settings: `TABELOG_MCP_FLARESOLVERR_MODE` (`off`/`solve`/`reuse`, default `off`), `TABELOG_MCP_FLARESOLVERR_URL` (required when the mode isn't `off`), `TABELOG_MCP_FLARESOLVERR_TIMEOUT`, `TABELOG_MCP_REQUEST_INTERVAL`, `TABELOG_MCP_CACHE_TTL`.
- Add a `compose.yaml` that runs `tabelog-mcp` (Streamable HTTP) next to a pinned `flaresolverr` container. The image still works on its own, without compose.
- Add opt-in live tests (`-m live`) that load each page type anonymously (area list, restaurant top, review list, photos, ranking) and record which are challenged and what anonymous access can't see. The findings go into `design.md`.
- No MCP tools are added: search and details are later changes. Login and authenticated access are out of scope.

## Capabilities

### New Capabilities
- `tabelog-access`: how the server fetches tabelog.com pages: Japanese locale, politeness limits (rate, cache, robots.txt), Cloudflare challenge detection, the optional solver fallback and clearance reuse, and the error contract the tools rely on.

### Modified Capabilities
None. There are no specs yet.

## Impact

- **Code:** `src/tabelog_mcp/tabelog/client.py` (fetch API, rate limit, cache, challenge detection, solver, clearance store), new `tabelog/errors.py`, `config.py` (new settings), `server.py` (owns the client through the server lifespan).
- **Dependencies:** none new. The solver is plain HTTP through `httpx2`, and the cache and rate limiter are small in-house code.
- **Deployment:** new `compose.yaml` with a FlareSolverr image pinned by exact tag. Its Chromium uses roughly 500 MB of RAM and adds a few seconds to each challenged request.
- **Tests:** unit tests with `httpx2.MockTransport` for every path (direct, challenged, solver success and failure, cache, rate limit), a challenge-page HTML fixture, and `tests/live/` probes.
- **Risk:** bypassing the challenge through FlareSolverr goes around the site's bot protection. It is opt-in, the operator decides, and it is limited by the same politeness rules. In `reuse` mode, requests that carry the solver's cookie must also send the solver's browser User-Agent, because Cloudflare binds the cookie to it. That is a deliberate exception to the honest User-Agent, limited to that mode. Cloudflare may also reject the cookie because `httpx2`'s TLS fingerprint isn't a browser's; `reuse` then falls back to solving. FlareSolverr may stop working when Cloudflare changes its challenge. In that case only challenged pages fail, with a clear error.
