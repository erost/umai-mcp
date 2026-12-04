"""Runtime configuration, read from `TABELOG_MCP_*` environment variables."""

from typing import Literal, Self

from pydantic import Field, HttpUrl, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

type Transport = Literal["stdio", "streamable-http"]
type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
type LogFormat = Literal["auto", "json", "console"]
type SolverMode = Literal["off", "solve", "reuse"]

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

    flaresolverr_mode: SolverMode = "off"
    """What to do when tabelog.com answers with a Cloudflare challenge.

    `off` fails the fetch, `solve` retries it through FlareSolverr, and `reuse`
    also replays the clearance FlareSolverr returns on later requests.
    """

    flaresolverr_url: HttpUrl | None = None
    """FlareSolverr endpoint, e.g. `http://flaresolverr:8191`. Required unless mode is `off`."""

    flaresolverr_timeout: float = Field(default=60.0, gt=0)
    """Seconds FlareSolverr may spend solving one challenge."""

    request_interval: float = Field(default=3.0, ge=1)
    """Minimum seconds between the start of two requests to tabelog.com."""

    cache_ttl: float = Field(default=600.0, ge=0)
    """Seconds a fetched page is served from memory; `0` disables the cache."""

    @model_validator(mode="after")
    def _solver_settings_agree(self) -> Self:
        if self.flaresolverr_mode != "off" and self.flaresolverr_url is None:
            msg = f"flaresolverr_mode={self.flaresolverr_mode!r} requires flaresolverr_url"
            raise ValueError(msg)
        if self.flaresolverr_mode == "off" and self.flaresolverr_url is not None:
            msg = "flaresolverr_url is set but flaresolverr_mode is 'off'; set the mode too"
            raise ValueError(msg)
        return self
