"""Builds the MCP server. Tools are registered here as they are added (design D5)."""

from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from tabelog_mcp import __version__
from tabelog_mcp.config import Settings
from tabelog_mcp.tabelog.client import TabelogClient

SERVER_NAME = "tabelog-mcp"


def create_server(
    settings: Settings,
    client_factory: Callable[[Settings], TabelogClient] = TabelogClient,
) -> MCPServer[TabelogClient]:
    """Create the MCP server with all tools registered.

    The server owns one `TabelogClient` for its lifetime; tools reach it through
    `ctx.request_context.lifespan_context`. `client_factory` is for tests.
    """

    @asynccontextmanager
    async def lifespan(_server: MCPServer[TabelogClient]) -> AsyncGenerator[TabelogClient]:
        async with client_factory(settings) as client:
            yield client

    return MCPServer(
        name=SERVER_NAME,
        version=__version__,
        instructions="Search restaurants on tabelog.com.",
        lifespan=lifespan,
    )


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """DNS-rebinding protection for the HTTP transport, always enabled (design D9)."""
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
    )
