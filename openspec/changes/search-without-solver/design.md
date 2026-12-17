# Design

## Context

See proposal.md (Why) for motivation. The required behaviour is in `specs/restaurant-search/spec.md` and `specs/tabelog-access/spec.md`.

Current state:
- `tabelog/search.py`:
  - `build_search_path(query)` always builds `/<location>/rstLst/[<genre>/][?<sort params>]`.
  - `search_restaurants` fetches that path once and runs `parse_restaurant_list`.
  - `run_search` wraps it with the catalogue: name resolution, `check`, `confirm` and `evict`. It returns a `SearchOutcome` with `path`, `location`, `location_name`, `other_matches`, `total` and `restaurants`.
- `TabelogClient._fetch` raises `ChallengeBlockedError` when there is no solver. `_solve` raises it on every solver failure: unreachable, unreadable answer, failure status, or still challenged. Only the message text tells these apart.
- `tools/search.py` turns every `TabelogError` into `ToolError(str(error))`. The MCP SDK returns that as a `CallToolResult` with `is_error=True` and the text as content (`mcp/server/mcpserver/server.py`). MCP has no other error or partial-result signal. Over streamable-http, every tool call is HTTP 200.

Findings checked 2026-12-16 (issue #33 comment, script `matrix33.py`), with the solver off:
- **Top pages:** every top page loads without a challenge (12 of 12), at prefecture, area, sub-area and station depth. `parse_restaurant_list` reads their restaurant list, and the total is the location's full count.
- **List pages:** every `rstLst` page is challenged (24 of 24): plain, sorted, genre, `cond…` filter and `LstRange`.
- **Genre:** there is no genre on top pages. `/<location>/yakitori/` is a 404 at every depth.
- **Sort:** top pages ignore sort parameters, except at station depth. The site never links to that, so this design does not rely on it.

## Goals / Non-Goals

**Goals:**
- A default install returns restaurants for any location tabelog.com knows.
- A search never fails only because its genre or sort can't be applied.
- The model calling the tool can tell a partial result from a complete one without comparing fields itself.
- The operator can see why searches degrade, and the user never sees internals.

**Non-Goals:**
- Getting past challenges any other way than the existing solver, or making the solver faster.
- Sorting the top page at station depth.
- Filters (`cond…`, `LstRange`), which the tool doesn't support.
- Learning child locations from the top page a search fetched. The catalogue already learns from location pages it browses. Feeding it search pages too can come later.
- Coded errors for `find_locations`. That tool keeps its current errors.

## Decisions

### D1. The query decides the page; the client decides whether a list page is reachable

`search.py` gets two path builders:
- `top_page_path(query)`: the location segments only, e.g. `/tokyo/A1303/`.
- `list_page_path(query)`: the existing `build_search_path`, renamed.

`needs_list_page(query)` is true when the query has a genre or a sort other than `standard`.

`TabelogClient` exposes `can_solve: bool`, true when a solver is configured. `search.py` reads it to skip a list page that is certain to fail. Knowledge of the solver stays in the client, and the search layer only asks a yes/no question. `search.py` still builds every path, and the client still fetches every page.

*Alternative:* always try the list page and fall back on the challenge. Rejected: with the solver off that wastes one paced request (about 3 s) on every genre search. It also sends tabelog.com a request we know will be challenged, a pattern that looks like a bot.

### D2. Fallback only on `ChallengeBlockedError`

`run_search` follows this plan:

| Query needs a list page? | `client.can_solve` | Requests | Status |
|---|---|---|---|
| no | any | top page | complete |
| yes | false | top page | partial (cause `solver_off`) |
| yes | true | list page, which succeeds | complete |
| yes | true | list page `ChallengeBlockedError`, then top page | partial (cause from the error) |

Other errors from the list page (`NotFoundError`, `UpstreamError`, `NetworkError`, `ParseError`) propagate unchanged. The top page would fail the same way, and a not-found must still evict the location from the catalogue. If the top page itself is challenged, its `ChallengeBlockedError` propagates: there is nothing left to fall back to. That bounds a search to two requests.

The page cache helps here: a name lookup that just browsed the same location page makes the top-page search free.

### D3. `ChallengeBlockedError.cause`

`ChallengeBlockedError` gains a `cause` attribute, typed as `Literal["solver_off", "solver_failed", "still_challenged"]`:
- `_fetch` sets `solver_off`.
- `_solve` sets `still_challenged` when the solver returns another challenge.
- `_solve` sets `solver_failed` in every other failure: unreachable, unreadable answer, or failure status.

The message text stays as today. It is the access layer's internal message, which still names `UMAI_MCP_SOLVER_MODE` for logs and direct callers. The cause gives `run_search` a typed value to log, without parsing strings.

### D4. Outcome: `status` and `criteria`

`models.py` gains:
- `SearchStatus`, a `StrEnum` with `COMPLETE = "complete"` and `PARTIAL = "partial"`.
- `SearchCriteria(genre: Genre | None, sort: Sort)`, frozen.
- `SearchOutcome` gains `status: SearchStatus` and `criteria: CriteriaComparison`. The comparison holds `requested: SearchCriteria` and `applied: SearchCriteria`.

The applied criteria come from the page actually fetched: the query's genre and sort for a list page, `(None, STANDARD)` for a top page. `status` is computed as `applied == requested`, so it can never contradict the criteria.

The fields are always present, which gives one fixed output schema for MCP structured output. There is no `error` status, because a failed search never returns this shape. `path` keeps naming the page fetched. `total` is the fetched page's total, which counts the applied criteria.

*Alternatives:*
- **Flat `requested`/`applied` at top level:** rejected by the user, because grouping is clearer.
- **A `not_applied` list:** rejected because the model would have to work out the difference itself.
- **An explanatory note:** rejected because MCP is an API, and the model words the answer.

### D5. Error codes in the tool adapter

`tools/search.py` maps errors to codes in one table:

| Error | Code | Message (provisional wording) |
|---|---|---|
| `NetworkError` | `tabelog_unreachable` | Tabelog can't be reached right now. |
| `UpstreamError`, `ParseError` | `tabelog_unavailable` | Tabelog isn't answering properly right now. |
| `ChallengeBlockedError` | `tabelog_blocked` | Tabelog isn't letting searches through right now. |
| `NotFoundError` | `location_not_found` | No such place on Tabelog. (For a name, the message names it and says whether the lookup was incomplete.) |
| `InvalidQueryError`, `InvalidPathError` | `invalid_query` | The reason from validation, which describes the user's input and is not internal. |

The tool returns `CallToolResult(is_error=True)` with the text `f"{code}: {message}"`, and declares `Annotated[CallToolResult, SearchOutcome]` so the output schema stays `SearchOutcome`. It doesn't raise `ToolError`: the SDK (`Tool.run`) re-raises every `ToolError` as `Error executing tool search_restaurants: …`, so the text would not start with its code. Before returning, it logs `search.failed` at warning level with the code, the error class and `str(error)`, which includes the path and the technical detail.

The SDK also validates arguments against the input schema before the tool runs, and answers a value outside an enum with its own text. So `prefecture`, `genre` and `sort` are typed `str` in the tool and publish their enum with pydantic's `WithJsonSchema`. The schema the model sees is unchanged, and the tool validates the values itself with `parse_query`, which gives an unknown genre `invalid_query`. The mapping lives in `tools/`, because codes are part of the MCP contract. `tabelog/` stays free of MCP concerns, keeping dependencies pointing `tools → tabelog`.

`invalid_query` is added to the four codes in the issue, because the existing "Tool error" scenario needs a code too. An `InvalidPathError` can't come from a validated query, so it is mapped defensively.

### D6. Logging the degradation and the startup warning

- **Degraded search:** `run_search` logs `search.degraded` at warning level, with the requested criteria, the top page path and the cause.
- **Startup:** the server lifespan in `server.py` logs `solver.off` at warning level once, when `settings.solver_mode == "off"`. It names `UMAI_MCP_SOLVER_MODE` and says genre and sort searches will be served without them.

Both go through structlog to stderr, never to stdout.

### D7. A synthetic fixture for the top page

The location fixtures (`location_*.html`) keep only what the location parser reads. A search parses the top page with the restaurant list parser. So a new fixture, `restaurant_top_page_station.html`, keeps both selector sets: `restaurant_list.SELECTORS` and the location page selectors. Names, ids and numbers are generated as usual.
- `scripts/synthesize_fixture.py` gets an option, or a page kind, that applies both synthesis steps to one page.
- A syrupy snapshot test pins the parsed result.

The capture is made with `scripts/capture_fixture.py` with the solver off, which works because top pages aren't challenged.

### D8. README and a compose `solver` profile

- **README:**
  - The "Cloudflare challenges" section gets a table of what works without a solver: every location in the default order, and partial results for genre or sort.
  - It says how to enable a solver.
  - It documents `status` and `criteria` and the error codes.
- **`compose.yaml`:** gets a `solver` service under `profiles: ["solver"]`.
  - It uses a FlareSolverr-compatible image pinned to an exact tag, never `latest`.
  - It joins the default network.
  - `docker compose --profile solver up -d` plus `UMAI_MCP_SOLVER_MODE=solve` and `UMAI_MCP_SOLVER_URL=http://solver:8191` gives "with a solver" in one command. The compose file sets those on the `umai-mcp` service from variables that default to off, so the plain `docker compose up -d` stays solver-less.

Naming a product in docs and compose is fine. Only messages and logs must not name one (existing requirement).

## Risks / Trade-offs

- **[Top pages get challenged one day]** The fallback would then fail with `tabelog_blocked`. → This is the same as today's behaviour, but with a clear code. The live test (task 7.2) checks a top page with the solver off, so the change is noticed.
- **[The top page markup drifts from list pages]** → It has its own fixture and snapshot. The parser fails with a parse error (`tabelog_unavailable`) rather than returning empty results.
- **[A partial result is presented as matching]** → `status` and `criteria` are always present. The tool description tells the model to check `status` and to say when the genre or sort wasn't applied.
- **[Two requests are slower when the solver fails]** The solve time, up to `UMAI_MCP_SOLVER_TIMEOUT`, plus about 3 s. → This only happens when a configured solver fails, and the alternative is no result at all.
- **[Existing clients parse the old error text or the `rstLst` path]** → The server is pre-1.0 with a single user, and the release notes mention it.

## Migration Plan

No data migration is needed: the catalogue schema is unchanged. Rollback is the previous image. The compose profile is opt-in, so existing `docker compose up -d` setups behave the same apart from the new search behaviour.

## Open Questions

- **The exact solver image tag for the compose profile:** pick the current release at implementation time, and note it in the README.
- **Final wording of the error messages:** provisional by decision. It can be refined without changing the codes or the specs.
