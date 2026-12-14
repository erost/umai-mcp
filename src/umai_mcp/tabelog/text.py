"""Text normalisation shared by all parsers."""

import unicodedata


def normalize_text(text: str) -> str:
    """Return `text` NFKC-normalised with whitespace collapsed.

    NFKC folds full-width ASCII (`ＡＢＣ１２３`) and half-width katakana (`ｶﾞｽﾄ`)
    into their canonical forms; runs of whitespace, including the ideographic
    space, become one ASCII space.
    """
    return " ".join(unicodedata.normalize("NFKC", text).split())
