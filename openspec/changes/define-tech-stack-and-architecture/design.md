# Design

## Context

The repo is empty apart from the README, a GitHub Python `.gitignore`, OpenSpec scaffolding and the issue templates. `mise.toml` only installs Node (pinned) and OpenSpec (`latest`). See proposal.md (Why) for motivation.

Constraints from issue #1:
- The MCP server runs in Docker.
- mise installs tools, and libraries follow the language's own best practice.
- Tabelog has no API, so all data comes from HTML pages, often in Japanese.

Versions were checked against PyPI, python.org and the mise registry on 2026-11-24 and 2026-11-30. Every version below is pinned exactly in `mise.toml` or resolved in `uv.lock`. None is `latest`.

| Component | Version | Where pinned | Notes |
|---|---|---|---|
| Python | 3.15.2 | mise, Docker base image | Latest stable (3.15.0 released 2026-10). Every key dependency ships `cp315` wheels. |
| uv | 0.13.9 | mise, Docker builder | Package manager, lockfile, and `uv_build` backend. |
| Node | 26.13.1 | mise | Needed by OpenSpec. |
| OpenSpec | 2.1.1 | mise | Replaces the current `latest`. |
| gh | 2.106.0 | mise | GitHub CLI for local work. |
| mcp | 2.3.0 | uv.lock | v2 SDK. `MCPServer` replaces v1 `FastMCP`, which now raises on import. |
| httpx2 | 2.16.2 | uv.lock | Pydantic-maintained successor to httpx, used by `mcp` itself. `httpx` 0.28 has had no release since 2024 and is still beta. |
| selectolax | 1.0.2 | uv.lock | Lexbor HTML5 parser with CSS selectors. |
| pydantic / pydantic-settings | 2.14.4 / 2.16.3 | uv.lock | Models and environment-driven config. |
| structlog | 26.1.0 | uv.lock | Structured logging. |
| ruff | 0.17.6 | uv.lock | Lint and format. |
| pyright | 1.1.414 | uv.lock | Type checking, strict mode. |
| pytest / pytest-cov / syrupy | 9.2.0 / 7.1.0 / 7.0.3 | uv.lock | Tests, coverage, snapshots. |

## Goals / Non-Goals

**Goals:**
- One unambiguous answer for "which tool or library do I use for X", written where agents read it.
- Every quality rule is enforced by a command that fails. None of it relies on convention alone.
- The same commands run locally, in the git hook, and in CI (`mise run <task>`).
- Exact, reproducible toolchain: pinned mise tools, a pinned base image and a committed `uv.lock`.
- A skeleton that builds, type-checks, passes tests and runs in Docker, with zero MCP tools.
- Releases are cut only from version tags, and nothing else ever publishes an image.

**Non-Goals:**
- Any Tabelog tool, scraper or parser logic, beyond an empty package structure.
- Running or hosting the published image, and listing in an MCP registry.
- Anti-bot or TLS-fingerprinting strategy (see Open Questions).
- Authentication for the HTTP transport.
- Publishing the Python package to PyPI. The container image is the only release artifact.

## Decisions

### D1. Python 3.15, no compatibility with older Pythons
`requires-python = ">=3.15"`, and ruff and pyright target 3.15. Modern syntax is required:
- PEP 695 `type` aliases and generics
- PEP 649 deferred annotations, with no `from __future__ import annotations`
- `match` statements where they make code clearer
- `X | Y` unions

*Alternative:* 3.14 for a wider wheel ecosystem. Rejected because all of our dependencies already ship 3.15 wheels, and the user asked for no legacy.

### D2. MCP SDK v2 with `MCPServer` and modern transports only
`from mcp.server import MCPServer`. Tools are registered with decorators and typed with pydantic models. Supported transports are **stdio** (for local clients using `docker run -i`) and **Streamable HTTP** (for networked use). The deprecated SSE transport and the v1 `mcp.server.fastmcp` import are banned. A ruff `banned-api` rule enforces this so it isn't left to a guideline.

*Alternative:* the standalone `fastmcp` package. Rejected because the official SDK is the reference, has the widest adoption, and avoids carrying a second framework.

### D3. `httpx2` as the only HTTP client
It's async-first and already a transitive dependency of `mcp`, so there's no extra footprint. Tests use its built-in `MockTransport`. `respx` only targets the original `httpx`, so it isn't used. A ruff banned-api rule blocks `requests`, `httpx`, `aiohttp` and `urllib.request`.

*Alternatives:* `httpx` (stagnant, would mean two HTTP stacks), `niquests`, `curl_cffi`. `curl_cffi` stays a candidate if Tabelog starts blocking clients (see Open Questions).

