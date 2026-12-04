import pytest

from tabelog_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidPathError,
    NetworkError,
    NotFoundError,
    TabelogError,
    UpstreamError,
)


@pytest.mark.parametrize(
    "error_type", [InvalidPathError, ChallengeBlockedError, NotFoundError, NetworkError]
)
def test_errors_name_the_path(error_type: type[TabelogError]) -> None:
    error = error_type("/tokyo/", "failed")

    assert isinstance(error, TabelogError)
    assert error.path == "/tokyo/"
    assert str(error) == "failed: /tokyo/"


def test_upstream_error_carries_status() -> None:
    error = UpstreamError("/tokyo/", 503)

    assert error.status == 503
    assert error.path == "/tokyo/"
    assert "503" in str(error)
    assert "/tokyo/" in str(error)
