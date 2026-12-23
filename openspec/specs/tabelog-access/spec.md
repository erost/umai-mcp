# tabelog-access Specification

## Purpose

Defines how the server fetches tabelog.com pages for its tools: always in Japanese, at a personal-use pace, with Cloudflare challenges detected and optionally resolved through an operator-provided solver, and with a clear error contract when a page cannot be retrieved.

## Requirements

### Requirement: Pages are always fetched in Japanese
The system SHALL fetch every tabelog.com page in its Japanese edition. It SHALL request paths without a locale prefix and SHALL send `Accept-Language: ja`.

#### Scenario: Japanese request headers
- **WHEN** any tabelog.com page is fetched
- **THEN** the request is sent to `https://tabelog.com` with an `Accept-Language` header whose first language is `ja`

#### Scenario: Locale-prefixed path is rejected
- **WHEN** a caller asks for a path that starts with a locale prefix such as `/en/`, `/cn/`, `/tw/` or `/kr/`
- **THEN** the fetch fails with an invalid-path error and no request is sent

### Requirement: Requests identify the client honestly
The system SHALL identify direct requests to tabelog.com with a User-Agent that names `umai-mcp`, its version and the project URL (`https://github.com/erost/umai-mcp`), and SHALL NOT present itself as a web browser. The only exception is a request that carries reused solver clearance, which SHALL send the solver's User-Agent because Cloudflare binds the clearance to it.

#### Scenario: User-Agent on direct requests
- **WHEN** a page is fetched directly from tabelog.com without solver clearance
- **THEN** the `User-Agent` header starts with `umai-mcp/` followed by the server version and contains `https://github.com/erost/umai-mcp`

#### Scenario: User-Agent with reused clearance
- **GIVEN** the solver mode is `reuse` and clearance is held
- **WHEN** a page is fetched directly from tabelog.com
- **THEN** the `User-Agent` header is the one the solver returned with that clearance

### Requirement: Request rate is limited
The system SHALL send at most one request to tabelog.com at a time. It SHALL wait at least the configured interval (default 3 seconds) between the start of consecutive requests, including requests that go through the solver.

#### Scenario: Back-to-back fetches are spaced
- **GIVEN** the request interval is 3 seconds
- **WHEN** two different pages are fetched one after the other
- **THEN** the second request starts no sooner than 3 seconds after the first

#### Scenario: Concurrent fetches are serialised
- **WHEN** two fetches are started concurrently
- **THEN** their requests to tabelog.com do not overlap

### Requirement: Successful pages are cached
The system SHALL keep successfully fetched pages in an in-memory cache for the configured TTL (default 10 minutes) and SHALL serve repeated requests for the same path from that cache without contacting tabelog.com. Failed fetches SHALL NOT be cached.

#### Scenario: Repeated fetch within TTL
- **WHEN** the same path is fetched twice within the cache TTL
- **THEN** only one request is sent to tabelog.com and both fetches return the same page

#### Scenario: Fetch after TTL expiry
- **WHEN** the same path is fetched again after the cache TTL has passed
- **THEN** a new request is sent to tabelog.com

#### Scenario: Errors are not cached
- **WHEN** a fetch fails and the same path is fetched again
- **THEN** a new request is sent to tabelog.com

### Requirement: Paths disallowed by robots.txt are not fetched
The system SHALL refuse to fetch paths that tabelog.com's robots.txt disallows for all user agents, such as `/rvwr/*/visitdtl/`, `/yoyaku/tabelog_booking/`, `/btb/` and `/ad_mobile/`.

#### Scenario: Disallowed path
- **WHEN** a caller asks for a path under `/yoyaku/tabelog_booking/`
- **THEN** the fetch fails with an invalid-path error and no request is sent

### Requirement: Cloudflare challenges are detected
The system SHALL treat a tabelog.com response as a bot challenge when it has status 403 and either the header `cf-mitigated: challenge` or a Cloudflare challenge page body. It SHALL NOT return challenge pages to callers as page content.

#### Scenario: Challenge response
- **WHEN** tabelog.com answers with status 403 and `cf-mitigated: challenge`
- **THEN** the system treats the response as a challenge, not as a page or as a generic HTTP error

#### Scenario: Ordinary forbidden response
- **WHEN** tabelog.com answers with status 403 without challenge markers
- **THEN** the system reports an HTTP error, not a challenge

### Requirement: Challenged requests can fall back to a solver
The system SHALL support three solver modes: `off` (default), `solve` and `reuse`. In `solve` and `reuse` mode it SHALL retry a challenged request once through the configured FlareSolverr-compatible solver and return the page it yields. In `off` mode, or when the solver fails, the fetch SHALL fail with a challenge-blocked error. Pages that are not challenged SHALL be fetched directly.

