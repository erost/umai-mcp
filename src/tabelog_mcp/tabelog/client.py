"""HTTP access to tabelog.com.

This is the only module that talks to the network: base URL, headers,
timeouts and (later) rate limiting live here (design D5).
"""

import httpx2

from tabelog_mcp import __version__

BASE_URL = "https://tabelog.com"
USER_AGENT = f"tabelog-mcp/{__version__} (+https://github.com/erost/tabelog-mcp)"
TIMEOUT = httpx2.Timeout(10.0, connect=5.0)


def create_client(transport: httpx2.AsyncBaseTransport | None = None) -> httpx2.AsyncClient:
    """Create the async client used for every Tabelog request.

    `transport` is for tests (`httpx2.MockTransport`); production code omits it.
    """
    return httpx2.AsyncClient(
        base_url=BASE_URL,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "ja,en;q=0.8"},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )
