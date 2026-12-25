"""Entry point: `umai-mcp` or `python -m umai_mcp`."""

import structlog

from umai_mcp.config import ConfigurationError, Settings, require_data_dir
from umai_mcp.log import configure_logging
from umai_mcp.server import create_server, transport_security

CONFIGURATION_ERROR_EXIT_STATUS = 2
log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


def main() -> None:
    """Run the server with the transport chosen by `UMAI_MCP_TRANSPORT`."""
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format)
    try:
        require_data_dir(settings)
    except ConfigurationError as error:
        # One line on stderr and a status, before the server exists: no traceback on any transport.
        log.error("startup.failed", detail=str(error))  # noqa: TRY400  (no traceback, by design)
        raise SystemExit(CONFIGURATION_ERROR_EXIT_STATUS) from None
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
