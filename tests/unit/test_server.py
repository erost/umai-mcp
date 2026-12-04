import pytest
from mcp import Client

from tabelog_mcp import __version__
from tabelog_mcp.config import Settings
from tabelog_mcp.server import SERVER_NAME, create_server, transport_security
from tabelog_mcp.tabelog.client import TabelogClient


@pytest.mark.anyio
async def test_server_connects_and_exposes_no_tools() -> None:
    async with Client(create_server(Settings())) as client:
        assert client.server_info is not None
        assert client.server_info.name == SERVER_NAME
        assert client.server_info.version == __version__
        result = await client.list_tools()

    assert result.tools == []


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