### D4. `selectolax` (Lexbor) as the only HTML parser
It's fast, standards-compliant HTML5, and its CSS-selector API maps cleanly to page structure. Use `selectolax.lexbor.LexborHTMLParser`, not the legacy Modest backend. Text is normalised with `unicodedata.normalize("NFKC", …)` in one shared helper, which folds full-width and half-width characters.

A ruff banned-api rule blocks the other parsers: `bs4`, `lxml` and `parsel`. Lifting that ban requires a design decision in a future change, not an ad-hoc import.

*Alternatives:* BeautifulSoup (slow, and its permissiveness hides markup changes), lxml (good, but having two parsers is ambiguous).

### D5. Layered `src/` layout: MCP layer separate from the Tabelog layer
```
src/tabelog_mcp/
  __init__.py
  __main__.py        # entry point: load settings, run server with chosen transport
  config.py          # pydantic-settings Settings (env prefix TABELOG_MCP_)
  log.py             # structlog setup, always to stderr (`logging.py` would shadow the stdlib)
  server.py          # builds the MCPServer and registers tools
  tools/             # MCP tool adapters: thin, validate input, call tabelog layer, map output
  tabelog/
    client.py        # httpx2.AsyncClient wrapper: base URL, headers, timeouts, rate limit
    models.py        # pydantic domain models (Restaurant, ...)
    text.py          # shared text normalisation (NFKC)
    parsers/         # pure functions: HTML str -> models. No I/O
scripts/             # dev/CI helpers, e.g. the image smoke test
tests/
  unit/              # parsers (with fixtures + syrupy snapshots), tools, config
  fixtures/html/     # saved Tabelog pages, committed
  live/              # opt-in tests against tabelog.com, marked `live`, excluded by default
```

The dependency direction is `tools → tabelog`, never the reverse. Parsers have no I/O, so they can be tested deterministically against fixtures. Rate limiting and politeness live in one place, `client.py`. This change creates only the packages and the `server.py`/`__main__.py`/`config.py`/`log.py`/`text.py` skeleton.

*Alternative:* a flat module layout. Rejected because it mixes protocol concerns with scraping, and scraping is where most churn will happen.

### D6. Tools in mise, libraries and dev tools in uv
`mise.toml` pins exact versions of runtimes and CLIs: Python, uv, Node, OpenSpec and gh. `latest` and partial versions like `3.15` are not allowed. Python libraries and Python dev tools (ruff, pyright, pytest) go in `pyproject.toml` dependency groups and are locked in `uv.lock`. That way the linters and type checker run against the exact project environment in every context.

mise is the single source of the Python version, so there's no `.python-version` file. `mise.toml` sets `UV_PYTHON_DOWNLOADS=never` in its `[env]` section, so uv always uses the mise-provided interpreter and never fetches its own. The Docker image pins the same version through its base image tag.

*Alternative:* ruff and pyright through mise. Rejected because the versions would then live in two places, and pyright needs the project venv anyway.

### D7. mise tasks are the single entry point
- `setup`: `uv sync` and install the git hook.
- `fmt`: `ruff format` and `ruff check --fix`.
- `lint`: `ruff check` and `ruff format --check`.
- `typecheck`: `pyright`.
- `test`: `pytest`, with coverage.
- `check`: lint, typecheck and test.
- `run`: start the server locally.
- `docker:build`: build the image for the local platform.
- `docker:smoke`: connect to an image over both transports with the SDK's own `Client`, which negotiates the current protocol revision (2026-07-28 uses `server/discover`, not the legacy `initialize` handshake). It checks the server name and an empty tool list. Local image by default, or any image ref through `IMAGE`.
- `release:verify`: check that the tag matches the project version and is on `main` (D13).
- `docker:publish`: build the multi-arch image and push it to GHCR (D13).

Developers, the git hook and the GitHub Actions workflows all call these tasks, never the raw tools, so there's one definition of "passing" and one definition of "release".

### D8. Quality gates and how they're enforced
- **ruff:** `select = ["ALL"]` with a short, commented ignore list. It ignores formatter-conflicting rules (`COM812`, `ISC001`), the ambiguous-Unicode rules (`RUF001`–`RUF003`, because full-width Japanese text is data here) and the `TC` rules (PEP 649 defers annotations, so annotation-only imports need neither `TYPE_CHECKING` blocks nor `lazy` imports). It relaxes the `D` docstring rules for tests. It includes the banned-api rules from D2, D3 and D4.
- **pyright:** `typeCheckingMode = "strict"`, plus a check that disallows `# type: ignore` comments without a rule code.
- **pytest:** a coverage threshold of `fail_under = 90`. The `live` marker is excluded by default, and anyio's pytest plugin handles async tests, with no pytest-asyncio.
- **Enforcement:** a git pre-commit hook generated by `mise generate git-pre-commit` runs `mise run lint`. CI (D13) is the authoritative gate. A protected `main` branch that requires CI is a manual repo setting, documented in AGENTS.md.

