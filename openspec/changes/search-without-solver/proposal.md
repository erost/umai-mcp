# Proposal

## Why

With the default `UMAI_MCP_SOLVER_MODE=off`, `search_restaurants` returns no restaurants at all. Every restaurant list page (`…/rstLst/…`) is answered with a Cloudflare challenge, whatever the location depth, genre, sort or filter. So a user who installs the server as documented gets a "blocked" error on their first search, and only `find_locations` works. A configured solver that fails ends the same way. Issue #33 asks that a default install can search, and that a search degrades smoothly instead of failing when its criteria can't all be applied.

A location's top page (`/tokyo/`, `/tokyo/A1303/`, `/tokyo/A1303/A130302/`, `/tokyo/A1303/A130302/R1528/`) loads without a challenge at every depth. It lists the location's restaurants: the first 20 in the default order, with the location's full total. The existing list parser reads it. Challenge matrix checked on 2026-12-16 (script in the issue comment): every `rstLst` page was challenged (24 of 24) and every top page loaded (12 of 12).

## What Changes

- **Top page for plain searches**: a search with no genre and the standard sort fetches the location's top page instead of `rstLst/`, at every depth. It needs no solver.
- **Fallback when criteria can't be applied**: a search with a genre or a non-standard sort still needs a list page.
  - With the solver off, it goes straight to the top page, and no list page is requested.
  - With a solver configured, the list page is tried through the solver as today. When that fails with a challenge, the top page is fetched instead, as a second request.
  - Not-found, upstream and network errors are not covered by the fallback: they stay errors.
- **Partial results are explicit**: every `search_restaurants` reply gains `status` (`"complete"` or `"partial"`) and `criteria`, holding `requested` and `applied` (`genre`, `sort`). The reply carries no explanatory note and doesn't mention the cause. `total` counts what was applied.
- **Error codes**: a search that fails altogether returns an MCP error result. Its text starts with a stable code (`tabelog_unreachable`, `tabelog_unavailable`, `tabelog_blocked`, `location_not_found`, `invalid_query`) followed by a few plain words. It doesn't mention Cloudflare, the solver, HTTP statuses or paths.
- **Operator visibility**: every degraded search logs a warning with its cause (`solver_off`, `solver_failed`, `still_challenged`). The server logs one warning at startup when the solver is off.
- **Docs**:
  - The README says what works without a solver and how to run one.
  - `compose.yaml` gets an opt-in `solver` profile that starts a solver next to the server.
- **Behaviour changes for existing clients**:
  - A plain search now requests `/<location>/`, not `/<location>/rstLst/`.
  - Tool error texts change to the coded form.
  - The reply has two new fields. No field is removed.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `restaurant-search`:
  - which page a search fetches (top page or list page);
  - the fallback and the at-most-two-requests rule;
  - `status` and `criteria` in the outcome;
  - confirmation from the top page;
  - coded tool errors;
  - list path scenarios made explicit about needing a solver.
- `tabelog-access`:
  - a challenge-blocked error carries its cause;
  - startup warns when no solver is configured.

## Impact

- Code:
  - `tabelog/search.py`: page choice, fallback and outcome fields.
  - `tabelog/models.py`: a `SearchCriteria` model and a `SearchStatus` enum.
  - `tabelog/errors.py`: a challenge cause on `ChallengeBlockedError`.
  - `tabelog/client.py`: exposes whether a solver is configured.
  - `tools/search.py`: error codes and logging of the details.
  - `server.py`: the startup warning.
- Fixtures: a synthetic station top page that keeps both the restaurant list markup and the location markup, with a snapshot test. No real tabelog.com page is committed.
- Docs and container:
  - README sections for the solver and the reply.
  - A `solver` profile in `compose.yaml`, validated by `mise run compose:config`.
- Tests: unit tests for each scenario. The live search test gains a top-page search that runs with the solver off.
- Dependencies: no new Python dependency. The compose profile references a third-party solver image, pinned to an exact tag.
- Requests to tabelog.com:
  - Plain searches stay at one request, now to a page that is never challenged today.
  - Searches that need a list page stay at one request when the solver is off or works.
  - They take two when the solver fails.
