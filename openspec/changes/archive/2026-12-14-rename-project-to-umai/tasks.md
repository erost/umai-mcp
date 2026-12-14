# Tasks

## 1. Repository (maintainer, before the implementation PR)

- [x] 1.1 Rename the repository and update its description (design D3): `gh repo rename umai-mcp --repo erost/tabelog-mcp`, then `gh repo edit erost/umai-mcp --description "…"`. Verify that `gh repo view erost/umai-mcp --json name,description` shows the new values and that `git ls-remote git@github.com:erost/tabelog-mcp.git` still answers through the redirect.
- [x] 1.2 Point each local clone at the new URL: `git remote set-url origin git@github.com:erost/umai-mcp.git`. Verify with `git fetch` and `gh pr list`.

## 2. Package, settings and identity

- [x] 2.1 `git mv src/tabelog_mcp src/umai_mcp` and rewrite `tabelog_mcp` to `umai_mcp` in `src/`, `tests/`, `scripts/` and `pyproject.toml` (the coverage `source` and `omit` paths). Rename the distribution and console script to `umai-mcp` in `pyproject.toml`, then run `uv lock` (design D4). Verify that `uv run --locked umai-mcp --help` or a stdio start works, and that `mise run typecheck` passes.
- [x] 2.2 Set `env_prefix="UMAI_MCP_"` in `config.py` and rename every `TABELOG_MCP_` in docstrings, error messages, tests and `tests/conftest.py`. Verify that `tests/unit/test_config.py` reads `UMAI_MCP_TRANSPORT` and that a test shows `TABELOG_MCP_TRANSPORT` is ignored.
- [x] 2.3 Set `SERVER_NAME = "umai-mcp"` and `USER_AGENT = f"umai-mcp/{__version__} (+https://github.com/erost/umai-mcp)"`. Verify that `tests/unit/test_server.py` asserts the server name and that `tests/unit/test_client.py` asserts the User-Agent prefix and the repository URL (spec: Requests identify the client honestly).

## 3. Build, release and docs

- [x] 3.1 Update the image names and labels:
  - `Dockerfile`: `org.opencontainers.image.title`, `source` and the `umai-mcp` entrypoint;
  - `mise.toml`: `umai-mcp:dev` and `ghcr.io/erost/umai-mcp`;
  - `.github/workflows/release.yml`: the image names;
  - `compose.yaml`: project name, service, image and `UMAI_MCP_TRANSPORT`;
  - `scripts/smoke.py`: the default image and the container name prefix.

  Verify with `mise run compose:config`, then `mise run docker:build && mise run docker:smoke`.
- [x] 3.2 Update `README.md` (design D6: title, non-affiliation and trademark notice, image names, variables, repository links), `AGENTS.md` (layout, image names) and the `openspec/config.yaml` context. Verify that a reader can follow the README's Docker commands with `umai-mcp:dev` after `mise run docker:build`.
- [x] 3.3 Grep the working tree for `tabelog-mcp`, `tabelog_mcp` and `TABELOG_MCP`, excluding `openspec/changes/archive/`, `.git/` and `tests/fixtures/raw/`. Verify that it finds nothing, apart from the tabelog-access spec delta's own history in this change.

## 4. Integration

- [x] 4.1 Run `mise run check` and verify it passes with the coverage gate. Then push the branch and verify that CI (`check`, `docker:build`, `docker:smoke`) passes on the implementation PR.

## Workflow follow-up

- Archive the change after the implementation PR merges, then propose/apply #21 (generic solver settings) on top of it.
- Optional, local only: rename the clone's folder to `umai-mcp`. Claude Code keys its per-project memory by folder path, so move `~/.claude/projects/<old-path>/memory/` to the new path's folder as well.
