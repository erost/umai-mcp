"""Structured logging.

Everything goes to stderr: with the stdio transport, stdout carries the
JSON-RPC stream and any stray output would corrupt it (design D10).
"""

import logging
import sys

import structlog

from tabelog_mcp.config import LogFormat, LogLevel


def configure_logging(level: LogLevel = "INFO", log_format: LogFormat = "auto") -> None:
    """Configure structlog and the stdlib root logger to write to stderr."""
    stream = sys.stderr
    use_json = log_format == "json" or (log_format == "auto" and not stream.isatty())
    renderer: structlog.typing.Processor = (
        structlog.processors.JSONRenderer() if use_json else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.dict_tracebacks if use_json else structlog.dev.set_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelNamesMapping()[level]),
        logger_factory=structlog.PrintLoggerFactory(file=stream),
        cache_logger_on_first_use=False,
    )
    # Libraries (MCP SDK, uvicorn) log through the stdlib: send them to stderr too.
    logging.basicConfig(
        level=level, stream=stream, format="%(levelname)s %(name)s: %(message)s", force=True
    )
