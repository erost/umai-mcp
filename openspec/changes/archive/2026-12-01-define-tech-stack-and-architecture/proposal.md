# Proposal

## Why

tabelog-mcp is a fresh project with no agreed language, frameworks, repository layout, code guidelines or delivery pipeline. Agents and contributors need a single, unambiguous and current baseline before any feature work starts, so that every later change builds on the same stack, the same quality gates and the same release path (GitHub issue #1).

## What Changes

- Decide the language: **Python 3.15**. MCP adoption is split evenly between Python and TypeScript, and Python is the stronger fit for a project whose only interface to Tabelog is HTML parsing and Japanese text handling.
- Codify the current-generation stack with no legacy APIs from day one:
  - MCP SDK `mcp` 2.x using `MCPServer`. The v1 `FastMCP` import and the SSE transport are not used.
  - `httpx2` as the HTTP client, which is also what the SDK depends on.
  - `selectolax` (Lexbor backend) for HTML parsing.
  - `pydantic` v2 for models and `pydantic-settings` for configuration.
  - `uv` with the `uv_build` backend for packaging and locking.
- Agree a `src/` repository layout that keeps the Tabelog scraping and parsing layer separate from the MCP tool layer.
- Install toolchain runtimes and CLIs (Python, uv, Node, OpenSpec, gh) with mise, pinned to exact versions, never `latest`. mise is the only source of the Python version. Python libraries and dev tools are managed by uv in `pyproject.toml` and `uv.lock`, following Python best practice.
- Codify and enforce code quality at repo level:
  - ruff for lint and format, pyright in strict mode, pytest with a coverage threshold, and syrupy snapshots over saved HTML fixtures.
  - mise tasks as the single entry point, used identically by developers, the git pre-commit hook and CI.
- Add a multi-stage Docker build: uv in the builder stage, a pinned slim Python 3.15.2 runtime, and a non-root user. It supports both stdio and Streamable HTTP transports.
- Add CI/CD on GitHub Actions, where every workflow step that does project work calls a mise task:
  - **Pull requests and `main`:** lint, typecheck, test, build the image and smoke-test it. Nothing is published.
  - **Version tags (`vX.Y.Z`) only:** re-run the checks, verify the tag matches the project version, then publish a multi-arch image to GHCR.
- Write the decisions down where agents read them: `AGENTS.md` (plus a `CLAUDE.md` pointer), the `context` field of `openspec/config.yaml`, and the README.
- Add automated dependency updates (Dependabot), so the stack stays current after day one.
- Add a minimal server entry point with no tools, so that the Docker image, CI and the test harness can all be exercised. No Tabelog features are implemented. That is explicitly out of scope.

## Capabilities

### New Capabilities

None. This change sets up tooling, project structure, delivery pipeline and documentation only. It introduces no user-facing or system behaviour that a spec would describe, so the change sets `skip_specs: true`. The first feature change will introduce the first capability (for example `restaurant-search`).

### Modified Capabilities

None. `openspec/specs/` is empty.

## Impact

- **New files:**
  - `pyproject.toml` and `uv.lock`
  - `src/tabelog_mcp/` skeleton, `tests/`
  - `Dockerfile`, `.dockerignore`
  - `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/dependabot.yml`
  - `AGENTS.md`, `CLAUDE.md`
- **Modified files:**
  - `mise.toml`: adds Python, uv and gh, pins every tool to an exact version, and defines the tasks.
  - `openspec/config.yaml`: adds project context.
  - `README.md`: adds development, run and release sections.
  - `.gitignore`: small additions.
- **Dependencies:**
  - Runtime: `mcp`, `httpx2`, `selectolax`, `pydantic`, `pydantic-settings` and `structlog`.
  - Dev: `ruff`, `pyright`, `pytest`, `pytest-cov` and `syrupy`.
- **Registry:** container images are published to `ghcr.io/erost/tabelog-mcp`, from version tags only.
- **Process:**
  - Every pull request must pass CI before merge.
  - A release is cut by bumping the version in `pyproject.toml`, merging, and pushing a matching `vX.Y.Z` tag.
- **Out of scope:**
  - Any Tabelog tool or feature, and scraping logic.
  - Running or hosting the published image anywhere.
