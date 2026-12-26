"""What the server shares with every tool for its lifetime."""

from dataclasses import dataclass

from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.genres import GenreCatalogue
from umai_mcp.tabelog.resolver import LocationResolver
from umai_mcp.tabelog.restaurants import RestaurantMemory


@dataclass(frozen=True)
class AppContext:
    """The lifespan context: the tabelog.com client, catalogues, resolver and restaurant memory."""

    client: TabelogClient
    catalogue: LocationCatalogue
    resolver: LocationResolver
    restaurants: RestaurantMemory
    genres: GenreCatalogue
    max_page: int
    """The highest page of results a search may ask for."""
