# Design

## Context

The name `tabelog-mcp` appears in four forms:
- `tabelog-mcp`: the distribution, the console script, the image, the server name and the User-Agent;
- `tabelog_mcp`: the import package, with about 40 files importing it;
- `TABELOG_MCP_`: the settings prefix, which is the pydantic-settings `env_prefix`;
- `erost/tabelog-mcp`: the repository, the image labels and the User-Agent URL.

Nothing is tagged, no image is in GHCR and no package is on PyPI. The repository is private and
has no forks. See proposal.md for why.

## Goals / Non-Goals

**Goals:**
- One name, `umai-mcp`, in every place the project identifies itself, with tabelog.com mentioned
  only descriptively.
- Keep links, clones and open PRs working across the repository rename.

**Non-Goals:**
- Renaming code and specs that describe tabelog.com itself (D2).
- Rewriting git history or archived OpenSpec changes. They record what was true at the time.
- Aliases for the old names, because there are no users to migrate.
- The solver settings (#21). They keep their current names here, under the new prefix:
  `UMAI_MCP_FLARESOLVERR_*`.

## Decisions

### D1. The name and its forms

| Form | Old | New |
|---|---|---|
| Distribution, console script, server name, image | `tabelog-mcp` | `umai-mcp` |
| Import package | `tabelog_mcp` | `umai_mcp` |
| Settings prefix | `TABELOG_MCP_` | `UMAI_MCP_` |
| Repository and image path | `erost/tabelog-mcp` | `erost/umai-mcp` |
| Compose project | `tabelog-mcp` | `umai-mcp` |

The name was chosen in #22: うまい ("tasty") is short and plain, and nobody else uses it on PyPI or
GitHub. Before this change, `umai-mcp` was free on PyPI and no GitHub repository used it.

### D2. What keeps "tabelog"

A name keeps "tabelog" when it describes the site: the `umai_mcp.tabelog` subpackage,
`TabelogClient`, `TabelogError` and its subclasses, the `tabelog.*` log events, and the
`tabelog-access` and `restaurant-search` capabilities. Using the name to say what the code talks
to is descriptive use. That is the use this change keeps, and it removes the use that makes the
name the product's identity.

*Alternative:* remove "tabelog" from all code. That would make the code harder to read and gains
nothing legally, since the trademark concern is about how the product presents itself.

### D3. Rename the repository first, with `gh repo rename`

The order is:
1. Merge this proposal.
2. Rename the repository.
3. Open the implementation PR.

With that order, the new URLs in the User-Agent, the image labels and the README already resolve
by the time the code that uses them merges. The rename needs admin rights on the repository.

```sh
gh repo rename umai-mcp --repo erost/tabelog-mcp
gh repo edit erost/umai-mcp --description "MCP server for searching restaurants on tabelog.com (unofficial, personal use)"
git remote set-url origin git@github.com:erost/umai-mcp.git   # every local clone
```

What GitHub does on a rename:
- It redirects the web URLs, `git clone`/`fetch`/`push` and API calls from `erost/tabelog-mcp`
  to `erost/umai-mcp`.
- Issues, PRs (including open ones), branches, Actions history, Dependabot settings and secrets
  move with the repository.
- The redirect lasts until someone creates a new `erost/tabelog-mcp`, which must never happen.

What it does not do:
- It doesn't rename GHCR packages. None exist, so the first release simply publishes
  `ghcr.io/erost/umai-mcp`.
- It doesn't update hard-coded URLs in the code. This change does that.
- It doesn't rename local directories. Renaming the clone's folder is optional and done by hand.

*Alternative:* create a new repository and push to it. That loses issues, PRs and history links,
and gains nothing.

### D4. Package move: one `git mv`, then a mechanical rewrite

`git mv src/tabelog_mcp src/umai_mcp` keeps the file history. Then three rewrites:
- `tabelog_mcp` becomes `umai_mcp`;
- `tabelog-mcp` becomes `umai-mcp`, except in `tabelog.com`, archived changes and the
  `tabelog-access` capability name;
- `TABELOG_MCP_` becomes `UMAI_MCP_`.

These run over `src/`, `tests/`, `scripts/`, the build files, `README.md`, `AGENTS.md` and
`openspec/config.yaml`. After that, `uv lock` regenerates the lock for the new distribution name.
A final grep for `tabelog-mcp`, `tabelog_mcp` and `TABELOG_MCP` checks that only intended
mentions remain (task 3.3).

### D5. Settings prefix and server name are covered by tests, not specs

The existing specs don't specify the settings prefix or the MCP server name. Only the User-Agent
is in a spec, so it is the only spec delta. The prefix and the server name are covered by
`test_config.py`, `test_server.py` and the image smoke test, which reads `SERVER_NAME`.

### D6. README wording

- The title is `umai-mcp`, followed by "An unofficial MCP server to search restaurants on
  tabelog.com."
- A notice says: "Not affiliated with, endorsed by or sponsored by Kakaku.com, Inc. or Tabelog.
  食べログ and Tabelog are trademarks of Kakaku.com, Inc."
- The "Scope and fair use" section and the contact note for tabelog.com and Kakaku.com (#17)
  stay as they are.

## Risks / Trade-offs

- [A new `erost/tabelog-mcp` repository is created later, so the redirect breaks] → Recorded
  here and in #22. Nothing depends on the old URL once local remotes are updated.
- [A missed `TABELOG_MCP_` in a local `.env` or MCP client config] → Those settings silently
  fall back to defaults. That only affects the maintainer's setups. The README shows the new
  names.
- [A rename this broad hides an unrelated change in review] → The implementation PR contains
  only the rename. `git mv` plus rewrites keeps `git diff -M` readable.
- [`umai-mcp` becomes taken on PyPI before a release] → Publishing to PyPI isn't planned, and
  the image lives under `erost/`.
