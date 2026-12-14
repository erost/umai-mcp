# Design

## Context

This change depends on `rename-project-to-umai` (#22). The paths and names below are from before
that rename. Apply this change after #22 is merged: by then the package is `umai_mcp`.

The solver was introduced by `add-tabelog-access` (design D3–D8). Internally the code already
says "solver" (`SolverMode`, `_solver`, the `tabelog.solver` log event, `fetched_via="solver"`).
Only the settings fields (`flaresolverr_mode`, `_url`, `_timeout`), their validation messages,
four error strings in `client.py`, a few docstrings and the live tests use the product name. No
version has been tagged or published.

## Goals / Non-Goals

**Goals:**
- Name the settings and every user-facing string after the role ("solver"), not a product.

**Non-Goals:**
- Changing the solver protocol, the modes or their behaviour.
- Supporting a second solver API.
- Renaming the settings prefix or the project: `rename-project-to-umai` (#22) does that and lands
  first, so this change starts from `UMAI_MCP_FLARESOLVERR_*` and the `umai_mcp` package.

## Decisions

### D1. Plain rename, no aliases for the old names

The fields become `solver_mode`, `solver_url` and `solver_timeout`. pydantic-settings derives the
`UMAI_MCP_SOLVER_*` variables from them.

*Alternatives:*
- Accept both names (`validation_alias=AliasChoices(...)`). This keeps the product name in the
  code indefinitely and carries a deprecation path, for users who don't exist yet.
- Fail at startup when a `TABELOG_MCP_FLARESOLVERR_*` variable is set. This helps only someone
  upgrading an existing deployment. There is none, since nothing is released.

Rejected: there is no release, so there is nothing to stay compatible with.

### D2. The protocol keeps its name where it is a protocol

The spec says "FlareSolverr-compatible solver", and the code docstring for `_solve` names
FlareSolverr's `POST /v1` `request.get` API. That is the interface a solver must implement, so a
maintainer needs the reference. User-facing text, meaning errors, logs and the README, says
"solver".

*Alternative:* remove the name everywhere. Then nothing tells the reader which API a solver must
speak.

### D3. Error wording

- With no solver configured: `… (set UMAI_MCP_SOLVER_MODE to retry through a solver)`.
- When the solver fails: `…; the solver failed (…)`, `…; the solver answered HTTP …` and
  `…; the solver did not get past it`.
- Configuration errors use the setting names, e.g. `solver_mode='solve' requires solver_url`.

## Risks / Trade-offs

- [A local `.env` or MCP client config still sets the old variables] → The solver is silently
  off and challenged fetches fail. The error then names `UMAI_MCP_SOLVER_MODE`, so the fix is
  one rename. Only the maintainer's own setups are affected.
- [The live tests' environment filter matches the old prefix] → It is updated in the same
  change (task 2.3).
