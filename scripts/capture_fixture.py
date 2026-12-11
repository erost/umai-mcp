"""Save a tabelog.com page as an HTML test fixture.

    uv run python scripts/capture_fixture.py PATH NAME

Fetches PATH (e.g. `/tokyo/A1302/rstLst/udon/`) through `TabelogClient`, with
settings from the `TABELOG_MCP_*` environment (list pages are challenged, so set
`TABELOG_MCP_FLARESOLVERR_MODE=solve` and `_URL`), strips what no parser reads
(`<script>`, `<style>`, `<svg>`, `<iframe>`, `<noscript>`, and the GDPR consent
dialog that FlareSolverr's browser gets from an EU IP), blanks the login forms'
CSRF tokens (they belong to the solver's throwaway session), and writes
`tests/fixtures/html/NAME.html`.
"""

import sys
from pathlib import Path

import anyio
from selectolax.lexbor import LexborHTMLParser

from tabelog_mcp.config import Settings
from tabelog_mcp.log import configure_logging
from tabelog_mcp.tabelog.client import TabelogClient

FIXTURES = Path(__file__).parents[1] / "tests" / "fixtures" / "html"
STRIPPED_TAGS = ["script", "style", "svg", "iframe", "noscript"]
STRIPPED_SELECTORS = (".fc-consent-root",)
"""Injected by the solver's browser (Google Funding Choices), not part of the page."""


def strip_page(html: str) -> str:
    """Drop the tags no parser reads, keeping the document otherwise intact."""
    tree = LexborHTMLParser(html)
    tree.strip_tags(STRIPPED_TAGS)
    for selector in STRIPPED_SELECTORS:
        for node in tree.css(selector):
            node.decompose()
    for token in tree.css('input[name="authenticity_token"]'):
        token.attrs["value"] = ""
    return tree.html or ""


async def capture(path: str, name: str) -> Path:
    """Fetch `path` and write it as fixture `name`."""
    async with TabelogClient(Settings()) as client:
        page = await client.fetch_page(path)
    target = FIXTURES / f"{name}.html"
    await anyio.Path(target).write_text(strip_page(page.html) + "\n", encoding="utf-8")
    return target


def main() -> None:
    """Parse the command line and capture one fixture."""
    if len(sys.argv) != 3:  # noqa: PLR2004 - PATH and NAME
        sys.exit(__doc__)
    configure_logging()
    target = anyio.run(capture, sys.argv[1], sys.argv[2])
    print(f"wrote {target.relative_to(Path.cwd())} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
