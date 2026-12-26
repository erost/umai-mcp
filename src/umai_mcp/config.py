"""Runtime configuration, read from `UMAI_MCP_*` environment variables."""

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, HttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

type Transport = Literal["stdio", "streamable-http"]
type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
type LogFormat = Literal["auto", "json", "console"]
type SolverMode = Literal["off", "solve", "reuse"]
type GenreMode = Literal["startup", "lazy"]

SEARCH_MAX_PAGE = 60
"""How many pages of results tabelog.com serves for one search (1,200 restaurants)."""

LOCAL_HOSTS = ["localhost:*", "127.0.0.1:*", "[::1]:*"]
LOCAL_ORIGINS = ["http://localhost:*", "http://127.0.0.1:*", "http://[::1]:*"]


class ConfigurationError(Exception):
    """A setting is valid on its own but unusable at startup (e.g. an unwritable directory)."""


class Settings(BaseSettings):
    """Server settings.

    List values are read from the environment as JSON, for example
    `UMAI_MCP_ALLOWED_HOSTS='["mcp.example.com"]'`.
    """

    model_config = SettingsConfigDict(env_prefix="UMAI_MCP_", frozen=True)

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

    solver_mode: SolverMode = "off"
    """What to do when tabelog.com answers with a Cloudflare challenge.

    `off` fails the fetch, `solve` retries it through the solver, and `reuse`
    also replays the clearance the solver returns on later requests.
    """

    solver_url: HttpUrl | None = None
    """Solver endpoint, e.g. `http://solver:8191`. Required unless mode is `off`."""

    solver_timeout: float = Field(default=60.0, gt=0)
    """Seconds the solver may spend solving one challenge."""

    request_interval: float = Field(default=3.0, ge=1)
    """Minimum seconds between the start of two requests to tabelog.com."""

    cache_ttl: float = Field(default=600.0, ge=0)
    """Seconds a fetched page is served from memory; `0` disables the cache."""

    restaurant_cache_ttl: float = Field(default=43_200.0, ge=0)
    """Seconds a restaurant's details, and the summaries searches list, stay in memory (12 hours).

    `0` keeps nothing: `get_restaurant_details` then never answers from a search.
    """

    search_max_page: int = Field(default=SEARCH_MAX_PAGE, ge=1, le=SEARCH_MAX_PAGE)
    """The highest page of results a search may ask for: 60, which is all tabelog.com serves.

    It can be lowered, not raised: a page past 60 is an error page on the site.
    """

    data_dir: Path | None = None
    """Directory for data kept across restarts (the location catalogue).

    Required by the server: the entry point stops without it (`require_data_dir`).
    An empty value counts as unset. The container image sets `/data`.
    """

    catalogue_max_age: float = Field(default=2_592_000.0, ge=0)
    """Seconds a location list, or a name's suggestions, stays current (30 days).

    After that, it is fetched again when a lookup needs it. `0` makes every
    list stale, so the catalogue never rejects a search locally.
    """

    genre_mode: GenreMode = "startup"
    """When the genre tree is learnt: `startup` crawls in the background when the server starts
    (if a list is missing or stale), `lazy` waits for the first genre search or `list_genres`.
    There is no `off`: the crawl is the only way to learn the tree.
    """

    genre_max_age: float = Field(default=15_552_000.0, ge=0)
    """Seconds a genre list stays current (180 days), from its fetch, not renewed by use.

    A stale list is still used and is fetched again in the background.
    """

    genre_retry_interval: float = Field(default=1_800.0, ge=1_800)
    """Seconds before a genre list that failed is tried again, and only when a genre search or
    `list_genres` call asks for it: 30 minutes, which is also the lowest value allowed.
    """

    metrics_port: int | None = Field(default=None, ge=1, le=65535)
    """Port of the Prometheus metrics endpoint, on the host's bind address, with the
    `streamable-http` transport. Unset (the default) serves no metrics.
    """

    @field_validator("data_dir", mode="before")
    @classmethod
    def _empty_data_dir_is_unset(cls, value: object) -> object:
        """Read an empty or blank value as unset: it would otherwise be the working directory."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _solver_settings_agree(self) -> Self:
        if self.solver_mode != "off" and self.solver_url is None:
            msg = f"solver_mode={self.solver_mode!r} requires solver_url"
            raise ValueError(msg)
        if self.solver_mode == "off" and self.solver_url is not None:
            msg = "solver_url is set but solver_mode is 'off'; set the mode too"
            raise ValueError(msg)
        return self


def require_data_dir(settings: Settings) -> Path:
    """Return the data directory, or raise `ConfigurationError` when it is not set.

    The server keeps what it learns there across restarts; there is no default, so
    the data never lands in a place the user did not choose.
    """
    if settings.data_dir is None:
        msg = (
            "UMAI_MCP_DATA_DIR is required: set it to a directory where the server keeps "
            "what it learns across restarts (the container image uses /data)"
        )
        raise ConfigurationError(msg)
    return settings.data_dir
