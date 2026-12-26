"""Builds the MCP server and registers its tools (design D5)."""

from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any
from wsgiref.simple_server import WSGIServer

import anyio
import structlog
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from prometheus_client import start_http_server

from umai_mcp import __version__, metrics
from umai_mcp.app import AppContext
from umai_mcp.config import Settings
from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.catalogue_store import FILE_NAME as CATALOGUE_FILE
from umai_mcp.tabelog.catalogue_store import CatalogueStore
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.genre_store import FILE_NAME as GENRES_FILE
from umai_mcp.tabelog.genre_store import GenreStore
from umai_mcp.tabelog.genres import GenreCatalogue
from umai_mcp.tabelog.resolver import LocationResolver
from umai_mcp.tabelog.restaurants import RestaurantMemory
from umai_mcp.tools import genres, locations, point, restaurant_details, search

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)

SERVER_NAME = "umai-mcp"
INSTRUCTIONS = (
    "Search restaurants on tabelog.com. Places are named in Japanese: translate romaji "
    "(Ebisu station -> 恵比寿駅) and use find_locations when a name is ambiguous. "
    "get_restaurant_details gives one restaurant's page details, by id or URL from a search. "
    "A place by name (a station, area, city or town) uses search_restaurants; coordinates (the "
    "user's position, a landmark, an address) use search_around_point, whose genre names come "
    "from list_genres."
)


def create_server(
    settings: Settings,
    client_factory: Callable[[Settings], TabelogClient] = TabelogClient,
) -> MCPServer[AppContext]:
    """Create the MCP server with all tools registered.

    The server owns one `TabelogClient` and one location catalogue for its
    lifetime; tools reach them through `ctx.request_context.lifespan_context`.
    The catalogue is opened at startup, so an unusable `UMAI_MCP_DATA_DIR` stops
    the server before it serves anything. `client_factory` is for tests.
    """

    @asynccontextmanager
    async def lifespan(_server: MCPServer[AppContext]) -> AsyncGenerator[AppContext]:
        if settings.solver_mode == "off":
            log.warning(
                "solver.off",
                setting="UMAI_MCP_SOLVER_MODE",
                detail="no solver configured: searches needing a genre or a sort order "
                "are served without them",
            )
        store = CatalogueStore.open(settings.data_dir)
        genre_store = GenreStore.open(settings.data_dir)
        endpoint: WSGIServer | None = None
        try:
            endpoint = start_metrics(settings)
            async with client_factory(settings) as client, anyio.create_task_group() as tasks:

                def spawn(job: Callable[[], Coroutine[Any, Any, None]]) -> None:
                    tasks.start_soon(job)

                catalogue = GenreCatalogue.from_settings(client, genre_store, settings, spawn=spawn)
                if settings.data_dir is not None:
                    metrics.SERVER.stores = {
                        "catalogue": settings.data_dir / CATALOGUE_FILE,
                        "genres": settings.data_dir / GENRES_FILE,
                    }
                metrics.SERVER.tree_complete = lambda: catalogue.complete
                if settings.genre_mode == "startup":
                    catalogue.touch()  # the crawl runs in the background; tools answer meanwhile
                yield AppContext(
                    client=client,
                    catalogue=LocationCatalogue.from_settings(client, store, settings),
                    resolver=LocationResolver.from_settings(client, store, settings),
                    restaurants=RestaurantMemory.from_settings(settings),
                    genres=catalogue,
                    max_page=settings.search_max_page,
                )
                tasks.cancel_scope.cancel()  # a crawl in progress ends with the server
        finally:
            metrics.SERVER.stores = {}
            metrics.SERVER.tree_complete = None
            if endpoint is not None:
                endpoint.shutdown()
                endpoint.server_close()
            genre_store.close()
            store.close()

    server = MCPServer(
        name=SERVER_NAME,
        version=__version__,
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
    )
    search.register(server)
    locations.register(server)
    restaurant_details.register(server)
    point.register(server)
    genres.register(server)
    return server


def start_metrics(settings: Settings) -> WSGIServer | None:
    """Serve the metrics on `UMAI_MCP_METRICS_PORT`, if set and the transport is HTTP.

    On stdio the setting is ignored with a warning. A port that is taken fails startup.
    """
    if settings.metrics_port is None:
        return None
    if settings.transport != "streamable-http":
        log.warning(
            "metrics.ignored",
            setting="UMAI_MCP_METRICS_PORT",
            detail="metrics are served only with the streamable-http transport",
        )
        return None
    endpoint, _thread = start_http_server(
        settings.metrics_port, addr=settings.host, registry=metrics.REGISTRY
    )
    log.info("metrics.serving", port=settings.metrics_port)
    return endpoint


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """DNS-rebinding protection for the HTTP transport, always enabled (design D9)."""
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
    )
