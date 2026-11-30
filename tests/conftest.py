import os

import pytest


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only (the MCP SDK's runtime)."""
    return "asyncio"


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's TABELOG_MCP_* variables out of tests."""
    for name in os.environ:
        if name.startswith("TABELOG_MCP_"):
            monkeypatch.delenv(name)
