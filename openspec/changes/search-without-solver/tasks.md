# Tasks

## 1. Top page fixture

- [ ] 1.1 With `scripts/capture_fixture.py` and the solver off, capture `/tokyo/A1303/A130302/R1528/` into the gitignored `tests/fixtures/raw/`. Add a synthesis mode to `scripts/synthesize_fixture.py` that keeps both `restaurant_list.SELECTORS` and the location page selectors on one page (design D7), and write `tests/fixtures/html/restaurant_top_page_station.html`. Verify:
  - `test_synthesize_fixture.py` covers the new mode;
  - the fixture contains no real names, ids or numbers;
  - `git status` shows nothing under `tests/fixtures/raw/`.
- [ ] 1.2 Add a syrupy snapshot test that runs `parse_restaurant_list` on the new fixture. Verify that the snapshot holds a total, 20 restaurants with ids, names and URLs, and the station in the breadcrumb location.

## 2. Access layer: challenge cause and solver capability

- [ ] 2.1 Add `cause: Literal["solver_off", "solver_failed", "still_challenged"]` to `ChallengeBlockedError`, and set it in `TabelogClient._fetch` and `_solve` (design D3). Keep the messages unchanged. Verify with `test_client.py` cases:
  - solver off gives `solver_off`;
  - solver unreachable, unreadable or failed gives `solver_failed`;
  - solver still challenged gives `still_challenged`.
- [ ] 2.2 Add `TabelogClient.can_solve`, true exactly when a solver is configured (design D1). Verify with `test_client.py` for modes `off`, `solve` and `reuse`.
- [ ] 2.3 Log `solver.off` once at warning level in the server lifespan when the solver mode is `off`, naming `UMAI_MCP_SOLVER_MODE` (design D6). Verify with `test_server.py`, capturing logs: one warning with mode `off`, none with `solve`. Also check that nothing is written to stdout.

## 3. Search: page choice and fallback

- [ ] 3.1 In `tabelog/search.py`, split path building into `top_page_path` and `list_page_path` (renamed from `build_search_path`), and add `needs_list_page` (design D1). Verify with `test_search.py`:
  - the top page path at all four depths (`/tokyo/`, `/tokyo/A1303/`, `/tokyo/A1303/A130302/`, `/tokyo/A1303/A130302/R1528/`), with no query string;
  - the existing list path scenarios, unchanged;
  - `validate_path` accepts every top page path.
- [ ] 3.2 Implement the plan in `run_search` (design D2):
  - top page when no list page is needed;
  - top page directly when one is needed and `can_solve` is false;
  - list page, then top page only on `ChallengeBlockedError`.

  Keep catalogue `check`, `confirm` and `evict` working on whichever page was fetched, and log `search.degraded` with the cause (design D6). Verify with `test_search.py`, using `httpx2.MockTransport`, for every scenario in `specs/restaurant-search/spec.md` under "Searches without genre or sort…", "Without a solver…", "A failed solve…" and "Degraded searches are logged…". Check request counts and paths: at most two requests, no `rstLst` request with the solver off, and no fallback on 404, 503 or a network error.
- [ ] 3.3 Update the existing search tests whose expected path changes from `…/rstLst/` to the top page: the prefecture-only, sub-area, station, city-area, catalogue unknown-location and top-page-confirmation scenarios. Give the genre and sort scenarios a configured solver (mock). Verify with `mise run test`.

## 4. Search outcome: status and criteria

- [ ] 4.1 Add `SearchStatus`, `SearchCriteria` and the `requested`/`applied` comparison to `models.py`, and to `SearchOutcome` as `status` and `criteria`. `status` is derived from the criteria (design D4). Verify with `test_models.py`: equal criteria give `complete`, different ones give `partial`, and the models are frozen.
- [ ] 4.2 Fill `criteria.applied` from the page actually fetched in `run_search`. Verify with `test_search.py`, using the "Complete search", "Partial search" and "Plain search" scenarios, including that `total` is the top page's total in the partial case.

## 5. Tool: error codes and description

- [ ] 5.1 In `tools/search.py`, map `TabelogError` subclasses to codes and provisional messages (design D5): `tabelog_unreachable`, `tabelog_unavailable`, `tabelog_blocked`, `location_not_found`, `invalid_query`. Raise `ToolError(f"{code}: {message}")`, and log `search.failed` with the code and the technical detail. Verify with `test_tools.py` (in-memory MCP client), covering every scenario under "Failed searches are reported with error codes". Each error text starts with its code and contains neither `Cloudflare`, `solver`, a status code nor a path. The invalid-genre call returns `invalid_query: …`.
- [ ] 5.2 Update the tool description: the reply always has `status` and `criteria`, and when `status` is `partial` the model should say which criteria were not applied. Verify with `test_tools.py`:
  - the listed tool's output schema contains `status` and `criteria`;
  - a call with the solver off and genre `yakitori` returns `status: "partial"`.

## 6. Docs and compose

- [ ] 6.1 Update the README (design D8):
  - in "Cloudflare challenges", what works without a solver (every location, default order; genre and sort give partial results) and how to enable one;
  - the `status`/`criteria` reply fields;
  - the error codes.

  Verify that the README mentions each point, with an example reply.
- [ ] 6.2 Add an opt-in `solver` profile to `compose.yaml`, with a FlareSolverr-compatible image pinned to an exact tag. The `umai-mcp` service reads `UMAI_MCP_SOLVER_MODE` and `UMAI_MCP_SOLVER_URL` from variables that default to off. Document `docker compose --profile solver up -d` in the README (design D8). Verify:
  - `mise run compose:config` passes, with and without the profile;
  - the plain `docker compose config` has no solver service.

## 7. Integration

- [ ] 7.1 Run `mise run check` and `openspec validate search-without-solver --strict`, and verify that both pass.
- [ ] 7.2 Add a live test, `tests/live/test_search_live.py` (`-m live`), that searches `tokyo` / 恵比寿駅 with the solver off. It expects `status: "complete"` with no genre, and `status: "partial"` with genre `yakitori`, each from one request. Verify by running `mise run test -m live` and recording the results in the PR description.
- [ ] 7.3 Run `mise run docker:build` and `mise run docker:smoke IMAGE=umai-mcp:dev`, and verify that both pass.

## Workflow follow-up

- Link the implementation PR to issue #33.
- Archive the change after review and merge.
