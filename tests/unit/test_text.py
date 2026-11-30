import pytest

from tabelog_mcp.tabelog.text import normalize_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ＡＢＣ１２３", "ABC123"),  # full-width ASCII
        ("ｶﾞｽﾄ", "ガスト"),  # half-width katakana with dakuten
        ("￥３，０００～", "¥3,000~"),  # full-width price
        ("  東京　 駅\n", "東京 駅"),  # ideographic space and newlines
        ("plain ascii", "plain ascii"),
        ("", ""),
    ],
)
def test_normalize_text(raw: str, expected: str) -> None:
    assert normalize_text(raw) == expected
