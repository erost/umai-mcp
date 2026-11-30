# tabelog-mcp

An [MCP](https://modelcontextprotocol.io) server to search restaurants on [tabelog.com](https://tabelog.com).

> Early stage: the server runs but exposes no tools yet.

## Run with Docker

Released images are published to GHCR from version tags (`X.Y.Z` and `X.Y`; there is no `latest`).

Streamable HTTP (the image default) on `http://localhost:8000/mcp`:

```sh
docker run --rm -p 127.0.0.1:8000:8000 ghcr.io/erost/tabelog-mcp:0.1.0
```

stdio, for MCP clients that launch the server themselves:

```json
{
  "mcpServers": {
    "tabelog": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "-e", "TABELOG_MCP_TRANSPORT=stdio", "ghcr.io/erost/tabelog-mcp:0.1.0"]
    }
  }
}
```

### Configuration

| Variable | Default | |
|---|---|---|
| `TABELOG_MCP_TRANSPORT` | `stdio` (`streamable-http` in the image) | `stdio` or `streamable-http` |
| `TABELOG_MCP_HOST` / `TABELOG_MCP_PORT` | `127.0.0.1` / `8000` (`0.0.0.0` in the image) | HTTP bind address |
| `TABELOG_MCP_ALLOWED_HOSTS` | `["localhost:*","127.0.0.1:*","[::1]:*"]` | JSON list of accepted `Host` headers |
| `TABELOG_MCP_ALLOWED_ORIGINS` | `["http://localhost:*",...]` | JSON list of accepted `Origin` headers |
| `TABELOG_MCP_LOG_LEVEL` | `INFO` | |
| `TABELOG_MCP_LOG_FORMAT` | `auto` | `auto`, `json` or `console` (logs go to stderr) |

When exposing the HTTP transport under another hostname, add it to `TABELOG_MCP_ALLOWED_HOSTS`.

## Development

Requires [mise](https://mise.jdx.dev) and Docker.

```sh
mise install        # pinned toolchain (Python, uv, ...)
mise run setup      # dependencies + git pre-commit hook
mise run check      # lint, typecheck, tests
mise run docker:build && mise run docker:smoke
```

See [AGENTS.md](AGENTS.md) for the stack, conventions and all tasks.

## Releasing

1. Bump `version` in `pyproject.toml` in a pull request and merge it.
2. Optionally dry-run the checks first: `TAG=v0.1.0 COMMIT=origin/main mise run release:verify`.
3. Tag the merge commit and push the tag: `git tag v0.1.0 && git push origin v0.1.0`.
4. The `release` workflow verifies the tag, builds and smoke-tests the image for each platform, and only then publishes it to GHCR.

## License

[Apache-2.0](LICENSE)
