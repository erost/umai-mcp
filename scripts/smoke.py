"""Smoke-test a umai-mcp image over both transports.

Run with `mise run docker:smoke`. `IMAGE` selects the image (default
`umai-mcp:dev`) and `PLATFORM` optionally selects its platform (for
example `linux/arm64`, run under emulation). Uses the MCP SDK's own client,
so the check follows whatever protocol revision the SDK negotiates.
"""

import http.client
import os
import subprocess
import sys
import time

import anyio
from mcp import Client, StdioServerParameters

from umai_mcp.server import SERVER_NAME

IMAGE = os.environ.get("IMAGE", "umai-mcp:dev")
PLATFORM = os.environ.get("PLATFORM", "")
HTTP_STARTUP_SECONDS = 30
HTTP_ATTEMPT_SECONDS = 5
STDIO_SECONDS = 60
STOP_SECONDS = 5
SIGKILL_EXIT = 137
NAME_PREFIX = f"umai-mcp-smoke-{os.getpid()}"
EXPECTED_TOOLS = [
    "find_locations",
    "get_restaurant_details",
    "list_genres",
    "search_around_point",
    "search_restaurants",
]
CATALOGUE = "/data/catalogue.sqlite3"
GENRES = "/data/genres.sqlite3"
METRICS_PORT = 9100
LAZY = "UMAI_MCP_GENRE_MODE=lazy"
"""The smoke tests learn nothing from tabelog.com: the genre crawl waits for a genre use."""


class SmokeError(Exception):
    """The image did not behave like a healthy umai-mcp server."""


async def check_server(target: str | StdioServerParameters, transport: str) -> None:
    """Connect, then require the expected server name and tools."""
    async with Client(target) as client:
        info = client.server_info
        tools = (await client.list_tools()).tools
    if info is None or info.name != SERVER_NAME:
        msg = f"{transport}: unexpected server info {info!r}"
        raise SmokeError(msg)
    names = sorted(tool.name for tool in tools)
    if names != EXPECTED_TOOLS:
        msg = f"{transport}: expected tools {EXPECTED_TOOLS}, got {names}"
        raise SmokeError(msg)
    print(f"ok  {transport:<16} {info.name} {info.version}")


def docker(*args: str, check: bool = True) -> str:
    """Run a docker CLI command and return its stdout."""
    result = subprocess.run(["docker", *args], check=False, capture_output=True, text=True)  # noqa: S603, S607
    if check and result.returncode != 0:
        msg = f"`docker {' '.join(args)}` failed: {result.stderr.strip()}"
        raise SmokeError(msg)
    return result.stdout.strip()


def run_args(name: str) -> list[str]:
    """`docker run` options shared by both transports."""
    platform = ["--platform", PLATFORM] if PLATFORM else []
    return ["--name", name, *platform]


def remove(name: str, *, show_logs: bool) -> None:
    """Remove a container, printing its logs first when the check failed."""
    if show_logs:
        logs = subprocess.run(  # noqa: S603
            ["docker", "logs", name],  # noqa: S607
            check=False,
            capture_output=True,
            text=True,
        )
        print(f"--- logs of {name} ---\n{logs.stdout}{logs.stderr}", file=sys.stderr)
    docker("rm", "--force", name, check=False)


def scrape_metrics(address: str) -> None:
    """Read the metrics endpoint: it must answer on its own port with the store sizes."""
    host, _, port = address.rpartition(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=HTTP_ATTEMPT_SECONDS)
    try:
        connection.request("GET", "/metrics")
        text = connection.getresponse().read().decode()
    finally:
        connection.close()
    if 'umai_mcp_store_size_bytes{store="catalogue"}' not in text:
        msg = f"the metrics endpoint answered without the store sizes:\n{text[:500]}"
        raise SmokeError(msg)
    print(f"ok  {'metrics':<16} served on port {METRICS_PORT}")


