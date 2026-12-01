# Tasks

## 1. Toolchain (mise)

- [x] 1.1 Pin exact tool versions in `mise.toml` (design D6): `python = "3.15.2"`, `uv = "0.13.9"`, `node = "26.13.1"`, `"npm:@fission-ai/openspec" = "2.1.1"` and `gh = "2.106.0"`. No `latest` and no partial versions. Add `[env] UV_PYTHON_DOWNLOADS = "never"`. Verify that `mise install` succeeds, that `python --version` and `uv --version` report the pinned versions, and that `grep -n latest mise.toml` finds nothing.
- [x] 1.2 Extend `.gitignore` for `.venv/`, `.ruff_cache/` and `.pyright/` if they're missing. Don't add a `.python-version` file. Verify with `git status` after `uv sync` (task 2.1) that no generated files show up.

## 2. Python project, quality configuration and mise tasks

- [x] 2.1 Create `pyproject.toml`:
  - `version = "0.1.0"`, `requires-python = ">=3.15"` and the `uv_build` build backend.
  - Runtime dependencies `mcp>=2.3`, `httpx2>=2.16`, `selectolax>=1.0`, `pydantic>=2.14`, `pydantic-settings>=2.16` and `structlog>=26.1`.
  - A `dev` dependency group with `ruff>=0.17`, `pyright>=1.1.414`, `pytest>=9.2`, `pytest-cov>=7.1` and `syrupy>=7`.
  - A `tabelog-mcp` console script.

  Verify that `uv lock` creates `uv.lock`, `uv sync --locked` succeeds, and `uv run python --version` reports 3.15.2 (the mise interpreter).
- [x] 2.2 Configure ruff in `pyproject.toml` (design D8):
  - `target-version = "py315"`, or the fallback described under Risks in the design if it isn't accepted.
  - `select = ["ALL"]` with a commented ignore list and per-file relaxations for `tests/`.
  - `flake8-tidy-imports` banned-api for `mcp.server.fastmcp`, `mcp.server.sse`, `requests`, `httpx`, `aiohttp`, `urllib.request`, `bs4`, `lxml` and `parsel` (design D2–D4), each with a message naming the approved replacement.

  Verify that `uv run ruff check` flags a scratch file importing `httpx` and `bs4`, then delete that file.
- [x] 2.3 Configure the rest of the quality tooling:
  - pyright: strict mode for Python 3.15, covering `src` and `tests`, requiring rule codes on ignore comments.
  - pytest: test paths, strict markers, a `live` marker deselected by default, and the anyio plugin.
  - coverage: `fail_under = 90`, omitting `__main__.py`.

  Verify that `uv run pyright` passes and that `uv run pytest --no-cov` runs. Exit code 5, meaning no tests were collected, is expected here. The coverage threshold is first enforced in task 3.6.
- [x] 2.4 Define the local mise tasks in `mise.toml` (design D7): `setup`, `fmt`, `lint`, `typecheck`, `test`, `check` and `run`. Verify that `mise run setup`, `mise run lint` and `mise run typecheck` pass. `mise run test` and `mise run check` start passing at task 3.6.

## 3. Application skeleton

- [x] 3.1 Create the layered package layout from design D5:
  - `src/tabelog_mcp/{__init__,__main__,config,log,server}.py`
  - `tools/__init__.py`
  - `tabelog/{__init__,client,models,text}.py`
  - `tabelog/parsers/__init__.py`
  - `tests/{unit,fixtures/html,live}/`

  Verify that `uv run python -c "import tabelog_mcp"` succeeds.
