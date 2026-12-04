# Design

## Context

See proposal.md (Why) for motivation and `specs/tabelog-access/spec.md` for the required behaviour.

Current state: `tabelog/client.py` has only `create_client()`, which returns an `httpx2.AsyncClient` with base URL, User-Agent, `Accept-Language: ja,en;q=0.8`, timeouts and `follow_redirects=True`. Nothing calls it yet, and `server.py` registers no tools.

What a probe found on 2026-12-04 (a few requests with the project's User-Agent, from a residential IP in Switzerland):

| Path | Result |
|---|---|
| `/robots.txt`, `/tokyo/`, `/en/` | 200, with `__cf_bm` and site session cookies set |
| `/`, `/tokyo/A1301/A130101/13002251/` (restaurant), `…/dtlrvwlst/` (reviews) | 403, `cf-mitigated: challenge`, body `<title>Just a moment...</title>` with `challenge-platform` scripts |

- robots.txt has `User-agent: *` disallow only `/ad_mobile/`, `/rvwr/*/visitdtl/`, `/yoyaku/tabelog_booking/`, `/blog/to_blog`, `/btb/`, `/*_disallow_bot` and `/*_disallow_bot.js`. Named crawlers get a `Crawl-delay` of 5–10 s.
- The locale is chosen by the path: un-prefixed paths are Japanese, while `/en/`, `/cn/`, `/tw/` and `/kr/` are translations with less data.
- We have not yet checked whether a browser User-Agent changes the outcome. It was decided against anyway (D2).

## Goals / Non-Goals

**Goals:**
- One `fetch_page(path)` entry point that tools call. It handles locale, politeness, caching, challenge detection and the solver fallback.
- Fully testable offline: all timing, network and solver behaviour is injectable.
- The solver is purely optional. Without it, the image works on its own and fails clearly on challenged pages.

**Non-Goals:**
- Parsing any page (later changes add parsers and tools).
- Login, cookies or clearance persisted across restarts, proxies, IP rotation.
- Making challenged pages work without a solver.

## Decisions

### D1. A `TabelogClient` class in `client.py` that owns the whole fetch pipeline
`client.py` stays the only module that does network I/O. It exposes:

```python
class TabelogClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport=None,
        solver_transport=None,
        clock=time.monotonic,
        sleep=anyio.sleep,
    ) -> None: ...
    async def fetch_page(self, path: str) -> Page: ...
    async def aclose(self) -> None: ...  # plus async context manager
```

Pipeline for `fetch_page(path)`:
1. **Validate the path:** it must start with `/`, have no scheme or host, no locale prefix (`/en/`, `/cn/`, `/tw/`, `/kr/`), and must not match the robots.txt disallow list (a static tuple of patterns in `client.py`, checked with `fnmatch`-style `*`). Failure → `InvalidPathError`, with no I/O.
2. **Check the cache:** on a hit, return the cached `Page`.
3. **Rate limit:** take an `anyio.Lock`, then sleep until `last_request_start + interval`. The lock is held for the whole request, including any solver retry, which serialises all fetches (spec: one in flight).
4. **Direct GET** with the existing `httpx2` client. `Accept-Language` becomes `ja` (dropping the `en` fallback). In `reuse` mode, a valid clearance adds its cookies and User-Agent (D3a).
5. **Classify** the response: 200 → page; 403 with a challenge (D4) → solver step; 404 → `NotFoundError`; 429/5xx/other → `UpstreamError(status)`; `httpx2.TransportError`/timeout → `NetworkError`.
6. **Solver step (D3):** in `solve` or `reuse` mode, drop any clearance that was just challenged, wait out the rate limit again, then make one solver call; in `reuse` mode store the new clearance. In `off` mode, raise `ChallengeBlockedError`.
7. **Store** successful pages in the cache.

`Page` is a frozen pydantic model in `models.py`: `path`, `url` (the final URL after redirects), `html`, `fetched_via: Literal["direct", "solver"]`. It is a domain object that parsers will take as input.

Errors live in a new `tabelog/errors.py`: base `TabelogError(path)`, with subclasses `InvalidPathError`, `ChallengeBlockedError`, `NotFoundError`, `UpstreamError(status)` and `NetworkError`. Later tool adapters map these to MCP tool errors with readable messages.

*Alternative:* keep `create_client()` and put the logic in free functions. Rejected because the cache, lock and last-request time are shared state with a lifecycle, and a class makes that explicit.

### D2. Honest User-Agent; no browser impersonation
Direct requests keep `tabelog-mcp/<version> (+https://github.com/erost/tabelog-mcp)`. We could spoof a browser User-Agent, but Cloudflare's managed challenge also checks the TLS (JA3/JA4) and HTTP/2 fingerprint, which stays Python's under `httpx2`. A Chrome User-Agent with a Python fingerprint is a known bot signal and is unlikely to help. A client that really impersonates a browser (such as `curl_cffi`) would undo the "httpx2 only" decision from the tech-stack design.

The one exception is `reuse` mode (D3a). There, requests carrying the solver's clearance send the solver's User-Agent, because Cloudflare rejects the clearance with any other User-Agent. This happens only after a real browser has passed the challenge, and only when the operator chooses that mode.

*Alternatives:* browser User-Agent on every request (rejected: probably ineffective and misleading); `curl_cffi` (rejected: new native dependency and a banned-API exception, for an outcome FlareSolverr already gives).

### D3. FlareSolverr as an optional fallback, called over HTTP
`flaresolverr_mode` selects one of three behaviours:

| Mode | On challenge | Later requests |
|---|---|---|
| `off` (default) | `ChallengeBlockedError` | direct, honest User-Agent |
| `solve` | one solver call, with a fresh FlareSolverr browser each time | direct, honest User-Agent |
| `reuse` | one solver call; keep the clearance it returns (D3a) | direct, with clearance while it's valid |

In `solve` and `reuse` mode a challenged request is sent as:

```json
POST {flaresolverr_url}/v1
{"cmd": "request.get", "url": "https://tabelog.com{path}", "maxTimeout": <ms>}
```

The response is `{"status": "ok", "solution": {"status": 200, "url": ..., "response": "<html>", "cookies": [...], "userAgent": "..."}}`. Anything other than `status == "ok"` with `solution.status == 200` and a non-challenge body (D4 applied to the solution) → `ChallengeBlockedError`, with the solver's message logged. Solver transport errors and timeouts also raise `ChallengeBlockedError`, not `NetworkError`, because the page is still blocked from the caller's point of view. A solved page with `solution.status == 404` is mapped to `NotFoundError`.

The solver call uses its own `httpx2.AsyncClient` (injectable transport for tests), with a timeout of `flaresolverr_timeout + 5 s`.

Why use the solver as a fallback and not for everything: most pages (area and list pages) return 200 directly and quickly. Chromium is slow (seconds per page) and brittle, so it is used only where it is needed. If FlareSolverr breaks, only the challenged pages fail.

The solver always returns the page itself, so a solved request never needs a second direct request.

*Alternatives:* FlareSolverr sessions (`sessions.create`) to keep one browser warm. Deferred: faster than `solve`, but adds session lifecycle and cleanup, and `reuse` covers the same need more cheaply when it works. Byparr and similar FlareSolverr-compatible services work unchanged, since only the `/v1` API is used.

### D3a. Clearance reuse (`reuse` mode)
FlareSolverr's documentation states that the returned cookies can be used to pass Cloudflare from other HTTP clients. Cloudflare binds `cf_clearance` to the User-Agent and to the IP that solved the challenge. It may also check the TLS fingerprint, which we can't match from `httpx2` (D2), so reuse is best effort.

- **Clearance:** a frozen model with `cookies: dict[str, str]` (only cookies whose domain matches `tabelog.com`), `user_agent: str` and `expires_at: float`. The expiry is that of `cf_clearance`, or solve time plus 30 minutes if it has no expiry or isn't present. It is stored on the `TabelogClient` and guarded by the same lock as the rate limiter.
- **Replay:** while it is valid (`clock() < expires_at`), direct requests send its cookies and `User-Agent`. They are passed per request, not set on the shared cookie jar, so expiring or dropping the clearance leaves no traces behind.
- **Invalidation:** a challenged request that carried clearance drops it before the solver call. The solver's answer may install a new one. Expired clearance is dropped on read.
- **Failure mode:** if Cloudflare never accepts the replayed cookie (for example because of the TLS fingerprint), every challenged page costs one extra direct request before it is solved, compared with `solve`. The live tests (task 6) measure this; if reuse never works for tabelog.com, the README says so and recommends `solve`.
- **Privacy:** cookie values are never logged. Logs record only "clearance stored", "used", "expired" or "dropped", with its expiry.

*Alternative:* always reuse when a solver is configured, with no separate mode. Rejected: `reuse` changes the User-Agent the site sees and its benefit is unproven, so the operator should opt in knowingly, and `solve` stays available as the predictable option.

### D4. Challenge detection
A response is a challenge when `status == 403` and (`cf-mitigated: challenge` header **or** the body contains `<title>Just a moment...</title>` or `/cdn-cgi/challenge-platform/`). The body check covers the solver output, which has no Cloudflare headers, and possible header changes. A saved challenge page becomes the fixture `tests/fixtures/html/cloudflare_challenge.html`. The body markers are kept in one tuple so they are easy to update.

### D5. Rate limit and cache are small in-house code, not dependencies
- **Rate limit:** one `anyio.Lock` and a `last_start: float`, with `clock` and `sleep` injected so tests run instantly. The default interval of 3 s sits between robots.txt's `Crawl-delay` of 5 s for named crawlers and interactive human browsing. A chat lookup usually needs one to three pages.
- **Cache:** a `dict[str, tuple[float, Page]]` with TTL expiry on read and a size cap (default 128 entries, oldest-inserted evicted, since dicts keep insertion order). Keyed by the normalised path, including the query string.

*Alternative:* `aiolimiter`, `cachetools` or `hishel`. Rejected: each adds a dependency (with a Python 3.15 wheel check) for about 30 lines of code, and HTTP-semantics caching (`hishel`) doesn't fit, because Tabelog pages are `no-cache` and we want a fixed TTL.

### D6. Settings
New fields on `Settings` (env `TABELOG_MCP_*`):

| Field | Type / default | Purpose |
|---|---|---|
| `flaresolverr_mode` | `Literal["off", "solve", "reuse"]` = `"off"` | Solver behaviour (D3) |
| `flaresolverr_url` | `HttpUrl \| None` = `None` | Solver endpoint. A model validator requires it when the mode isn't `off` and rejects it when the mode is `off`, so a misconfiguration fails at startup instead of being silently ignored |
| `flaresolverr_timeout` | `float` = 60.0, `gt=0` | Seconds; sent as `maxTimeout` |
| `request_interval` | `float` = 3.0, `ge=1` | Minimum seconds between request starts. The floor of 1 s prevents misconfiguration from turning the server into a hammer |
| `cache_ttl` | `float` = 600.0, `ge=0` | Seconds; `0` disables the cache |

### D7. Lifecycle: the server owns one client
`create_server(settings)` passes `MCPServer` a lifespan that opens a `TabelogClient` and yields it in the lifespan context, so tools can reach it through `ctx.request_context.lifespan_context`, and closes it on shutdown. `__main__.py` passes the settings it already builds. No tool uses the client yet. `test_server.py` checks that the lifespan opens and closes it.

### D8. Compose deployment
A new `compose.yaml` in the repo root:
- `tabelog-mcp`: `image: ghcr.io/erost/tabelog-mcp:${TABELOG_MCP_VERSION:-0.1}` with a `build: .` fallback. `TABELOG_MCP_TRANSPORT=streamable-http`, `HOST=0.0.0.0`, `FLARESOLVERR_MODE=solve`, `FLARESOLVERR_URL=http://flaresolverr:8191`. The default was planned as `reuse`, but it changed to `solve` after the live tests showed that `reuse` gains nothing on tabelog.com (see Anonymous access findings). Port published to `127.0.0.1:8000` only. `ALLOWED_HOSTS` includes `localhost:*`.
- `flaresolverr`: `ghcr.io/flaresolverr/flaresolverr:<exact tag>`, not published on the host, reachable only on the compose network, `LOG_LEVEL=info`, `restart: unless-stopped`.

stdio users who want the solver run FlareSolverr themselves and set the mode and URL. The README documents both setups. The existing image and the `docker:smoke` task are unchanged. A new task `mise run compose:config` runs `docker compose config -q`. `ci.yml` runs it in the Docker job next to `docker:build`, not in `check`, so a local `check` still doesn't need Docker. This validates the file without pulling Chromium.

### D9. Research on anonymous access as opt-in live tests
`tests/live/test_access.py` (`-m live`, never in CI) uses the real `TabelogClient` with default settings, plus the solver mode and URL from `TABELOG_MCP_FLARESOLVERR_MODE` and `TABELOG_MCP_FLARESOLVERR_URL` in the environment. It fetches one URL of each page type: area top, area restaurant list, restaurant top, review list, photo list, menu and ranking. It runs once per solver mode. It asserts that the page is Japanese (`<html lang="ja">`), and records `fetched_via`, whether clearance was replayed successfully, and any login-gated markers (for example "ログインすると" prompts or truncated review text). The findings are written into the "Anonymous access findings" section of this design before archive. Restrictions we already know about: saving and bookmarking, reservation flows, and some reviewer-profile detail pages need an account. Review text and ratings are expected to be public.

## Risks / Trade-offs

- [FlareSolverr stops solving after Cloudflare changes] → Only challenged pages fail, with `ChallengeBlockedError`. The image tag is pinned exactly and bumped deliberately; any FlareSolverr-compatible service can be swapped in.
- [Bypassing bot protection conflicts with the site's terms] → Opt-in, documented in the README as the operator's decision, limited to personal use by the same rate limit and cache, and robots.txt disallows are honoured.
- [The challenge set changes, e.g. area pages become challenged too] → Detection is per response, so the fallback covers any page. The live tests show the drift.
- [Chromium sidecar cost: ~500 MB RAM, seconds per solve] → Only used on challenge, and in `reuse` mode ideally once per clearance lifetime. Compose users who don't want it can set the mode to `off` and drop the service.
- [Cloudflare rejects the replayed clearance (TLS fingerprint, IP change)] → `reuse` falls back to solving on every challenge, at the cost of one extra direct request. The live tests measure this and the README reports the result.
- [`reuse` sends a browser User-Agent] → Only in that opt-in mode, only with clearance a real browser obtained, and documented as the operator's choice.
- [The 3 s interval makes multi-page tool calls slow] → The cache absorbs repeats. The interval can be configured down to 1 s, and later tools should be designed to need few pages.
- [In-memory cache is lost on restart and not shared between replicas] → Acceptable for a single-user server.

## Migration Plan

Additive. `create_client()` is replaced by `TabelogClient`, which has no callers yet. Rollback means reverting the commit. Existing `docker run` users see no change, because the solver is unset by default.

## Open Questions

Resolved by the live tests on 2026-12-04:
- **FlareSolverr image tag:** `ghcr.io/flaresolverr/flaresolverr:v3.5.2` (released 2026-09-12, amd64 and arm64). It gets every challenged page type.
- **Is replayed clearance accepted?** No: there is none to replay (see findings). `solve` is the compose default and the README recommendation. `reuse` is kept as specified, at the cost of one wasted direct request per challenged page.

Still open, for later changes:
- Whether FlareSolverr sessions or `disableMedia: true` would cut the 7–20 s solve time. Decide when tools need several challenged pages per call.

## Anonymous access findings

`tests/live/test_access.py`, run on 2026-12-04 from a residential IP in Switzerland, once per mode, with FlareSolverr v3.5.2 on the same host. The restaurant was the first one listed on `/tokyo/rstLst/` (`/tokyo/A1314/A131401/13136847/`).

| Page type | Path | `off` (honest client) | `solve` / `reuse` |
|---|---|---|---|
| Area top | `/tokyo/` | 200 | direct, 200 |
| Area restaurant list | `/tokyo/rstLst/` | challenged | solver (≈7 s) |
| Ranking | `/tokyo/rank/` | challenged | solver (≈12 s) |
| Restaurant top | `<restaurant>/` | challenged | solver (≈15 s) |
| Review list, page 1 and 2 | `<restaurant>/dtlrvwlst/`, `…/COND-0/smp1/?PG=2` | challenged | solver (≈12–13 s) |
| Photo list | `<restaurant>/dtlphotolst/smp2/` | 200 | direct, 200 |
| Menu | `<restaurant>/dtlmenu/` | challenged | solver (≈20 s) |

- **Challenges:** they apply per path type, from the first request, without any rate trigger. Most pages that tools will need are challenged, so the server is of little use in `off` mode.
- **Japanese:** every fetched page has `<html lang="ja">`.
- **Clearance reuse doesn't work on tabelog.com.** FlareSolverr reports "Challenge not detected!": its browser passes Cloudflare passively, and the cookies it returns contain no `cf_clearance`, only `__cf_bm` and the site and analytics cookies, all without an expiry. Cloudflare judges each request by the client itself (most likely the TLS/HTTP fingerprint), so in `reuse` mode every replayed request to a protected path got 403 with `cf-mitigated: challenge` and was solved again. In one earlier run, a replayed request to the menu page got a 404 instead; it didn't happen again. The client stores the clearance with the 30-minute fallback lifetime, as designed.
- **Anonymous access:** nothing that the probed pages show is gated behind a login. Review pages, including page 2, are readable. The only login markers are the header link "無料会員登録/ログイン" and an app-notification notice ("…ログインすると「お知らせ」に表示されます"). "続きを読む" on the restaurant top expands review excerpts that the review list shows in full. As expected, bookmarking, reservations and reviewer visit details (robots.txt-disallowed) need an account or are out of scope.
- **Cost:** a run fetches 8 pages in about 2 minutes in `solve` mode, dominated by solve time. The 3 s interval adds little on top.
