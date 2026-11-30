import httpx2
import pytest

from tabelog_mcp.tabelog.client import BASE_URL, create_client


@pytest.mark.anyio
async def test_client_targets_tabelog_with_identifying_headers() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, text="<html></html>")

    async with create_client(httpx2.MockTransport(handler)) as client:
        response = await client.get("/tokyo/rstLst/")

    assert response.status_code == 200
    [request] = requests
    assert str(request.url) == f"{BASE_URL}/tokyo/rstLst/"
    assert request.headers["user-agent"].startswith("tabelog-mcp/")
    assert request.headers["accept-language"].startswith("ja")


@pytest.mark.anyio
async def test_client_has_timeouts() -> None:
    async with create_client() as client:
        assert client.timeout.connect == 5.0
        assert client.timeout.read == 10.0
