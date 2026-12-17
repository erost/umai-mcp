"""What the server shares with every tool for its lifetime."""

from dataclasses import dataclass

from umai_mcp.tabelog.catalogue import LocationCatalogue
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.resolver import LocationResolver


@dataclass(frozen=True)
class AppContext:
    """The lifespan context: one tabelog.com client, catalogue and name resolver."""

    client: TabelogClient
    catalogue: LocationCatalogue
    resolver: LocationResolver