- [x] 3.2 Implement `config.py` with a pydantic-settings `Settings` class, using the `TABELOG_MCP_` env prefix. Fields: `transport` (`stdio` or `streamable-http`), `host`, `port`, `allowed_hosts`, `allowed_origins`, `log_level` and `log_format`. Add unit tests covering the defaults, env overrides and rejection of invalid transports. Verify that `uv run pytest tests/unit/test_config.py --no-cov` passes.
- [x] 3.3 Implement `log.py` with structlog writing to stderr only: JSON when not on a TTY, console output on a TTY (design D10). Add a unit test asserting that nothing is written to stdout. Verify that `uv run pytest tests/unit/test_logging.py --no-cov` passes.
- [x] 3.4 Implement `server.py` to build an `MCPServer` named `tabelog-mcp` with no tools. Implement `__main__.py` to run the server with the configured transport, passing explicit `TransportSecuritySettings` for Streamable HTTP (design D9). Add a unit test that connects to the server in memory using the SDK's client session, and asserts that initialization succeeds and the tool list is empty. Verify that `uv run pytest tests/unit/test_server.py --no-cov` passes and that `mise run run` starts the server.
- [x] 3.5 Implement the NFKC normalisation helper in `tabelog/text.py`. Leave `client.py` as a stub with a documented `httpx2.AsyncClient` factory (base URL, timeouts, User-Agent). Unit-test the helper with full-width and half-width Japanese and ASCII samples, and test the client factory using `httpx2.MockTransport`. Verify that `uv run pytest tests/unit/test_text.py tests/unit/test_client.py --no-cov` passes.
- [x] 3.6 Verify the full quality gate on the finished skeleton: `mise run test` passes with coverage at or above 90%, and `mise run check` passes.

## 4. Local enforcement and dependency updates

- [x] 4.1 Wire the git pre-commit hook using `mise generate git-pre-commit --task lint`, installed by `mise run setup`. Verify that committing a badly formatted file is rejected.
- [x] 4.2 Add `.github/dependabot.yml` with weekly, grouped updates for the `uv` and `github-actions` ecosystems (design D12; Docker base versions come from `mise.toml`). Verify that the file passes GitHub's schema, with no errors shown under Insights → Dependency graph → Dependabot after the PR is opened.

## 5. Container

- [x] 5.1 Write a multi-stage `Dockerfile` and a `.dockerignore` (design D9):
  - Builder: `python:<PYTHON_VERSION>-slim` with uv copied from `ghcr.io/astral-sh/uv:<UV_VERSION>`, both versions passed from `mise current` by the mise tasks, running `uv sync --locked --no-dev --compile-bytecode`, with a cached dependency layer.
  - Runtime: `python:<PYTHON_VERSION>-slim` as a non-root user with `tini` as PID 1, OCI labels from build arguments, defaulting to Streamable HTTP on port 8000.

  Add a `docker:build` mise task. Verify that `mise run docker:build` succeeds and that `docker run --rm --entrypoint id <image>` reports a non-root user.
- [x] 5.2 Add a `docker:smoke` mise task (`scripts/smoke.py`) that takes the image from `IMAGE`, defaulting to the local build. It connects with the SDK's `Client` (design D7): over Streamable HTTP to the running container's `/mcp`, and over stdio through `docker run -i -e TABELOG_MCP_TRANSPORT=stdio`. It also checks that `docker stop` ends each transport with SIGTERM, and prints a failed container's logs. Verify that `mise run docker:smoke` passes, with both transports reporting server `tabelog-mcp` and no tools.

## 6. CI/CD (GitHub Actions)

