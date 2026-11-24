# Design

## Context

The repo is empty apart from the README, a GitHub Python `.gitignore`, OpenSpec scaffolding and the issue templates. `mise.toml` only installs Node and OpenSpec (`latest`). See proposal.md (Why) for motivation.

Constraints from issue #1:
- The MCP server runs in Docker.
- mise installs tools, and libraries follow the language's own best practice.
- Tabelog has no API, so all data comes from HTML pages, often in Japanese.

Versions were checked against PyPI and python.org on 2026-11-24:

| Component | Version | Notes |
|---|---|---|
| Python | 3.15.2 | Latest stable (3.15.0 released 2026-10). Every key dependency ships `cp315` wheels. |
| uv | 0.13.9 | Package manager, lockfile, and `uv_build` backend. |
| mcp | 2.3.0 | v2 SDK. `MCPServer` replaces v1 `FastMCP`, which now raises on import. |
| httpx2 | 2.16.2 | Pydantic-maintained successor to httpx, used by `mcp` itself. `httpx` 0.28 has had no release since 2024 and is still beta. |
| selectolax | 1.0.2 | Lexbor HTML5 parser with CSS selectors. |
| pydantic / pydantic-settings | 2.14 / 2.16 | Models and environment-driven config. |
| structlog | 26.1 | Structured logging. |
| ruff | 0.17.6 | Lint and format. |
| pyright | 1.1.414 | Type checking, strict mode. |
| pytest / pytest-cov / syrupy | 9.2 / latest / 7.0 | Tests, coverage, snapshots. |

## Goals / Non-Goals

**Goals:**
- One unambiguous answer for "which tool or library do I use for X", written where agents read it.
- Every quality rule is enforced by a command that fails. None of it relies on convention alone.
- The same commands run locally, in the git hook, and in CI (`mise run <task>`).
- Exact, reproducible toolchain: pinned mise tools and a committed `uv.lock`.
- A skeleton that builds, type-checks, passes tests and runs in Docker, with zero MCP tools.

**Non-Goals:**
- Any Tabelog tool, scraper or parser logic, beyond an empty package structure.
- Deployment, hosting, registry publishing, or MCP registry listing.
- Anti-bot or TLS-fingerprinting strategy (see Open Questions).
- Authentication for the HTTP transport.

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

Adding `lxml` or `parsel` requires a design decision in a future change. It isn't an ad-hoc import.

*Alternatives:* BeautifulSoup (slow, and its permissiveness hides markup changes), lxml (good, but having two parsers is ambiguous).

### D5. Layered `src/` layout: MCP layer separate from the Tabelog layer
```
src/tabelog_mcp/
  __init__.py
  __main__.py        # entry point: load settings, run server with chosen transport
  config.py          # pydantic-settings Settings (env prefix TABELOG_MCP_)
  logging.py         # structlog setup, always to stderr
  server.py          # builds the MCPServer and registers tools
  tools/             # MCP tool adapters: thin, validate input, call tabelog layer, map output
  tabelog/
    client.py        # httpx2.AsyncClient wrapper: base URL, headers, timeouts, rate limit
    models.py        # pydantic domain models (Restaurant, ...)
    parsers/         # pure functions: HTML str -> models. No I/O
tests/
  unit/              # parsers (with fixtures + syrupy snapshots), tools, config
  fixtures/html/     # saved Tabelog pages, committed
  live/              # opt-in tests against tabelog.com, marked `live`, excluded by default
```

The dependency direction is `tools → tabelog`, never the reverse. Parsers have no I/O, so they can be tested deterministically against fixtures. Rate limiting and politeness live in one place, `client.py`. This change creates only the packages and the `server.py`/`__main__.py`/`config.py`/`logging.py` skeleton.

*Alternative:* a flat module layout. Rejected because it mixes protocol concerns with scraping, and scraping is where most churn will happen.

### D6. Tools in mise, libraries and dev tools in uv
`mise.toml` pins exact versions of runtimes and CLIs: Python, uv, Node, OpenSpec and gh. Python libraries and Python dev tools (ruff, pyright, pytest) go in `pyproject.toml` dependency groups and are locked in `uv.lock`. That way the linters and type checker run against the exact project environment in every context.

OpenSpec moves from `latest` to an exact pin.

*Alternative:* ruff and pyright through mise. Rejected because the versions would then live in two places, and pyright needs the project venv anyway.

### D7. mise tasks are the single entry point
- `setup`: `uv sync` and install the git hook.
- `fmt`: `ruff format` and `ruff check --fix`.
- `lint`: `ruff check` and `ruff format --check`.
- `typecheck`: `pyright`.
- `test`: `pytest`, with coverage.
- `check`: lint, typecheck and test.
- `docker:build` and `run`.

