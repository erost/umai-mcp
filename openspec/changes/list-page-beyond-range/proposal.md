# Proposal

## Why

Issue #58: a search can return restaurants that do not match it. A list page that has only a few matches also lists other restaurants after them, in the same container and with the same markup, and the parser returns all of them. Seen on 2026-12-23: tonkatsu around a station shows `1~5 件を表示 / 全 5 件` but lists 15 restaurants; the first 5 are tonkatsu places and the other 10 are other kinds. The result then says `total: 5` and holds 15 restaurants, so a client shows restaurants of the wrong genre as matches. Other lists checked look right (a list of 53 has 20, 20 and 13 on its three pages).

The parser ignores the extra restaurants only when the total is zero. For a total above zero, the spec says "the restaurants listed on it", which the code follows literally. Nothing on the extra items tells them apart; the page's own range, `1~5 件を表示`, is the one signal.

## What Changes

- The list parser reads the range the page shows (`A~B 件を表示`) and keeps at most `B - A + 1` restaurants, the first ones in page order. The number of restaurants never exceeds what the page counts as its results.
- A page that shows no range keeps what it lists, as today; a page that lists fewer restaurants than its range keeps them all.
- The "restaurants listed on it" wording of the requirement is replaced by "the restaurants the page counts as its results". The per-restaurant rules (fields, missing values, promoted entries, normalisation) are also stated as a requirement of their own, unchanged, so the modified one is short enough to validate.
- **Behaviour changes for existing clients**: a search whose list page pads its results returns fewer restaurants, all of them matches. Nothing else changes: no new field, no new request.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `restaurant-search`: the restaurants a search returns are those within the page's own range, not everything the page lists.

## Impact

- Code: `tabelog/parsers/restaurant_list.py` (read the range, limit the restaurants).
- Tests: parser tests with a synthetic padded page, and a synthetic fixture and snapshot for it (`scripts/synthesize_fixture.py` keeps the range already).
- Docs: none; the README doesn't describe the count.
- Dependencies, settings, requests to tabelog.com, tool schemas: unchanged.
- Out of scope: offering the suggested restaurants as a separate field; any other change to what a search returns.
