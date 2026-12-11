import pytest

from tabelog_mcp.tabelog.errors import (
    ChallengeBlockedError,
    InvalidPathError,
    InvalidQueryError,
    NetworkError,
    NotFoundError,
    ParseError,
    TabelogError,
    UpstreamError,
)


@pytest.mark.parametrize(
    "error_type",
    [
        InvalidPathError,
        ChallengeBlockedError,
        NotFoundError,
        NetworkError,
        InvalidQueryError,
        ParseError,
    ],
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


def test_invalid_query_error_describes_the_query() -> None:
    error = InvalidQueryError("prefecture=tokio", "invalid search query")

    assert isinstance(error, TabelogError)
    assert str(error) == "invalid search query: prefecture=tokio"