#### Scenario: Solver resolves a challenge
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver returns the page with status 200
- **THEN** the fetch returns that page

#### Scenario: Solver off
- **GIVEN** the solver mode is `off`
- **WHEN** a direct fetch is challenged
- **THEN** the fetch fails with a challenge-blocked error that says a solver can be configured with `UMAI_MCP_SOLVER_MODE`, without naming a solver product

#### Scenario: Solver fails
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver errors, times out, or returns another challenge
- **THEN** the fetch fails with a challenge-blocked error that refers to the solver without naming a solver product

#### Scenario: Unchallenged page skips the solver
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch returns status 200
- **THEN** the solver is not contacted

#### Scenario: Inconsistent solver configuration
- **WHEN** the server starts with mode `solve` or `reuse` and no solver URL, or with a solver URL and mode `off`
- **THEN** startup fails with a configuration error

### Requirement: Solver settings and messages name no product
The system SHALL read the solver configuration from `UMAI_MCP_SOLVER_MODE`, `UMAI_MCP_SOLVER_URL` and `UMAI_MCP_SOLVER_TIMEOUT` (default 60 seconds). Error messages and logs SHALL refer to "the solver" and SHALL NOT name a specific solver product.

#### Scenario: Solver settings by their generic names
- **GIVEN** `UMAI_MCP_SOLVER_MODE=solve` and `UMAI_MCP_SOLVER_URL` set to a solver endpoint
- **WHEN** a direct fetch is challenged
- **THEN** the request is retried through that endpoint, with the solve time limit taken from `UMAI_MCP_SOLVER_TIMEOUT` (60 seconds by default)

#### Scenario: Configuration error names the generic settings
- **WHEN** the server starts with `UMAI_MCP_SOLVER_MODE=solve` and no `UMAI_MCP_SOLVER_URL`
- **THEN** startup fails with a configuration error that names the solver URL setting and no solver product

### Requirement: Solver clearance can be reused
In `reuse` mode the system SHALL keep the tabelog.com cookies and User-Agent returned by a successful solve in memory, and SHALL send them on later direct requests until the clearance expires or is challenged. A challenged request with clearance SHALL drop it and be solved once more. In `solve` mode clearance SHALL NOT be kept. Clearance SHALL NOT be persisted or logged.

#### Scenario: Clearance replayed after a solve
- **GIVEN** the solver mode is `reuse` and a previous fetch was solved
- **WHEN** another page is fetched
- **THEN** the request goes directly to tabelog.com with the solver's cookies and User-Agent, and the solver is not contacted if the page returns status 200

#### Scenario: Clearance challenged
- **GIVEN** the solver mode is `reuse` and clearance is held
- **WHEN** a direct request with that clearance is challenged
- **THEN** the clearance is dropped, the page is fetched through the solver once, and any new clearance it returns is kept

#### Scenario: Clearance expired
- **GIVEN** the solver mode is `reuse` and the held clearance has passed its expiry
- **WHEN** a page is fetched
- **THEN** the direct request carries no solver cookies and uses the `umai-mcp` User-Agent

#### Scenario: Solve mode keeps nothing
- **GIVEN** the solver mode is `solve` and a previous fetch was solved
- **WHEN** another page is fetched
- **THEN** the direct request carries no solver cookies and uses the `umai-mcp` User-Agent

### Requirement: Fetch failures are reported as typed errors
The system SHALL report every failed fetch as one of a fixed set of error kinds: invalid path, challenge blocked, not found (404), upstream error (429 or 5xx, or another unexpected status), or network error (connection failure or timeout). Each error SHALL include the requested path.

#### Scenario: Not found
- **WHEN** tabelog.com answers with status 404
- **THEN** the fetch fails with a not-found error naming the path

#### Scenario: Server error
- **WHEN** tabelog.com answers with status 503
- **THEN** the fetch fails with an upstream error that includes the status code

#### Scenario: Timeout
- **WHEN** tabelog.com does not answer within the configured timeout
- **THEN** the fetch fails with a network error

### Requirement: Access works without an account
The system SHALL access tabelog.com anonymously, without login or user credentials.

#### Scenario: Anonymous request
- **WHEN** any page is fetched
- **THEN** the request carries no tabelog.com credentials, only cookies set by the site during the session or obtained by the solver

### Requirement: Startup warns when no solver is configured
When the server starts with solver mode `off`, it SHALL log one warning to stderr saying that searches needing a genre or a sort order will be served without them, and naming `UMAI_MCP_SOLVER_MODE`. It SHALL log no such warning in `solve` or `reuse` mode.

#### Scenario: Solver off at startup
- **GIVEN** the solver mode is `off`
- **WHEN** the server starts
- **THEN** exactly one warning about the missing solver is logged to stderr, naming `UMAI_MCP_SOLVER_MODE`

