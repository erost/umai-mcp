# Proposal

## Why

The project uses the name of the site it reads as its own name: `tabelog-mcp`. TABELOG is a
registered trademark of Kakaku.com. A product named after it reads as a Tabelog product or one
endorsed by Kakaku.com, which goes against the project's scope (personal use, no affiliation)
and invites a rename request. Nothing has been released or published yet, so renaming now
breaks nobody (#22).

## What Changes

- **BREAKING** The project is renamed to **umai-mcp** (うまい, "tasty") everywhere it identifies
  itself:
  - the GitHub repository becomes `erost/umai-mcp`;
  - the distribution and console script become `umai-mcp`, and the import package `umai_mcp`;
  - the container image becomes `ghcr.io/erost/umai-mcp`, with `umai-mcp:dev` for local builds;
  - the MCP server name becomes `umai-mcp`;
  - the User-Agent becomes `umai-mcp/<version> (+https://github.com/erost/umai-mcp)`;
  - the settings prefix becomes `UMAI_MCP_`.
- **BREAKING** `TABELOG_MCP_*` variables are no longer read. No aliases are kept.
- The README describes the project as "an MCP server for tabelog.com". It says the project is not
  affiliated with or endorsed by Kakaku.com or Tabelog, and that 食べログ/Tabelog are their
  trademarks.
- Names that describe tabelog.com itself stay as they are: the `tabelog/` subpackage,
  `TabelogClient`, the error names, and the `tabelog-access` and `restaurant-search`
  capabilities.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `tabelog-access`: the User-Agent names `umai-mcp` and its repository. This affects the
  "Requests identify the client honestly" requirement and the clearance scenarios that refer to
  that User-Agent.

## Impact

- **GitHub:** the repository is renamed (redirects keep the old URL working), and its
  description is updated.
- **Code:**
  - `src/tabelog_mcp/` moves to `src/umai_mcp/`, along with every import;
  - `pyproject.toml` (name, script, coverage paths) and `uv.lock`;
  - `config.py` (env prefix);
  - `server.py` (`SERVER_NAME`);
  - `client.py` (`USER_AGENT`).
- **Build and release:** `Dockerfile` (labels, entrypoint), `mise.toml` (image names), the
  `release.yml` image names, `compose.yaml` and `scripts/smoke.py`.
- **Docs:** `README.md`, `AGENTS.md`, `openspec/config.yaml` context.
- **Tests:** every import, plus the tests that assert on the env prefix, User-Agent or server name.
- **Follow-up:** the solver settings rename (#21) builds on this. It lands afterwards and produces
  `UMAI_MCP_SOLVER_*`.
- Local clones need `git remote set-url`, and MCP client configs need the new image and variable
  names. Only the maintainer is affected.
