"""Entry point: `tabelog-mcp` or `python -m tabelog_mcp`."""

from tabelog_mcp.config import Settings
from tabelog_mcp.log import configure_logging
from tabelog_mcp.server import create_server, transport_security


def main() -> None:
    """Run the server with the transport chosen by `TABELOG_MCP_TRANSPORT`."""
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format)
    server = create_server(settings)
    match settings.transport:
        case "stdio":
            server.run("stdio")
        case "streamable-http":
            server.run(
                "streamable-http",
                host=settings.host,
                port=settings.port,
                transport_security=transport_security(settings),
            )


if __name__ == "__main__":
    main()
