"""Builds the MCP server. Tools are registered here as they are added (design D5)."""

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from tabelog_mcp import __version__
from tabelog_mcp.config import Settings

SERVER_NAME = "tabelog-mcp"


def create_server() -> MCPServer:
    """Create the MCP server with all tools registered."""
    return MCPServer(
        name=SERVER_NAME,
        version=__version__,
        instructions="Search restaurants on tabelog.com.",
    )


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """DNS-rebinding protection for the HTTP transport, always enabled (design D9)."""
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(settings.allowed_hosts),
        allowed_origins=list(settings.allowed_origins),
    )
