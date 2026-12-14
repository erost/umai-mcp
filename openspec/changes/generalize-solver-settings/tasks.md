# Tasks

## 1. Settings

- [x] 1.1 In `src/umai_mcp/config.py`, rename `flaresolverr_mode`, `flaresolverr_url` and `flaresolverr_timeout` to `solver_mode`, `solver_url` and `solver_timeout` (design D1). Reword their docstrings (including the example URL `http://flaresolverr:8191`) and the consistency validator's messages to say "solver" (design D3). Update every reader in `tabelog/client.py`. Update `tests/unit/test_config.py` and `tests/unit/test_client.py` (setting names, the `make_client` keyword arguments, and an example solver URL such as `http://solver:8191`). Verify that `tests/unit/test_config.py` reads `UMAI_MCP_SOLVER_MODE`, `_URL` and `_TIMEOUT` and rejects the inconsistent mode/URL pairs with messages naming `solver_mode` and `solver_url`, and that `mise run typecheck` passes.

## 2. User-facing text

- [x] 2.1 In `tabelog/client.py`, change the challenge-blocked and solver-failure messages to the design D3 wording. Reword the module docstring and the `SOLVER_TIMEOUT_MARGIN` docstring to say "solver". Keep one reference to FlareSolverr's `POST /v1` `request.get` API in the `_solve` docstring (design D2). Reword the `fetched_via` docstring in `tabelog/models.py`. Verify that the `tests/unit/test_client.py` assertions on these messages pass with the new wording, including that the no-solver error names `UMAI_MCP_SOLVER_MODE` and that the solver-failure test no longer expects `FlareSolverr` in the message.
- [x] 2.2 Verify that `grep -rni flaresolverr src/` returns only the `_solve` protocol reference, and that `grep -rni flaresolverr tests/unit` returns only the assertions that messages do not name the product.
- [x] 2.3 Rename the variables in `tests/live/test_access.py` and `tests/live/test_search_live.py`: the docstrings, the `UMAI_MCP_SOLVER_` environment filter and `settings.solver_mode`. Verify with `mise run typecheck`, and with `mise run test -m live` when a solver is available.

## 3. Documentation

- [x] 3.1 In `README.md`, rename the three variables in the configuration table and the capture command. Move the "FlareSolverr-compatible solver" wording from the `_MODE` row to the `_URL` row, so it appears only there. Verify that `grep -n FLARESOLVERR README.md AGENTS.md` returns nothing.

## 4. Integration

- [x] 4.1 Run `mise run check` (lint, strict typecheck, tests with the coverage gate) and verify that it passes.

## Workflow follow-up

- Archive the change once its implementation PR is merged.
