# Tasks

## 1. Settings and domain types

- [x] 1.1 Add `flaresolverr_mode` (`off`/`solve`/`reuse`), `flaresolverr_url`, `flaresolverr_timeout`, `request_interval` (`ge=1`) and `cache_ttl` (`ge=0`) to `Settings`, with docstrings and the mode/URL consistency validator (design D6). Verify with `tests/unit/test_config.py` cases for:
  - defaults;
  - env parsing (`TABELOG_MCP_FLARESOLVERR_MODE`, `_URL`);
  - mode `solve` or `reuse` without a URL, and a URL with mode `off`, both rejected;
  - `request_interval=0.5` rejected.
- [x] 1.2 Add `tabelog/errors.py` (`TabelogError` and `InvalidPathError`, `ChallengeBlockedError`, `NotFoundError`, `UpstreamError(status)`, `NetworkError`, each carrying `path`) and the frozen `Page` model in `tabelog/models.py` (design D1). Verify with `mise run typecheck` and a unit test that error messages include the path (and the status for `UpstreamError`).

## 2. Direct fetch pipeline

- [x] 2.1 Replace `create_client()` with `TabelogClient` (async context manager, injectable `transport`, `clock`, `sleep`) and `fetch_page(path)` doing path validation (locale prefixes, robots.txt disallow list, absolute URLs) and a direct GET with `Accept-Language: ja` and the honest User-Agent (design D1, D2). Verify with `tests/unit/test_client.py` using `httpx2.MockTransport`: headers and URL on a 200; each invalid path raises `InvalidPathError` with no request sent.
- [x] 2.2 Map responses and transport failures to typed errors: 404 → `NotFoundError`, 429/5xx/other → `UpstreamError`, timeout or connect error → `NetworkError`. Verify with one unit test per kind.
- [x] 2.3 Add challenge detection (header or body markers, design D4). Save the Cloudflare "Just a moment..." page as `tests/fixtures/html/cloudflare_challenge.html` (from the 2026-12-04 probe, or re-captured). Verify with unit tests: 403 with header → challenge; 403 with fixture body and no header → challenge; plain 403 → `UpstreamError`; in mode `off` a challenge raises `ChallengeBlockedError`, whose message mentions `TABELOG_MCP_FLARESOLVERR_MODE`.

## 3. Politeness: rate limit and cache

- [x] 3.1 Add the lock-plus-interval rate limiter, using the injected `clock` and `sleep` (design D5). Verify with unit tests on a fake clock: two sequential fetches sleep for the remaining interval; two concurrent fetches (anyio task group) never overlap inside the transport handler.
- [x] 3.2 Add the TTL cache with a size cap (design D5). Verify with unit tests: repeat within the TTL → one transport call; after the TTL → two calls; errors are not cached; `cache_ttl=0` disables caching; the oldest entry is evicted at the cap.

## 4. FlareSolverr fallback

- [x] 4.1 Add the solver call (`POST {url}/v1`, `request.get`, `maxTimeout`) on its own `httpx2` client with an injectable `solver_transport`. It is used only after a detected challenge, only in mode `solve` or `reuse`, and inside the same rate-limit lock (design D3). Verify with unit tests:
  - solver success returns a `Page` with `fetched_via="solver"`;
  - a 200 direct response never calls the solver;
  - solver `status != "ok"`, solver timeout, and a solution body that is still a challenge each raise `ChallengeBlockedError`;
  - a solution with status 404 raises `NotFoundError`.
- [x] 4.2 Add clearance reuse for mode `reuse` (design D3a): keep the solution's `tabelog.com` cookies, `userAgent` and expiry; replay them per request while valid; drop them on challenge or expiry. Verify with unit tests on a fake clock:
  - after a solve, the next direct request carries the solver's cookies and User-Agent and the solver is not called;
  - a challenged request with clearance drops it, calls the solver once and stores the new clearance;
  - expired clearance is not sent;
  - cookies for other domains are ignored;
  - mode `solve` never sends cookies or a browser User-Agent.
- [x] 4.3 Log fetch outcomes with structlog (path, status, `fetched_via`, cache hit, solver duration, clearance stored/used/expired/dropped; never page bodies or cookie values), only to stderr. Verify with a unit test using `structlog.testing.capture_logs` that also asserts no cookie value appears in any event.

## 5. Server wiring and deployment

- [x] 5.1 Change `create_server(settings)` to own a `TabelogClient` through the `MCPServer` lifespan, and pass the settings from `__main__.py` (design D7). Verify that `tests/unit/test_server.py` still connects with no tools, and that a new test shows the client is closed on shutdown.
- [x] 5.2 Add `compose.yaml` (tabelog-mcp over Streamable HTTP on `127.0.0.1:8000`, with `FLARESOLVERR_MODE=reuse`, plus `flaresolverr` pinned to an exact, current release tag, not published to the host) and a `compose:config` mise task. Add the task to the Docker job in `.github/workflows/ci.yml` (design D8). Verify with `mise run compose:config`.
- [x] 5.3 Document in `README.md`: the new settings, Japanese-only access, the politeness defaults, the compose setup, running FlareSolverr yourself for stdio, the three solver modes (`off`/`solve`/`reuse`) with their trade-offs (latency, and the browser User-Agent sent in `reuse`), and that the solver is opt-in and bypasses the site's bot protection at the operator's discretion. Verify that the documented `docker compose up` starts both services and that the server answers on `127.0.0.1:8000/mcp`.
- [x] 5.4 Update `AGENTS.md` (layout: `tabelog/errors.py`, `compose.yaml`; commands: `compose:config`; rule: tools fetch only through `TabelogClient.fetch_page`). Verify that the file lists them.

## 6. Live research (opt-in)

- [x] 6.1 Add `tests/live/test_access.py` (`-m live`): fetch area top, area list, restaurant top, review list, photo list, menu and ranking pages; assert `<html lang="ja">`; record `fetched_via`, clearance replay success and login-gated markers. Verify by running `mise run test -m live` once per mode (`off`, `solve`, `reuse`), using a local FlareSolverr published on `127.0.0.1:8191` (the README's stdio setup) for the last two.
- [x] 6.2 Fill the "Anonymous access findings" section of `design.md` with the results of 6.1: which page types are challenged, whether the pinned FlareSolverr solves them, whether replayed clearance is accepted and how long it lasts, and what anonymous access can't see. Resolve the open questions on the FlareSolverr tag and on reuse, and adjust the README recommendation and compose default if `reuse` doesn't work. Verify that the section has no placeholder text left.

## 7. Integration

- [x] 7.1 Run `mise run check` (lint, strict typecheck, tests with ≥ 90 % coverage), `mise run docker:build`, `mise run docker:smoke` and `mise run compose:config`, and verify that all pass.

## Workflow follow-up

- Open a PR referencing issue #6. After CI is green and the PR is merged, archive the change with `/opsx:archive`.
