# Proposal

## Why

tabelog-mcp is a fresh project with no agreed language, frameworks, repository layout or code guidelines. Agents and contributors need a single, unambiguous and current baseline before any feature work starts, so that every later change builds on the same stack and the same quality gates (GitHub issue #1).

## What Changes

- Decide the language: **Python 3.15**. MCP adoption is split evenly between Python and TypeScript, and Python is the stronger fit for a project whose only interface to Tabelog is HTML parsing and Japanese text handling.
- Codify the current-generation stack with no legacy APIs from day one:
  - MCP SDK `mcp` 2.x using `MCPServer`. The v1 `FastMCP` import and the SSE transport are not used.
  - `httpx2` as the HTTP client, which is also what the SDK depends on.
  - `selectolax` (Lexbor backend) for HTML parsing.
  - `pydantic` v2 for models and `pydantic-settings` for configuration.
  - `uv` with the `uv_build` backend for packaging and locking.
- Agree a `src/` repository layout that keeps the Tabelog scraping and parsing layer separate from the MCP tool layer.
- Install toolchain runtimes and CLIs with mise. Python libraries and dev tools are managed by uv in `pyproject.toml` and `uv.lock`, following Python best practice.
- Codify and enforce code quality at repo level:
  - ruff for lint and format, pyright in strict mode, pytest with a coverage threshold, and syrupy snapshots over saved HTML fixtures.
  - mise tasks as the single entry point, a git pre-commit hook, and a GitHub Actions CI gate.
- Add a multi-stage Docker build: uv in the builder stage, a slim Python 3.15 runtime, and a non-root user. It supports both stdio and Streamable HTTP transports.
- Write the decisions down where agents read them: `AGENTS.md` (plus a `CLAUDE.md` pointer), the `context` field of `openspec/config.yaml`, and the README.
- Add automated dependency updates (Dependabot), so the stack stays current after day one.
- Add a minimal server entry point with no tools, so that the Docker image, CI and the test harness can all be exercised. No Tabelog features are implemented. That is explicitly out of scope.

## Capabilities

### New Capabilities

None. This change sets up tooling, project structure and documentation only. It introduces no user-facing or system behaviour that a spec would describe, so the change sets `skip_specs: true`. The first feature change will introduce the first capability (for example `restaurant-search`).

### Modified Capabilities

None. `openspec/specs/` is empty.

## Impact

- **New files:**
  - `pyproject.toml`, `uv.lock` and `.python-version`
  - `src/tabelog_mcp/` skeleton, `tests/`
  - `Dockerfile`, `.dockerignore`
  - `.github/workflows/ci.yml`, `.github/dependabot.yml`
  - `AGENTS.md`, `CLAUDE.md`
- **Modified files:**
  - `mise.toml`: adds Python and uv, pins exact versions, and defines tasks.
  - `openspec/config.yaml`: adds project context.
  - `README.md`: adds a development and run section.
  - `.gitignore`: small additions.
- **Dependencies:** runtime dependencies are `mcp`, `httpx2`, `selectolax`, `pydantic-settings` and `structlog`. Dev dependencies are `ruff`, `pyright`, `pytest`, `pytest-cov` and `syrupy`.
- **Process:** every future change must pass `mise run check` locally and in CI before merge.
- **Out of scope:** any Tabelog tool or feature, scraping logic, and deployment or hosting.
