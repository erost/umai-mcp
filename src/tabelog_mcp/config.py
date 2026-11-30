"""Runtime configuration, read from `TABELOG_MCP_*` environment variables."""

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

type Transport = Literal["stdio", "streamable-http"]
type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
type LogFormat = Literal["auto", "json", "console"]

LOCAL_HOSTS = ["localhost:*", "127.0.0.1:*", "[::1]:*"]
LOCAL_ORIGINS = ["http://localhost:*", "http://127.0.0.1:*", "http://[::1]:*"]


class Settings(BaseSettings):
    """Server settings.

    List values are read from the environment as JSON, for example
    `TABELOG_MCP_ALLOWED_HOSTS='["mcp.example.com"]'`.
    """

    model_config = SettingsConfigDict(env_prefix="TABELOG_MCP_", frozen=True)

    transport: Transport = "stdio"
    """`stdio` for local clients, `streamable-http` for networked use."""

    host: str = "127.0.0.1"
    """Bind address for the Streamable HTTP transport."""

    port: int = Field(default=8000, ge=1, le=65535)
    """Bind port for the Streamable HTTP transport."""

    allowed_hosts: list[str] = Field(default_factory=lambda: list(LOCAL_HOSTS))
    """`Host` header values accepted over HTTP (DNS-rebinding protection).

    `host:*` matches any port.
    """

    allowed_origins: list[str] = Field(default_factory=lambda: list(LOCAL_ORIGINS))
    """`Origin` header values accepted over HTTP. `origin:*` matches any port."""

    log_level: LogLevel = "INFO"
    log_format: LogFormat = "auto"
    """`auto` renders JSON unless stderr is a terminal."""