CI and the hook call these tasks, never the raw tools, so there's one definition of "passing".

### D8. Quality gates and how they're enforced
- **ruff:** `select = ["ALL"]` with a short, commented ignore list. It ignores formatter-conflicting rules (`COM812`, `ISC001`) and relaxes the `D` docstring rules for tests. It includes the banned-api rules from D2 and D3.
- **pyright:** `typeCheckingMode = "strict"`, plus a check that disallows `# type: ignore` comments without a rule code.
- **pytest:** a coverage threshold of `fail_under = 90`. The `live` marker is excluded by default, and anyio's pytest plugin handles async tests, with no pytest-asyncio.
- **Enforcement:** a git pre-commit hook generated by `mise generate git-pre-commit` runs `mise run lint`. GitHub Actions (`jdx/mise-action`) runs `mise run check` and `mise run docker:build` on every pull request and push to `main`. A protected `main` branch that requires CI is a manual repo setting, documented in AGENTS.md.

### D9. Docker image: multi-stage, uv builder, slim runtime, non-root
- **Builder:** `python:3.15-slim` with the uv binary copied from `ghcr.io/astral-sh/uv:0.13.9`. It runs `uv sync --locked --no-dev --compile-bytecode`, with dependencies first so that layer caches.
- **Runtime:** `python:3.15-slim` with only the `.venv` and `src`, run as a non-root user.
- **Default transport:** Streamable HTTP on `0.0.0.0:8000`, set with `TABELOG_MCP_TRANSPORT`, `_HOST` and `_PORT`. `TABELOG_MCP_TRANSPORT=stdio` with `docker run -i` serves local clients.
- **HTTP transport security:** `MCPServer` only adds DNS-rebinding protection automatically for localhost binds. In the container we pass explicit `TransportSecuritySettings`, with allowed hosts taken from settings.

*Alternative:* distroless. Rejected for now because it's harder to debug, and the size difference from slim is small for a Python app.

### D10. Logging goes to stderr only
With the stdio transport, stdout carries the JSON-RPC stream, so any stray output corrupts it. structlog is configured once in `logging.py` to write to stderr, as JSON in containers and as console output in a TTY. The ruff rule `T20` bans `print`.

### D11. Where the decisions are written down
- `AGENTS.md`: the full stack table, layout, commands, and do and don't rules (banned APIs, layering, fixtures for every parser).
- `CLAUDE.md`: contains just `@AGENTS.md`.
- `openspec/config.yaml` `context`: a short stack summary, so every future OpenSpec artifact is planned against this stack.
- `README.md`: a quick start for humans.

### D12. Dependabot keeps the stack current
Dependabot updates `uv` (pyproject and lock), `docker` (base images) and `github-actions` weekly, with minor and patch updates grouped.

## Risks / Trade-offs

- [Python 3.15 is only about a month old, and some future dependency may lack 3.15 wheels] → Check for wheels before adding any dependency. If something is blocked, document it and revisit. Don't downgrade the whole project silently.
- [ruff or pyright may not yet accept a `3.15` target] → Use it if accepted. Otherwise target `3.14` in the tool configs only, leaving `requires-python` at 3.15, with a TODO linked to the upstream issue.
- [`httpx2` is a young fork] → It's maintained by the pydantic team and already required by the MCP SDK. Keep usage behind `tabelog/client.py` so it's easy to swap.
- [Tabelog markup changes break parsers without warning] → Committed fixtures and snapshots make breakage visible. Opt-in `live` tests can run on a schedule later.
- [Coverage at 90% is hard to reach for a near-empty skeleton] → Exclude `__main__.py` and other pure entry-point glue from coverage. The threshold applies from day one.
- [The git hook lives in `.git/hooks` and isn't versioned, so it can be skipped] → CI is the authoritative gate, and the hook only gives fast feedback.
- [Dependabot doesn't update `mise.toml` pins] → Bump them manually. See Open Questions.

## Migration Plan

This is a greenfield change, so there's nothing to migrate. Rollback means reverting the commit. After merge, a repo admin enables branch protection on `main`, requiring the CI check.

## Open Questions

- Should `mise.toml` tool pins be updated automatically, for example by switching to Renovate, which understands mise? This can be decided later without affecting this change.
- Will Tabelog need browser-like TLS fingerprinting (`curl_cffi`) or a headless browser? This depends on the first scraping change and is isolated behind `client.py`.
- Will an image registry be needed, for example GHCR publishing in CI? This is deferred until deployment is in scope.
