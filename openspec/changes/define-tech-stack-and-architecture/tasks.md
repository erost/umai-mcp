# Tasks

## 1. Toolchain (mise)

- [ ] 1.1 Pin exact tool versions in `mise.toml`: `python = "3.15.2"`, `uv = "0.13.9"`, `gh`, keep `node`, and replace OpenSpec `latest` with its current exact version (design D6). Verify that `mise install` succeeds and that `python --version` and `uv --version` report the pinned versions.
- [ ] 1.2 Add `.python-version` (`3.15`) and extend `.gitignore` for `.venv/`, `.ruff_cache/` and `.pyright/` if they're missing. Verify with `git status` after `uv sync` that no generated files show up.

## 2. Python project and dependencies (uv)

- [ ] 2.1 Create `pyproject.toml`:
  - `requires-python = ">=3.15"` and the `uv_build` build backend.
  - Runtime dependencies `mcp>=2.3`, `httpx2>=2.16`, `selectolax>=1.0`, `pydantic-settings>=2.16` and `structlog>=26.1`.
  - A `dev` dependency group with `ruff`, `pyright`, `pytest>=9.2`, `pytest-cov` and `syrupy>=7`.
  - A `tabelog-mcp` console script.

  Verify that `uv lock` creates `uv.lock` and `uv sync --locked` succeeds.
- [ ] 2.2 Configure ruff in `pyproject.toml` (design D8):
  - `target-version = "py315"`, or the D8 fallback if it isn't accepted.
  - `select = ["ALL"]` with a commented ignore list and per-file relaxations for `tests/`.
  - `flake8-tidy-imports` banned-api for `mcp.server.fastmcp`, `mcp.server.sse`, `requests`, `httpx`, `aiohttp`, `urllib.request` and `bs4`.

  Verify that `uv run ruff check` flags a scratch file importing `httpx`, then delete that file.
- [ ] 2.3 Configure pyright in strict mode for Python 3.15, covering `src` and `tests` and requiring rule codes on ignore comments. Configure pytest: test paths, strict markers, a `live` marker deselected by default, and the anyio plugin. Configure coverage: `fail_under = 90`, omitting `__main__.py`. Verify that `uv run pyright` and `uv run pytest` both run, an empty suite being acceptable at this point.

## 3. Application skeleton

- [ ] 3.1 Create the layered package layout from design D5: `src/tabelog_mcp/{__init__,__main__,config,logging,server}.py`, `tools/__init__.py`, `tabelog/{__init__,client,models}.py`, `tabelog/parsers/__init__.py`, and `tests/{unit,fixtures/html,live}/`. Verify that `uv run python -c "import tabelog_mcp"` succeeds.
- [ ] 3.2 Implement `config.py` with a pydantic-settings `Settings` class, using the `TABELOG_MCP_` env prefix. Fields: `transport` (`stdio` or `streamable-http`), `host`, `port`, `allowed_hosts`, `log_level` and `log_format`. Add unit tests covering the defaults, env overrides and rejection of invalid transports. Verify with `mise run test`.
- [ ] 3.3 Implement `logging.py` with structlog writing to stderr only: JSON when not on a TTY, console output on a TTY (design D10). Add a unit test asserting that nothing is written to stdout. Verify with `mise run test`.
- [ ] 3.4 Implement `server.py` to build an `MCPServer` named `tabelog-mcp` with no tools. Implement `__main__.py` to run the server with the configured transport, passing explicit `TransportSecuritySettings` for Streamable HTTP (design D9). Add a unit test that connects to the server in memory using the SDK's client session, and asserts that initialization succeeds and the tool list is empty. Verify with `mise run test`, with coverage at or above 90%.
- [ ] 3.5 Add a `tabelog/text.py` NFKC normalisation helper and leave `client.py` as a stub with a documented `httpx2.AsyncClient` factory (base URL, timeouts, User-Agent). Unit-test the helper with full-width and half-width Japanese and ASCII samples, and test the client factory using `httpx2.MockTransport`. Verify with `mise run test`.

## 4. Quality gates and enforcement

- [ ] 4.1 Define the mise tasks in `mise.toml`: `setup`, `fmt`, `lint`, `typecheck`, `test`, `check`, `docker:build` and `run` (design D7). Verify that `mise run check` passes on a clean checkout.
- [ ] 4.2 Wire the git pre-commit hook using `mise generate git-pre-commit --task lint`, installed by `mise run setup`. Verify that committing a badly formatted file is rejected.
- [ ] 4.3 Add `.github/workflows/ci.yml` using `jdx/mise-action`, running `mise run check` and `mise run docker:build` on pull requests and pushes to `main`. Pin the actions to full commit SHAs. Verify that the workflow passes on the change's pull request.
- [ ] 4.4 Add `.github/dependabot.yml` with weekly, grouped updates for the `uv`, `docker` and `github-actions` ecosystems (design D12). Verify that GitHub shows Dependabot as configured, under Insights → Dependency graph → Dependabot, after merge.

## 5. Container

- [ ] 5.1 Write a multi-stage `Dockerfile` and a `.dockerignore`:
  - Builder: uv copied from `ghcr.io/astral-sh/uv:0.13.9`, running `uv sync --locked --no-dev --compile-bytecode`, with a cached dependency layer.
  - Runtime: `python:3.15-slim` as a non-root user, defaulting to Streamable HTTP on port 8000 (design D9).

  Verify that `mise run docker:build` succeeds and that the image runs as a non-root user.
- [ ] 5.2 Smoke-test both transports against the built image. For Streamable HTTP, run the container and send an MCP `initialize` request to `/mcp`. For stdio, use `docker run -i -e TABELOG_MCP_TRANSPORT=stdio` and pipe an `initialize` JSON-RPC message. Verify that both return a valid initialize result, and add the commands as a `mise run docker:smoke` task.

## 6. Codified guidelines

- [ ] 6.1 Write `AGENTS.md` (design D11) covering:
  - The stack table with versions, and the repo layout and layering rule (`tools → tabelog`, parsers are pure).
  - The banned APIs and their replacements.
  - The rule that every parser ships with an HTML fixture and a snapshot test.
  - The fact that logging goes to stderr only.
  - The mise commands, the "run `mise run check` before finishing" rule, the policy that a new dependency requires 3.15 wheels and a design note, and the branch-protection note.

  Add `CLAUDE.md` containing `@AGENTS.md`. Verify that every command listed in AGENTS.md runs as written.
- [ ] 6.2 Add a concise stack summary to the `context` field of `openspec/config.yaml`: language, SDK, HTTP client, parser, layout and quality gates. Verify that `openspec instructions proposal --change define-tech-stack-and-architecture --json` shows the new context.
- [ ] 6.3 Extend `README.md` with quick start sections for development (`mise install`, `mise run setup`, `mise run check`) and for running with Docker (both transports). Verify that the documented commands work from a fresh clone.

## 7. Integration check

- [ ] 7.1 From a fresh clone, run `mise install`, then `mise run setup`, then `mise run check`, then `mise run docker:build`, then `mise run docker:smoke`. Verify that everything passes and `openspec validate define-tech-stack-and-architecture` succeeds.

## Workflow follow-up

- After merge, enable branch protection on `main` requiring the CI check, which is a manual repo setting.
- Archive the change once it has been reviewed and merged.
