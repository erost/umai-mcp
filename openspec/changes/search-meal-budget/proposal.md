# Proposal

Depends on: `search-pagination-radius` (PR #50). This change modifies requirements that change adds to, so it must be archived after it.

## Why

Issue #37 asks that a search can be limited to lunch and to a budget ("lunch places", "under ¥5,000"). `search_restaurants` can't say either today. This is the second of the two changes the issue was split into; the first adds the page number and the station radius. The two inputs go together because on tabelog.com lunch is not just a filter: it has its own path segment, its own ranking, and its own budget, and the budget filters apply to the meal the page is about. The URL structure is in the archived `add-restaurant-search` design: `rstLst/lunch/<genre>/` for the meal, `LstCos` and `LstCosT` for the lower and upper budget band, `RdoCosTp` for which budget they apply to (`2` dinner, `1` lunch), and `SrtT=rtl` for the lunch ranking.

## What Changes

- **`meal`**: `search_restaurants` takes `meal: "lunch"`. It is sent as the `lunch/` segment before the genre (`/tokyo/A1302/rstLst/lunch/udon/`). Without it the search is as before. `lunch` is not a genre and stays out of the genre list.
- **`budget_min` and `budget_max`**: amounts in yen, each one of tabelog.com's own bands: ¥1,000, 2,000, 3,000, 4,000, 5,000, 6,000, 8,000, 10,000, 15,000, 20,000, 30,000, 40,000, 50,000, 60,000, 80,000 and 100,000. They are sent as `LstCos` (lower) and `LstCosT` (upper), with `RdoCosTp=2` for the dinner budget and `RdoCosTp=1` when `meal` is `lunch`. An amount that is not a band is rejected as an invalid query naming the field; the tool's input schema lists the bands, and the description tells the model to use them.
- **No hidden limit at lunch**: checked with a solver, the site's `lunch/` page for a place with no genre is limited to ¥2,000 (2,451 restaurants in one area, against 3,305 at lunch with no limit). A lunch search always sends the budget parameters, with no limit when none was asked for.
- **The lunch ranking**: with `meal: "lunch"`, the `ranking` sort is sent as the lunch ranking (`SrtT=rtl`).
- **Both are criteria**: `criteria` reports `meal`, `budget_min` and `budget_max`, and a search that could not apply them (no solver, or a failed solve) is `partial`, as for genre and sort.
- **Behaviour changes for existing clients**: none that break. Without the new arguments a search is as before; `criteria` gains three fields.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `restaurant-search`:
  - searches take a `meal` and a budget range, sent as the site's own links send them;
  - the lunch ranking replaces the general one for lunch searches;
  - meal and budget need the list page, and are criteria that can make a result partial;
  - the tool and its description gain the new arguments.

## Impact

- Code:
  - `tabelog/models.py`: `Meal` and `BudgetBand` enums; `SearchQuery` gains `meal`, `budget_min` and `budget_max`; `SearchCriteria` gains the same.
  - `tabelog/search.py`: the list path (`lunch/` segment), the sort and budget parameters, and `needs_list_page`.
  - `tools/search.py`: the three arguments, their schemas and the description.
- Tests: path and criteria tests, tool tests per scenario, the output schema and its snapshot. A live test with a solver.
- Docs: the README's search section.
- Dependencies, settings: none.
- Requests to tabelog.com: unchanged, one per search.
- Out of scope: `cond` filters (including the lunch budget bands `cond63-…` and course budgets), opening-hours filters (`LstRev`), a separate lunch tool, and new genres.
