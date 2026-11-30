import pytest
from mcp import Client

from tabelog_mcp import __version__
from tabelog_mcp.config import Settings
from tabelog_mcp.server import SERVER_NAME, create_server, transport_security


@pytest.mark.anyio
async def test_server_connects_and_exposes_no_tools() -> None:
    async with Client(create_server()) as client:
        assert client.server_info is not None
        assert client.server_info.name == SERVER_NAME
        assert client.server_info.version == __version__
        result = await client.list_tools()

    assert result.tools == []


def test_transport_security_is_always_enabled() -> None:
    settings = Settings(allowed_hosts=["mcp.example.com"], allowed_origins=["https://app.example"])

    security = transport_security(settings)

    assert security.enable_dns_rebinding_protection
    assert security.allowed_hosts == ["mcp.example.com"]
    assert security.allowed_origins == ["https://app.example"]
