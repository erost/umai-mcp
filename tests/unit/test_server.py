import os
from pathlib import Path

import anyio
import pytest
from mcp import Client
from structlog.testing import capture_logs

from umai_mcp import __version__
from umai_mcp.config import ConfigurationError, Settings
from umai_mcp.server import INSTRUCTIONS, SERVER_NAME, create_server, transport_security
from umai_mcp.tabelog.catalogue_store import FILE_NAME
from umai_mcp.tabelog.client import TabelogClient


@pytest.mark.anyio
async def test_server_connects_and_exposes_its_tools() -> None:
    async with Client(create_server(Settings())) as client:
        assert client.server_info is not None
        assert client.server_info.name == SERVER_NAME
        assert client.server_info.version == __version__
        result = await client.list_tools()

    assert sorted(tool.name for tool in result.tools) == [
        "find_locations",
        "get_restaurant_details",
        "list_genres",
        "search_around_point",
        "search_restaurants",
    ]


@pytest.mark.anyio
async def test_startup_creates_the_catalogue_in_the_data_dir(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"

    async with Client(create_server(Settings(data_dir=data_dir))):
        assert await anyio.Path(data_dir / FILE_NAME).is_file()


@pytest.mark.anyio
@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
async def test_an_unwritable_data_dir_stops_startup(tmp_path: Path) -> None:
    directory = anyio.Path(tmp_path)
    await directory.chmod(0o500)
    try:
        with pytest.raises(ConfigurationError, match="UMAI_MCP_DATA_DIR"):
            async with Client(create_server(Settings(data_dir=tmp_path / "data"))):
                pass
    finally:
        await directory.chmod(0o700)


@pytest.mark.anyio
async def test_server_owns_the_tabelog_client() -> None:
    created: list[TabelogClient] = []

    def factory(settings: Settings) -> TabelogClient:
        client = TabelogClient(settings)
        created.append(client)
        return client

    async with Client(create_server(Settings(), factory)):
        [client] = created
        assert not client.is_closed

    assert client.is_closed


@pytest.mark.anyio
async def test_startup_warns_once_without_a_solver(capsys: pytest.CaptureFixture[str]) -> None:
    with capture_logs() as logs:
        async with Client(create_server(Settings(solver_mode="off"))):
            pass

    warnings = [entry for entry in logs if entry["event"] == "solver.off"]
    assert len(warnings) == 1
    assert warnings[0]["log_level"] == "warning"
    assert warnings[0]["setting"] == "UMAI_MCP_SOLVER_MODE"
    assert capsys.readouterr().out == ""


@pytest.mark.anyio
async def test_startup_does_not_warn_with_a_solver() -> None:
    settings = Settings.model_validate({"solver_mode": "solve", "solver_url": "http://solver:8191"})

    with capture_logs() as logs:
        async with Client(create_server(settings)):
            pass

    assert [entry for entry in logs if entry["event"] == "solver.off"] == []


def test_transport_security_is_always_enabled() -> None:
    settings = Settings(allowed_hosts=["mcp.example.com"], allowed_origins=["https://app.example"])

    security = transport_security(settings)

    assert security.enable_dns_rebinding_protection
    assert security.allowed_hosts == ["mcp.example.com"]
    assert security.allowed_origins == ["https://app.example"]


def test_the_instructions_route_between_the_searches() -> None:
    instructions = " ".join(INSTRUCTIONS.split())

    for fact in ("search_restaurants", "search_around_point", "list_genres", "coordinates"):
        assert fact in instructions
    assert "A place by name" in instructions
    for word in ("cloudflare", "solver", "challenge"):
        assert word not in instructions.lower()
