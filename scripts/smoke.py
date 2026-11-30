"""Smoke-test a tabelog-mcp image over both transports.

Run with `mise run docker:smoke`; `IMAGE` selects the image (default
`tabelog-mcp:dev`). Uses the MCP SDK's own client, so the check follows
whatever protocol revision the SDK negotiates.
"""

import os
import subprocess
import sys

import anyio
from mcp import Client, StdioServerParameters

from tabelog_mcp.server import SERVER_NAME

IMAGE = os.environ.get("IMAGE", "tabelog-mcp:dev")
HTTP_STARTUP_SECONDS = 30
CONNECT_TIMEOUT_SECONDS = 60


class SmokeError(Exception):
    """The image did not behave like a healthy, tool-less tabelog-mcp server."""


async def check_server(target: str | StdioServerParameters, transport: str) -> None:
    """Connect, then require the expected server name and an empty tool list."""
    with anyio.fail_after(CONNECT_TIMEOUT_SECONDS):
        async with Client(target) as client:
            info = client.server_info
            tools = (await client.list_tools()).tools
    if info is None or info.name != SERVER_NAME:
        msg = f"{transport}: unexpected server info {info!r}"
        raise SmokeError(msg)
    if tools:
        msg = f"{transport}: expected no tools, got {[t.name for t in tools]}"
        raise SmokeError(msg)
    print(f"ok  {transport:<16} {info.name} {info.version}")


def docker(*args: str, check: bool = True) -> str:
    """Run a docker CLI command and return its stdout."""
    result = subprocess.run(["docker", *args], check=False, capture_output=True, text=True)  # noqa: S603, S607
    if check and result.returncode != 0:
        msg = f"`docker {' '.join(args)}` failed: {result.stderr.strip()}"
        raise SmokeError(msg)
    return result.stdout.strip()


async def smoke_http() -> None:
    """Run the image's default transport (Streamable HTTP) and connect over HTTP."""
    container = docker("run", "--detach", "--rm", "--publish", "127.0.0.1::8000", IMAGE)
    try:
        address = docker("port", container, "8000/tcp").splitlines()[0]
        url = f"http://{address}/mcp"
        last_error: Exception | None = None
        with anyio.move_on_after(HTTP_STARTUP_SECONDS):
            while True:
                try:
                    await check_server(url, "streamable-http")
                except SmokeError:
                    raise
                except Exception as error:  # noqa: BLE001 - server still starting
                    last_error = error
                    await anyio.sleep(0.5)
                else:
                    return
        msg = f"streamable-http: no healthy server at {url}: {last_error!r}"
        raise SmokeError(msg)
    finally:
        # Best effort: the container may already have exited (and been removed by --rm).
        docker("stop", container, check=False)


async def smoke_stdio() -> None:
    """Run the image with the stdio transport, as a local MCP client would."""
    params = StdioServerParameters(
        command="docker",
        args=["run", "--interactive", "--rm", "--env", "TABELOG_MCP_TRANSPORT=stdio", IMAGE],
    )
    await check_server(params, "stdio")


async def main() -> None:
    """Smoke-test both transports."""
    print(f"smoke-testing {IMAGE}")
    await smoke_http()
    await smoke_stdio()


if __name__ == "__main__":
    try:
        anyio.run(main)
    except SmokeError as error:
        sys.exit(f"FAIL {error}")
