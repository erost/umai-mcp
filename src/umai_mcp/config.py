"""Runtime configuration, read from `UMAI_MCP_*` environment variables."""

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, HttpUrl, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

type Transport = Literal["stdio", "streamable-http"]
type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
type LogFormat = Literal["auto", "json", "console"]
type SolverMode = Literal["off", "solve", "reuse"]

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

    data_dir: Path | None = None
    """Directory for data kept across restarts (the location catalogue).

    Unset keeps it in memory only. The container image sets `/data`.
    """

    catalogue_max_age: float = Field(default=2_592_000.0, ge=0)
    """Seconds a location page's list of places stays current (30 days).

    After that, the page is fetched again when a lookup needs it. `0` makes every
    list stale, so the catalogue never rejects a search locally.
    """

    catalogue_fetch_budget: int = Field(default=5, ge=0)
    """Most location pages one name lookup may read that the catalogue hasn't listed recently.

    A name lookup (`find_locations` with a name, or `search_restaurants` with a
    location name) that doesn't find an exact match among known locations walks
    down the prefecture's tree: prefecture page, then area pages, then sub-area
    pages, starting with branches whose names share a part with the query
    (渋谷・恵比寿・代官山 for 恵比寿駅). Each page whose list of places is missing
    or older than `catalogue_max_age` counts against this budget; pages listed
    recently are read from the catalogue and cost nothing.

    - Cost: requests are paced by `request_interval`, so a lookup can add up to
      budget × interval seconds (5 × 3 s = 15 s by default). A station usually
      takes 3 pages from an empty catalogue: prefecture, area, sub-area.
    - Exhausted: the lookup stops and returns the closest matches found so far,
      marked incomplete; a search by name with no match at all fails as "not
      found" and suggests browsing with `find_locations`.
    - `0`: names resolve only against what the catalogue already knows, with no
      request to tabelog.com.

    Not counted: browsing with `find_locations` by parent (at most one page per
    call), searches by codes, and the restaurant list page a search fetches.
    """

    @model_validator(mode="after")
    def _solver_settings_agree(self) -> Self:
        if self.solver_mode != "off" and self.solver_url is None:
            msg = f"solver_mode={self.solver_mode!r} requires solver_url"
            raise ValueError(msg)
        if self.solver_mode == "off" and self.solver_url is not None:
            msg = "solver_url is set but solver_mode is 'off'; set the mode too"
            raise ValueError(msg)
        return self