#### Scenario: Solver on at startup
- **GIVEN** the solver mode is `solve` and a solver URL is set
- **WHEN** the server starts
- **THEN** no warning about the missing solver is logged

### Requirement: Challenge-blocked errors carry their cause
A challenge-blocked error SHALL carry its cause: `solver_off` when no solver is configured, `solver_failed` when the solver errors, times out or gives an unreadable answer, and `still_challenged` when the solver returns another challenge. The cause SHALL NOT name a solver product.

#### Scenario: Cause without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a direct fetch is challenged
- **THEN** the fetch fails with a challenge-blocked error with cause `solver_off`

#### Scenario: Cause when the solver fails
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver errors or times out
- **THEN** the fetch fails with a challenge-blocked error with cause `solver_failed`

#### Scenario: Cause when the solver is still challenged
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver returns another challenge
- **THEN** the fetch fails with a challenge-blocked error with cause `still_challenged`

### Requirement: Location suggestions are fetched as JSON
The access layer SHALL fetch tabelog.com's location suggestions for a text (`/web-api/v1/search-suggestions/area`) and return them as data. It SHALL apply the same language, identification, pacing, caching, robots.txt and challenge detection as page fetches. A challenged or unreadable answer SHALL fail with the same typed errors.

#### Scenario: Suggestions for a station name
- **WHEN** the suggestions for `神谷町駅` are fetched
- **THEN** the result lists 神谷町駅 with its type `RailroadStation` and its id

#### Scenario: Nothing suggested
- **WHEN** the suggestions for `ほげほげ` are fetched
- **THEN** the result is an empty list, not an error

#### Scenario: Challenged suggestions
- **WHEN** the suggestion request is answered with a Cloudflare challenge
- **THEN** it fails with a challenge-blocked error

### Requirement: Search-form redirects are read without being followed
The access layer SHALL request the search form's address for a suggestion (`/rst/rstsearch/` with the suggestion's name, id and type) and return the location path of its redirect target, without its `rstLst/` segment and query, and without following it. It SHALL apply the same pacing, robots.txt and challenge detection as page fetches. An answer that is not a redirect to a tabelog.com path SHALL fail as an upstream error.

#### Scenario: Station redirect
- **WHEN** the redirect for 上野駅 (`RailroadStation` 1157) is read
- **THEN** the path returned is `/tokyo/A1311/A131101/R1157/`, and the target page is not requested

#### Scenario: Town redirect
- **WHEN** the redirect for 本町(東京都 中野区) (`Town` 36655) is read
- **THEN** the path returned is `/tokyo/C13114/C36655/`

#### Scenario: No redirect
- **WHEN** the search form answers with status 200 instead of a redirect
- **THEN** it fails with an upstream error

### Requirement: Location lists are fetched as JSON
The access layer SHALL fetch tabelog.com's location lists (`/web-api/v1/area1-list` by prefecture id, `/web-api/v1/area2-list` by area code, `/web-api/v1/station-list` by sub-area code) and return them as data. It SHALL apply the same language, identification, pacing, caching, robots.txt and challenge detection as page fetches, and fail with the same typed errors.

#### Scenario: Tokyo's areas
- **WHEN** the area list of prefecture id 13 is fetched
- **THEN** the result lists areas with their names and codes, including `A1311` 上野・浅草・日暮里

#### Scenario: A sub-area's stations
- **WHEN** the station list of `A131101` is fetched
- **THEN** the result lists stations with their names and numeric codes, including 上野駅 with code 1157

#### Scenario: Challenged list
- **WHEN** a location list request is answered with a Cloudflare challenge
- **THEN** it fails with a challenge-blocked error

### Requirement: Restaurant ids are resolved to page paths by redirect
The access layer SHALL resolve a restaurant id to its page path by requesting the detail address `/<prefecture>/rstdtl/<id>/` (any prefecture slug) without following the redirect, and returning the target's path (`/tokyo/A1303/A130302/13009310/`). It SHALL apply the same pacing, robots.txt and challenge detection as page fetches. An answer of 404 SHALL fail as a not-found error. An answer that is not a redirect to a tabelog.com path SHALL fail as an upstream error.

#### Scenario: Known id
- **WHEN** the detail address of restaurant `13009310` is requested
- **THEN** the path returned is `/tokyo/A1303/A130302/13009310/`, and the target page is not requested

#### Scenario: Unknown id
- **WHEN** the detail address of `99999999` is answered with 404
- **THEN** the lookup fails with a not-found error naming the path

#### Scenario: Challenged lookup
- **WHEN** the detail address is answered with a Cloudflare challenge
- **THEN** it fails with a challenge-blocked error, and is not retried through the solver
