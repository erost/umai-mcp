import os

import pytest


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only (the MCP SDK's runtime)."""
    return "asyncio"


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's UMAI_MCP_* variables out of tests."""
    for name in os.environ:
        if name.startswith("UMAI_MCP_"):
            monkeypatch.delenv(name)
    # The crawl would send requests that tests of other things do not expect; tests of the
    # startup mode ask for it with `Settings(genre_mode="startup")`.
    monkeypatch.setenv("UMAI_MCP_GENRE_MODE", "lazy")