- [x] 6.1 Add `.github/workflows/ci.yml` (design D13). It triggers on `pull_request` and pushes to `main`, with per-ref concurrency (cancelling only superseded pull request runs) and `contents: read`. Job `check` runs `mise run check`, and job `image` runs `mise run docker:build` then `mise run docker:smoke`. Both use `jdx/mise-action`, with uv and buildx caching, and every action is pinned to a full commit SHA. Verify that both jobs pass on this change's implementation PR.
- [x] 6.2 Add a `release:verify` mise task. It fails unless `GITHUB_REF_NAME` (or a `TAG` override) equals `v` plus `uv version --short`, and the tagged commit is an ancestor of `origin/main`. A tag that doesn't exist fails; `COMMIT=<rev>` checks a commit before tagging. Verify locally that `TAG=v0.1.0 COMMIT=origin/main mise run release:verify` passes, and that `TAG=v9.9.9`, and `TAG=v0.1.0` with no such tag, fail.
- [x] 6.3 Add a `docker:publish` mise task using `docker buildx build`:
  - Platforms `linux/amd64,linux/arm64`, with provenance and SBOM attestations, OCI labels, and the `type=gha` cache only when the cache token is exposed (CI, not releases).
  - Tags `ghcr.io/erost/tabelog-mcp:X.Y.Z` and `:X.Y`. No `latest`.
  - Push only when `PUSH=true`.

  Verify locally that `PUSH=false mise run docker:publish` builds both platforms without pushing.
- [x] 6.4 Add `.github/workflows/release.yml`, triggered only by tags matching `v[0-9]+.[0-9]+.[0-9]+`:
  - Job `verify` runs `mise run release:verify` and `mise run check`.
  - Job `publish` needs `verify` and has `packages: write`. It logs in to GHCR with `GITHUB_TOKEN` and sets up QEMU and buildx. It runs `mise run docker:build` and `mise run docker:smoke` for each of `linux/amd64` and `linux/arm64`, then `PUSH=true mise run docker:publish`, then `mise run docker:smoke` with `IMAGE` set to the published tag.

  Actions are SHA-pinned. Verify with `actionlint` (run via `mise x actionlint@<pinned> -- actionlint`) that both workflows are valid.

## 7. Codified guidelines

- [x] 7.1 Write `AGENTS.md` (design D11) covering:
  - The stack table with versions, and the repo layout and layering rule (`tools → tabelog`, parsers are pure).
  - The banned APIs and their replacements.
  - The rule that every parser ships with an HTML fixture and a snapshot test.
  - The fact that logging goes to stderr only.
  - The mise commands, and the rule to run `mise run check` before finishing.
  - The policy that a new dependency requires 3.15 wheels and a design note.
  - The CI/CD and release process (version bump PR, merge, `vX.Y.Z` tag), and the branch-protection note.

  Add `CLAUDE.md` containing `@AGENTS.md`. Verify that every command listed in AGENTS.md runs as written.
- [x] 7.2 Add a concise stack summary to the `context` field of `openspec/config.yaml`: language, SDK, HTTP client, parser, layout, quality gates, and CI/CD through mise tasks. Verify that `openspec instructions proposal --change define-tech-stack-and-architecture --json` shows the new context.
- [x] 7.3 Extend `README.md` with quick start sections:
  - Development: `mise install`, `mise run setup`, `mise run check`.
  - Running with Docker, using both transports, from a local build or `ghcr.io/erost/tabelog-mcp:<version>`.
  - Releasing.

  Verify that the documented development and Docker commands work from a fresh clone.

## 8. Integration check

- [x] 8.1 From a fresh clone, run `mise install`, then `mise run setup`, then `mise run check`, then `mise run docker:build`, then `mise run docker:smoke`. Verify that everything passes, that CI is green on the implementation PR, and that `openspec validate define-tech-stack-and-architecture` succeeds.
- [ ] 8.2 After the implementation PR is merged, tag the merge commit `v0.1.0` and push the tag. Verify that `release.yml` succeeds, that `ghcr.io/erost/tabelog-mcp:0.1.0` exists for both amd64 and arm64, and that `IMAGE=ghcr.io/erost/tabelog-mcp:0.1.0 mise run docker:smoke` passes locally.

## Workflow follow-up

- Enable branch protection on `main` requiring the `ci` checks, and add a tag ruleset restricting `v*` tags to maintainers. Both are manual repo settings.
- After `v0.1.0`, set the GHCR package visibility as desired.
- Archive the change once it has been reviewed and merged.