async def smoke_http() -> None:
    """Run the image's default transport (Streamable HTTP) and connect over HTTP.

    A temporary volume on /data must receive the location catalogue at startup.
    """
    name = f"{NAME_PREFIX}-http"
    volume = docker("volume", "create", f"{NAME_PREFIX}-data")
    # No --rm: if the server dies, its logs must still be readable.
    docker(
        "run",
        "--detach",
        *run_args(name),
        "--publish",
        "127.0.0.1::8000",
        "--publish",
        f"127.0.0.1::{METRICS_PORT}",
        "--env",
        f"UMAI_MCP_METRICS_PORT={METRICS_PORT}",
        "--volume",
        f"{volume}:/data",
        "--env",
        LAZY,
        IMAGE,
    )
    ok = False
    try:
        address = docker("port", name, "8000/tcp").splitlines()[0]
        url = f"http://{address}/mcp"
        last_error: Exception | None = None
        with anyio.move_on_after(HTTP_STARTUP_SECONDS):
            while True:
                try:
                    with anyio.fail_after(HTTP_ATTEMPT_SECONDS):
                        await check_server(url, "streamable-http")
                except SmokeError:
                    raise
                except Exception as error:  # noqa: BLE001 - server still starting
                    last_error = error
                    await anyio.sleep(0.5)
                else:
                    docker("exec", name, "test", "-s", CATALOGUE)
                    docker("exec", name, "test", "-s", GENRES)
                    print(f"ok  {'data volume':<16} {CATALOGUE} and {GENRES} written")
                    scrape_metrics(docker("port", name, f"{METRICS_PORT}/tcp").splitlines()[0])
                    ok = True
                    return
        msg = (
            f"streamable-http: no healthy server at {url} "
            f"after {HTTP_STARTUP_SECONDS}s: {last_error!r}"
        )
        raise SmokeError(msg)
    finally:
        remove(name, show_logs=not ok)
        docker("volume", "rm", "--force", volume, check=False)


async def smoke_stdio() -> None:
    """Run the image with the stdio transport, as a local MCP client would."""
    name = f"{NAME_PREFIX}-stdio"
    params = StdioServerParameters(
        command="docker",
        args=[
            "run",
            "--interactive",
            *run_args(name),
            "--env",
            "UMAI_MCP_TRANSPORT=stdio",
            "--env",
            LAZY,
            IMAGE,
        ],
    )
    ok = False
    try:
        with anyio.fail_after(STDIO_SECONDS):
            await check_server(params, "stdio")
        ok = True
    finally:
        # Killing the docker CLI does not reliably stop the container; remove it by name.
        remove(name, show_logs=not ok)


def smoke_shutdown(transport: str) -> None:
    """`docker stop` must end the server with SIGTERM, not time out into SIGKILL."""
    name = f"{NAME_PREFIX}-stop-{transport}"
    env = f"UMAI_MCP_TRANSPORT={transport}"
    docker("run", "--detach", "--interactive", *run_args(name), "--env", env, "--env", LAZY, IMAGE)
    ok = False
    try:
        time.sleep(2)  # let the interpreter start and install its handlers
        docker("stop", "--time", str(STOP_SECONDS), name)
        code = docker("inspect", "--format", "{{.State.ExitCode}}", name)
        if code == str(SIGKILL_EXIT):
            msg = f"{transport}: ignored SIGTERM and was killed after {STOP_SECONDS}s"
            raise SmokeError(msg)
        ok = True
        print(f"ok  {transport:<16} stops on SIGTERM (exit {code})")
    finally:
        remove(name, show_logs=not ok)


async def main() -> None:
    """Smoke-test both transports."""
    print(f"smoke-testing {IMAGE}{f' ({PLATFORM})' if PLATFORM else ''}")
    await smoke_http()
    await smoke_stdio()
    for transport in ("streamable-http", "stdio"):
        smoke_shutdown(transport)


if __name__ == "__main__":
    try:
        anyio.run(main)
    except (SmokeError, TimeoutError) as error:
        sys.exit(f"FAIL {error!r}")
