"""Opt-in probes of real tabelog.com access (`mise run test -m live`).

Fetches one page of each type anonymously with the real `TabelogClient` and
writes what it saw to `live-report.json` (or `$TABELOG_LIVE_REPORT`): which
pages were challenged, how each was fetched, whether solver clearance was
replayed, and markers of content gated behind a login. Runs with the solver
mode and URL from `TABELOG_MCP_FLARESOLVERR_MODE` / `_URL`, so run it once per
mode. Never part of CI.
"""

import json
import os
import re

import anyio
import pytest
from selectolax.lexbor import LexborHTMLParser

from tabelog_mcp.config import Settings
from tabelog_mcp.tabelog.client import TabelogClient
from tabelog_mcp.tabelog.errors import ChallengeBlockedError, TabelogError

pytestmark = [pytest.mark.live, pytest.mark.anyio]

# Read at import time: the autouse fixture in conftest.py clears TABELOG_MCP_* for tests.
ENV = {
    name.removeprefix("TABELOG_MCP_").lower(): value
    for name, value in os.environ.items()
    if name.startswith("TABELOG_MCP_FLARESOLVERR_")
}
REPORT = anyio.Path(os.environ.get("TABELOG_LIVE_REPORT", "live-report.json"))

AREA_LIST = "/tokyo/rstLst/"
FALLBACK_RESTAURANT = "/tokyo/A1301/A130101/13002251/"
RESTAURANT_LINK = re.compile(r"https://tabelog\.com(/tokyo/A\d{4}/A\d{6}/\d{8}/)")
LOGIN_MARKERS = ("ログインすると", "ログインして", "会員登録", "続きを読む")


def page_report(html: str) -> dict[str, object]:
    root = LexborHTMLParser(html).css_first("html")
    return {
        "lang": root.attributes.get("lang") if root is not None else None,
        "bytes": len(html.encode()),
        "markers": {marker: html.count(marker) for marker in LOGIN_MARKERS if marker in html},
        "marker_context": {marker: context(html, marker) for marker in LOGIN_MARKERS},
    }


def context(html: str, marker: str) -> str | None:
    """The visible text around the first occurrence of `marker`, if any."""
    for node in LexborHTMLParser(html).css("body *"):
        text = node.text(deep=False, strip=True)
        if marker in text:
            return text[:120]
    return None


async def test_anonymous_access_per_page_type() -> None:
    settings = Settings.model_validate(ENV)
    rows: dict[str, dict[str, object]] = {}
    challenged: list[str] = []

    async with TabelogClient(settings) as client:

        async def probe(kind: str, path: str) -> str | None:
            try:
                page = await client.fetch_page(path)
            except ChallengeBlockedError as error:
                rows[kind] = {"path": path, "fetched_via": "blocked", "error": str(error)}
                challenged.append(kind)
                return None
            except TabelogError as error:
                rows[kind] = {"path": path, "fetched_via": "error", "error": str(error)}
                return None
            rows[kind] = {
                "path": path,
                "fetched_via": page.fetched_via,
                "clearance_held": client.clearance is not None,
                **page_report(page.html),
            }
            return page.html

        area_list = await probe("area_list", AREA_LIST)
        found = RESTAURANT_LINK.search(area_list or "")
        restaurant = found.group(1) if found else FALLBACK_RESTAURANT
        await probe("area_top", "/tokyo/")
        await probe("ranking", "/tokyo/rank/")
        await probe("restaurant_top", restaurant)
        await probe("reviews", f"{restaurant}dtlrvwlst/")
        await probe("photos", f"{restaurant}dtlphotolst/smp2/")
        await probe("menu", f"{restaurant}dtlmenu/")
        # A second restaurant page right after: shows whether reuse avoids the solver.
        await probe("reviews_page_2", f"{restaurant}dtlrvwlst/COND-0/smp1/?PG=2")

    report = {"mode": settings.flaresolverr_mode, "pages": rows}
    await REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    fetched = [row for row in rows.values() if row["fetched_via"] in {"direct", "solver"}]
    assert fetched, "no page could be fetched at all"
    assert all(str(row["lang"]).startswith("ja") for row in fetched), rows
    if settings.flaresolverr_mode != "off":
        assert not challenged, f"challenged despite the solver: {challenged}"