### D9. Docker image: multi-stage, uv builder, slim runtime, non-root
- **Versions:** the Dockerfile has no version defaults. The `docker:*` mise tasks pass `PYTHON_VERSION` and `UV_VERSION` from `mise current`, so `mise.toml` is the only place they're set and the image runs the Python that CI tests.
- **Builder:** `python:<PYTHON_VERSION>-slim` with the uv binary copied from `ghcr.io/astral-sh/uv:<UV_VERSION>`. It runs `uv sync --locked --no-dev --compile-bytecode`, with dependencies first so that layer caches.
- **Runtime:** `python:<PYTHON_VERSION>-slim` with only the installed `.venv`, run as a non-root user (UID 10001). `tini` is PID 1 and forwards signals: without it the server would be PID 1, where the kernel ignores unhandled signals, and `docker stop` on the stdio transport would wait for SIGKILL. (The SDK reads stdin in a worker thread, so a Python-level SIGTERM handler doesn't fire reliably.) The smoke test checks that both transports stop on SIGTERM.
- **Labels:** OCI labels `org.opencontainers.image.source`, `version` and `revision`, set at build time. The source label links the GHCR package to the repo.
- **Default transport:** Streamable HTTP on `0.0.0.0:8000`, set with `TABELOG_MCP_TRANSPORT`, `_HOST` and `_PORT`. `TABELOG_MCP_TRANSPORT=stdio` with `docker run -i` serves local clients.
- **HTTP transport security:** `MCPServer` only adds DNS-rebinding protection automatically for localhost binds. In the container we pass explicit `TransportSecuritySettings`, always enabled, with allowed hosts and origins taken from settings (default: localhost on any port).

*Alternatives:*
- Distroless (`gcr.io/distroless/cc-debian13:nonroot`) with a uv-installed standalone Python. Prototyped: it passes the smoke test, but at 287 MB it's no smaller than slim (282 MB), because the standalone Python is 102 MB against slim's 33 MB stdlib. Its gains are no shell, apt or pip in the image, so fewer scanner findings. Its costs are no shell for debugging, an arch-specific interpreter path, and a base image with no version tags (digest pins only). Rejected for now; it can be revisited without affecting anything else.
- Pinning the base image by digest: rejected, because the version comes from `mise.toml`, and rebuilding from the tag picks up Debian security patches.

### D10. Logging goes to stderr only
With the stdio transport, stdout carries the JSON-RPC stream, so any stray output corrupts it. structlog is configured once in `logging.py` to write to stderr, as JSON in containers and as console output in a TTY. The ruff rule `T20` bans `print`.

### D11. Where the decisions are written down
- `AGENTS.md`: the full stack table, layout, commands, release process, and do and don't rules (banned APIs, layering, fixtures for every parser).
- `CLAUDE.md`: contains just `@AGENTS.md`.
- `openspec/config.yaml` `context`: a short stack summary, so every future OpenSpec artifact is planned against this stack.
- `README.md`: a quick start for humans, including how to pull and run a released image.

### D12. Dependabot keeps the stack current
Dependabot updates `uv` (pyproject and lock) and `github-actions` (SHA-pinned actions) weekly, with minor and patch updates grouped. The Docker base images take their versions from `mise.toml` (D9), so there is nothing for Dependabot's `docker` ecosystem to update, and those versions are bumped with the other mise pins.

### D13. CI/CD on GitHub Actions, thin workflows over mise tasks
Workflows only set up the environment and call mise tasks. The work itself lives in `mise.toml`, so anything CI does can be reproduced locally with the same command.

Common to every workflow:
- `jdx/mise-action` installs the pinned toolchain from `mise.toml`, with its built-in cache.
- In `ci.yml`, buildx layers are cached across runs (`type=gha`), which needs `crazy-max/ghaction-github-runtime` to expose the cache token to the mise tasks. `release.yml` deliberately has no cross-run cache: release images are built from scratch, and the job with `packages: write` runs no extra third-party action. Within the release job, the publish build still reuses the layers of the smoke-tested candidate builds.
- Every third-party action is pinned to a full commit SHA, and Dependabot bumps them.
- Least-privilege `permissions`, set per job.

**`ci.yml`**, triggered by `pull_request` and pushes to `main`:
- Job `check` runs `mise run check`.
- Job `image` runs `mise run docker:build` and then `mise run docker:smoke` against the local image.
- Concurrency is grouped per ref. Superseded pull request runs are cancelled, but runs on `main` are not, so every merge commit (the commit a release tag points at) gets a CI result.
- Permissions are `contents: read` only. Nothing is pushed anywhere.

**`release.yml`**, triggered only by pushed tags matching `v[0-9]+.[0-9]+.[0-9]+`:
- Job `verify` runs `mise run release:verify`, which fails unless the tag equals `v` plus `uv version --short` and the tagged commit is on `origin/main`. A tag that doesn't exist fails; `COMMIT=<rev>` checks a commit before tagging. It then runs `mise run check`.
- Job `publish` needs `verify`. It has `packages: write` and logs in to `ghcr.io` with `GITHUB_TOKEN`. It sets up QEMU and buildx, the only GitHub-specific infrastructure steps.
- `publish` first runs `mise run docker:build` and `mise run docker:smoke` once per platform (`PLATFORM=linux/amd64`, then `linux/arm64` under QEMU), so a broken image is never pushed.
- Only then does it run `mise run docker:publish`, which reuses those layers from the builder cache, attaches provenance and SBOM attestations, and pushes `ghcr.io/erost/tabelog-mcp` with the tags `X.Y.Z` and `X.Y`.
- Finally it runs `mise run docker:smoke` with `IMAGE=ghcr.io/erost/tabelog-mcp:X.Y.Z` to check the published image.
- No `latest` tag is published. Consumers pin a version, consistent with the no-`latest` rule for the toolchain.

**Release process:**
1. Bump `version` in `pyproject.toml` through a pull request.
2. Merge it.
3. Tag the merge commit `vX.Y.Z` and push the tag.

The workflow publishes the image, and nothing else ever does. The first release is `v0.1.0`.

*Alternatives:*
- `docker/build-push-action` and `docker/metadata-action`: popular, but they put the build definition in workflow YAML that can't be run locally. Rejected in favour of a mise task that calls `docker buildx`.
- Release on every merge to `main`: rejected, because the user wants releases from tags only.
- Releasing with semantic-release or release-please: unnecessary for now, and tags stay a deliberate human action.

## Risks / Trade-offs

- [Python 3.15 is only about a month old, and some future dependency may lack 3.15 wheels] → Check for wheels before adding any dependency. If something is blocked, document it and revisit. Don't downgrade the whole project silently.
- [ruff or pyright may not yet accept a `3.15` target] → Use it if accepted. Otherwise target `3.14` in the tool configs only, leaving `requires-python` at 3.15, with a TODO linked to the upstream issue.
- [`httpx2` is a young fork] → It's maintained by the pydantic team and already required by the MCP SDK. Keep usage behind `tabelog/client.py` so it's easy to swap.
- [Tabelog markup changes break parsers without warning] → Committed fixtures and snapshots make breakage visible. Opt-in `live` tests can run on a schedule later.
- [Coverage at 90% is hard to reach for a near-empty skeleton] → Exclude `__main__.py` and other pure entry-point glue from coverage. The threshold applies from day one.
- [The git hook lives in `.git/hooks` and isn't versioned, so it can be skipped] → CI is the authoritative gate, and the hook only gives fast feedback.
- [Dependabot doesn't update `mise.toml` pins, which now include the Docker base images] → Bump them manually. See Open Questions.
- [The arm64 build under QEMU emulation is slow] → All native dependencies ship arm64 wheels, so nothing compiles. Releases are infrequent, and buildx layer caching applies.
- [Anyone with write access can push a release tag] → A repo tag ruleset restricts `v*` tags to maintainers. That's a manual setting, listed in the follow-up.
- [The first push creates the GHCR package as private] → Set the package visibility once after the first release, if it should be public.

## Migration Plan

This is a greenfield change, so there's nothing to migrate. Rollback means reverting the commit. Before or right after merge, a repo admin:
- enables branch protection on `main`, requiring the `ci` checks
- adds a tag ruleset for `v*`
- after `v0.1.0`, sets the GHCR package visibility.

A bad release is fixed by releasing a new patch version. Published tags are never overwritten.

## Open Questions

- Should `mise.toml` tool pins be updated automatically, for example by switching to Renovate, which understands mise? This can be decided later without affecting this change.
- Will Tabelog need browser-like TLS fingerprinting (`curl_cffi`) or a headless browser? This depends on the first scraping change and is isolated behind `client.py`.
- Should a tag also create a GitHub Release with generated notes? This is an additive step in `release.yml` and can be added later.
