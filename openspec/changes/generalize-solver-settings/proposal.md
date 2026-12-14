# Proposal

## Why

The settings, error messages and logs name one specific challenge-bypass tool
(`TABELOG_MCP_FLARESOLVERR_*`, "retry through FlareSolverr"). The project's own documentation
avoids promoting it (#17), yet every challenged fetch with no solver configured still tells the
user to set up FlareSolverr. The server only needs a service that speaks FlareSolverr's
request API, not that product, so its interface should say "solver".

## What Changes

- **BREAKING** The settings `TABELOG_MCP_FLARESOLVERR_MODE`, `_URL` and `_TIMEOUT` become
  `UMAI_MCP_SOLVER_MODE`, `_URL` and `_TIMEOUT`. The `UMAI_MCP_` prefix comes from the project
  rename (#22), which lands first; at that point these settings are `UMAI_MCP_FLARESOLVERR_*`.
  Same values, defaults and validation. No aliases are kept for the old names: no version has
  been released.
- User-facing text no longer names a specific solver. That covers the challenge-blocked error
  (which now points at `UMAI_MCP_SOLVER_MODE`), the configuration errors and the solver failure
  messages.
- The solver protocol is unchanged: `POST /v1` with the `request.get` command, as defined by
  FlareSolverr. Any service that implements it works. The spec and design still name that API as
  the protocol.
- The README configuration table, live tests and capture instructions use the new names.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `tabelog-access`: the solver requirement names the settings that configure it and says that
  user-facing messages refer to "the solver" generically.

## Impact

- `src/tabelog_mcp/config.py`: rename the three settings and their validation messages.
- `src/tabelog_mcp/tabelog/client.py`: error and failure messages, docstrings.
- `src/tabelog_mcp/tabelog/models.py`: the `fetched_via` docstring.
- `tests/unit/test_config.py`, `tests/unit/test_client.py`, `tests/live/*`: the new names.
- `README.md`: the configuration table and the capture command.
- Anyone already running with the old variables has the solver turned off silently until they
  rename them. Only the maintainer is affected, since nothing has been released.
- No dependency, transport or tool change.
