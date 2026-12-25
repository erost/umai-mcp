# Proposal

## Why

Issue #76. `UMAI_MCP_DATA_DIR` is optional: unset, the location catalogue lives in memory and everything the server learns about areas, sub-areas and stations is lost at each restart, which then costs requests to tabelog.com again. Only the container image sets it (`/data`, with a volume in `compose.yaml`), so a server run from source or by an MCP client's own command runs without storage and nothing says so.

The genre tree proposed in #74 is a crawl of 139 requests, kept for months. In memory it would be thrown away at every start. That change needs a data directory, and two modes (one that keeps what is learnt, one that doesn't) mean two behaviours to test and document.

## What Changes

- **The data directory is required.** Without `UMAI_MCP_DATA_DIR` the server stops at startup with a configuration error that names the setting and what it is for. There is no default directory: the data never ends up in a place the user did not choose (maintainer, 2026-12-25).
- An empty value counts as not set, so it can't turn into the working directory.
- An unwritable directory keeps stopping startup with the existing error, as it is reported today.
- The container image and `compose.yaml` already set it; nothing changes for them.
- The README shows the setting as required, with examples for running from source and for an MCP client's own command.
- `mise run run` gets a local data directory so development needs no setup.
- Not breaking: nothing has been released.
- **Not in this change**: what is stored in the directory (#74), or a default location.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `location-catalogue`: the requirement that the catalogue survives restarts "when a data directory is set" becomes one that requires the directory.

## Impact

- `__main__.py` (the check), `config.py` (the setting's description), README, `mise.toml`, `AGENTS.md` if it mentions the optional mode.
- Tests build the server with in-memory storage directly, as before; the check is in the entry point, so they are unaffected.
- #74 (genre tree) is blocked by this change: it must be implemented and merged first.
