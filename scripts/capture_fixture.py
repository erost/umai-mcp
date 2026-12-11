"""Capture a tabelog.com page and turn it into a synthetic HTML test fixture.

    uv run python scripts/capture_fixture.py PATH NAME [--items N] [--total N] [--seed N]
        [--name FORMAT]

Fetches PATH (e.g. `/tokyo/A1302/rstLst/udon/`) through `TabelogClient`, with
settings from the `TABELOG_MCP_*` environment (list pages are challenged, so a
solver must be configured). The real page is saved, with `<script>`, `<style>`,
`<svg>`, `<iframe>`, `<noscript>`, the solver browser's consent dialog and CSRF
tokens stripped, to `tests/fixtures/raw/NAME.html`. That folder is gitignored:
real pages are never committed. `synthesize_fixture.py` then writes the
committed fixture `tests/fixtures/html/NAME.html`; the options are its options.
"""

import argparse

import anyio
from selectolax.lexbor import LexborHTMLParser
from synthesize_fixture import RAW, ROOT, add_options, options_from, write_fixture

from tabelog_mcp.config import Settings
from tabelog_mcp.log import configure_logging
from tabelog_mcp.tabelog.client import TabelogClient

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


async def capture(path: str, name: str) -> None:
    """Fetch `path` and save it, stripped, as raw capture `name`."""
    async with TabelogClient(Settings()) as client:
        page = await client.fetch_page(path)
    await anyio.Path(RAW).mkdir(parents=True, exist_ok=True)
    await anyio.Path(RAW / f"{name}.html").write_text(
        strip_page(page.html) + "\n", encoding="utf-8"
    )


def main() -> None:
    """Parse the command line, capture one page and synthesize its fixture."""
    parser = argparse.ArgumentParser(description="Capture a page and synthesize a fixture from it.")
    parser.add_argument("path", help="tabelog.com path, e.g. /tokyo/A1302/rstLst/udon/")
    parser.add_argument("name", help="fixture name, e.g. restaurant_list_ranking")
    add_options(parser)
    args = parser.parse_args()
    configure_logging()
    anyio.run(capture, args.path, args.name)
    target = write_fixture(args.name, options_from(args))
    print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
