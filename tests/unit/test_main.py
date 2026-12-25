import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

from umai_mcp import __main__ as entry
from umai_mcp.config import ConfigurationError, Settings, require_data_dir

TRANSPORTS: Final = ("stdio", "streamable-http")


def run_entry_point(
    cwd: Path, transport: str, data_dir: str | None, *, timeout: float = 30
) -> subprocess.CompletedProcess[str]:
    """Run `python -m umai_mcp` as a client would, with a clean environment."""
    env = {"PATH": os.environ["PATH"], "UMAI_MCP_TRANSPORT": transport}
    if data_dir is not None:
        env["UMAI_MCP_DATA_DIR"] = data_dir
    return subprocess.run(
        [sys.executable, "-m", "umai_mcp"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        stdin=subprocess.DEVNULL,
    )


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("data_dir", [None, "", "   "], ids=["unset", "empty", "blank"])
def test_without_a_data_dir_the_server_stops_with_one_line(
    tmp_path: Path, transport: str, data_dir: str | None
) -> None:
    result = run_entry_point(tmp_path, transport, data_dir)

    assert result.returncode == 2
    assert result.stdout == ""
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1
    assert "Traceback" not in result.stderr
    assert "UMAI_MCP_DATA_DIR" in lines[0]
    assert "what it learns" in lines[0]
    assert json.loads(lines[0])["event"] == "startup.failed"
    assert list(tmp_path.iterdir()) == []  # nothing written to the working directory


def test_the_message_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="UMAI_MCP_DATA_DIR is required"):
        require_data_dir(Settings())


def test_a_data_dir_is_returned(tmp_path: Path) -> None:
    assert require_data_dir(Settings(data_dir=tmp_path)) == tmp_path


class FakeServer:
    def __init__(self) -> None:
        self.runs: list[str] = []

    def run(self, transport: str, **_options: object) -> None:
        self.runs.append(transport)


def test_with_a_data_dir_the_server_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = FakeServer()

    def build(_settings: Settings) -> FakeServer:
        return server

    monkeypatch.setenv("UMAI_MCP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(entry, "create_server", build)

    entry.main()

    assert server.runs == ["stdio"]


def test_main_exits_before_building_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UMAI_MCP_DATA_DIR", raising=False)

    def fail(_settings: Settings) -> None:
        pytest.fail("the server must not be built without a data directory")

    monkeypatch.setattr(entry, "create_server", fail)

    with pytest.raises(SystemExit) as exit_info:
        entry.main()

    assert exit_info.value.code == entry.CONFIGURATION_ERROR_EXIT_STATUS
