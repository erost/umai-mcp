# Tasks

## 1. The check

- [x] 1.1 `main()` stops with a `ConfigurationError` naming `UMAI_MCP_DATA_DIR` and its purpose when `data_dir` is `None`, reported as one stderr line and a non-zero exit, no traceback, nothing on stdout; `Settings` turns an empty or blank value into `None`
- [x] 1.2 Tests: no directory and an empty value, run through the entry point over both transports (stdio and streamable-http: one line, no traceback, nothing on stdout, nothing written in the working directory); a directory; an unwritable one stays as today

## 2. Settings, docs and tooling

- [x] 2.1 `config.py`: the setting's description says it is required
- [x] 2.2 README: the settings table (required, no default; `/data` in the image) and the run examples for source and for an MCP client's command
- [x] 2.3 `mise.toml`: `mise run run` uses a local, git-ignored data directory; AGENTS.md if it describes the optional mode
- [x] 2.4 Check that `docker:smoke` and `compose:config` still pass without changes
