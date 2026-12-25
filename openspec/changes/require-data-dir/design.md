# Design

## Context

The catalogue store opens in the data directory, or in memory when `data_dir` is `None` (`CatalogueStore.open`). Tests build servers and stores with no directory, and the container image sets `/data`. See proposal.md for why the directory becomes required.

## Goals / Non-Goals

**Goals:**
- A run without the setting stops with a message the user can act on.
- No behaviour change for the image, compose, or tests.

**Non-Goals:**
- A default directory, or choosing a platform's user data directory.
- Changing what the store holds.

## Decisions

### D1. The check is in the entry point

`main()` checks `settings.data_dir` before it builds the server. A value that is set but empty (or only spaces), such as `UMAI_MCP_DATA_DIR=` from a container or compose variable that expands to nothing, counts as not set: `Settings` turns it into `None`, since pydantic would otherwise read it as `Path('.')` and write the catalogue into the working directory, a place the user did not choose. `Settings.data_dir` stays optional in the model and `CatalogueStore.open(None)` stays, so tests that build a server or a store without a directory are unaffected, and nothing about a "required" field changes how `Settings` is constructed anywhere else. The alternative, a required field on `Settings`, would fail pydantic's validation at construction in every test, with an error that names the field and not the environment variable.

### D2. The message

The error is a `ConfigurationError`, as for an unwritable directory, saying that `UMAI_MCP_DATA_DIR` must be set to a directory where the server keeps what it learns across restarts (for the image, it is `/data`). The missing-setting error is raised in `main()` before the server is built or run, so on both transports it is reported as one line on stderr through the logger and a non-zero exit, with no traceback. The unwritable-directory error is raised later, in the server's lifespan, where the stdio transport lets it reach `main()` but uvicorn (streamable-http) prints its own traceback and exits; that stays as it is today, and is not part of this change. Nothing is written to stdout, which carries the JSON-RPC stream with the stdio transport.

### D3. Development

`mise run run` sets `UMAI_MCP_DATA_DIR` to a local directory (git-ignored), so running from a checkout needs no setup. The README's run examples show the setting.

## Risks / Trade-offs

- A run that worked without the setting now fails until it is set. Nothing is released, so no one is relying on it; the error says what to do.
- An MCP client's own command needs the setting in its `env`. The README examples cover this.
