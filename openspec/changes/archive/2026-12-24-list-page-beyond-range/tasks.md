# Tasks

## 1. Parser

- [x] 1.1 Read the range (`A~B 件を表示`) from the page count and keep at most `B - A + 1` of the listed restaurants, in page order; keep all when there is no readable range (D1, D2)
- [x] 1.2 Unit tests for every scenario: fewer matches than listed, a full page, a later page, no range, an unreadable range, no matches

## 2. Fixture

- [x] 2.1 Synthesize a padded list fixture (generated names, ids and numbers) with `scripts/capture_fixture.py` and `synthesize_fixture.py`, and add its parser snapshot test
- [x] 2.2 Opt-in live check (needs a solver): a list with few matches returns no more restaurants than its total

## 3. Checks

- [x] 3.1 Run `mise run check`, `openspec validate list-page-beyond-range --strict`, `mise run docker:build` and `mise run docker:smoke`
