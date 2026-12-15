import os
from pathlib import Path

import anyio
import pytest
from mcp import Client

from umai_mcp import __version__
from umai_mcp.config import ConfigurationError, Settings
from umai_mcp.server import SERVER_NAME, create_server, transport_security
from umai_mcp.tabelog.catalogue_store import FILE_NAME
from umai_mcp.tabelog.client import TabelogClient


@pytest.mark.anyio
async def test_server_connects_and_exposes_its_tools() -> None:
    async with Client(create_server(Settings())) as client:
        assert client.server_info is not None
        assert client.server_info.name == SERVER_NAME
        assert client.server_info.version == __version__
        result = await client.list_tools()

    assert sorted(tool.name for tool in result.tools) == ["find_locations", "search_restaurants"]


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


def test_transport_security_is_always_enabled() -> None:
    settings = Settings(allowed_hosts=["mcp.example.com"], allowed_origins=["https://app.example"])

    security = transport_security(settings)

    assert security.enable_dns_rebinding_protection
    assert security.allowed_hosts == ["mcp.example.com"]
    assert security.allowed_origins == ["https://app.example"]
