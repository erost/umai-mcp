# Design

## Context

See proposal.md (Why) for the problem. The behaviour is in `specs/restaurant-search/spec.md`.

Current state: `parse_restaurant_list` reads the total from `.c-page-count` (`全 N 件`), returns no restaurants when it is 0, and otherwise reads every `.js-rstlist-info .list-rst[data-rst-id]` item. The same element holds the range: `1~5 件を表示 / 全 5 件`. On a padded page the extra restaurants are other genres' restaurants in the same container, with the same classes and attributes; they come after the matching ones. The page size is 20 (`PAGE_SIZE`); the range of a page is at most 20 wide.

## Goals / Non-Goals

**Goals:**
- Never return more restaurants than the page's own range, so `len(restaurants)` is never above `total`.
- Change nothing for a page that doesn't pad, or that shows no range.

**Non-Goals:**
- Returning the suggested restaurants in another field.
- Detecting padding by genre or by any other property of the items.

## Decisions

### D1. The range is the limit

The parser reads `A~B 件を表示` from the page count and keeps the first `B - A + 1` items. The range is the only signal the page gives; it is what the site itself counts, and it follows the page number (`41~53`), so one rule covers every page.

Alternative: stop at the first item whose genre differs from the requested one. Rejected: the parser doesn't know the search (it is a pure function of the page), the genre text on an item is free text, and a search with no genre has no signal at all.

### D2. A missing or odd range keeps today's behaviour

When the page shows no range, or one that isn't `A~B` with `A <= B`, every listed item is kept, as before: the change must not drop restaurants on a page it can't read. A range wider than the items listed keeps them all (a short last page).

### D3. The range is read in the parser, from the existing element

`PAGE_COUNT` already selects the element, and `scripts/synthesize_fixture.py` already keeps its text, so no selector and no synthesis step is added. A synthetic padded fixture (generated names, ids and numbers) with its snapshot covers the case; the real capture stays in the gitignored `tests/fixtures/raw/`.

## Risks / Trade-offs

- [A page whose range counts differently from what it lists] → only the padded case was seen; on the lists checked, the range equals the items listed (20, 20 and 13 for a total of 53). A page that lists fewer than its range keeps what it lists.
- [The padding could come before the matches] → on the page seen, the matches came first. If a page ever puts others first, the first `B - A + 1` would be wrong; nothing on the item tells it apart, so this is not detectable here, and the live test (an opt-in check of a padded list) would show it.
