"""Opt-in live check of the restaurant id lookup (`mise run test -m live`).

A bare id is turned into its page path through tabelog.com's own redirect, which is
not challenged: no solver is needed. Reading the page itself is challenged, so it
is not checked here. Never part of CI.
"""

import pytest

from umai_mcp.config import Settings
from umai_mcp.tabelog.client import TabelogClient
from umai_mcp.tabelog.errors import RestaurantNotFoundError
from umai_mcp.tabelog.restaurants import lookup_path

pytestmark = [pytest.mark.live, pytest.mark.anyio]

KNOWN_ID = "13009310"
KNOWN_PATH = "/tokyo/A1303/A130302/13009310/"
UNKNOWN_ID = "99999999"


async def test_a_known_id_leads_to_its_page() -> None:
    async with TabelogClient(Settings()) as client:
        assert await lookup_path(client, KNOWN_ID) == KNOWN_PATH


async def test_an_unknown_id_is_not_found() -> None:
    async with TabelogClient(Settings()) as client:
        with pytest.raises(RestaurantNotFoundError):
            await lookup_path(client, UNKNOWN_ID)
