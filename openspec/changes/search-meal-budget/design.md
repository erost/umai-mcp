# Design

## Context

See proposal.md (Why) for motivation. The behaviour is in `specs/restaurant-search/spec.md`. The change builds on `search-pagination-radius`, whose `page` and `radius` it sits next to in the query, the criteria and the path.

Current state, with `search-pagination-radius` applied:
- `SearchQuery` (prefecture, location codes, genre, sort, page, radius) builds the top page path or the list path: `…/rstLst/<genre>/<page>/` then the query string, the sort parameters first and `LstRange` last.
- `SearchCriteria(genre, sort, radius)` and `CriteriaComparison` give `status`: a search that needs the list page and has no solver, or whose list page stays challenged, falls back to the top page and is `partial`.
- `Genre` is a closed enum of 46 slugs that excludes `lunch`.

Findings from the archived `add-restaurant-search` design (a captured session, not re-checked with a solver today): `rstLst/lunch/udon/` and `rstLst/lunch/` are list pages with their own titles and totals; the site's lunch links use `SrtT=rtl` for the ranking, `RdoCosTp=1` for the budget and `cond63-0x-01` for lunch budget bands; `?LstCos=1&LstCosT=2&RdoCosTp=1` works on a path-built URL. `LstCos` and `LstCosT` take `0` for no limit and `1` to `16` for the bands.

## Goals / Non-Goals

**Goals:**
- A lunch search and a budget search that request what the site's own links request.
- An agent that gets the budget wrong is guided to a valid one, and nothing is silently changed.

**Non-Goals:**
- `cond` filters, including the lunch budget bands (`cond63-…`) and course budgets (`cond62-…`); `LstRev`.
- A separate lunch tool: lunch changes the path, the ranking and which budget applies, but it is still the same search over the same locations, with the same errors and criteria.
- Rounding amounts to the nearest band.

## Decisions

### D1. `meal` is a parameter

`Meal` is a `StrEnum` with one member, `lunch`, so dinner stays the default and a later meal mode is one more member. The tool argument is `meal: "lunch" | None`, published with the enum schema (`one_of`) and validated in the tool, so a wrong value is `invalid_query` with `fields: ["meal"]`. `lunch` stays out of `Genre`.

Alternative: a boolean `lunch`. Rejected: it can't grow, and `meal` reads better next to a budget that depends on it.

### D2. The path and the query string

`list_page_path` writes `rstLst/`, then `lunch/` when the meal is lunch, then the genre, then the page, then the query string in this order: sort, budget, radius. The budget parameters are always `LstCos`, `LstCosT`, `RdoCosTp` together, `LstCos=0` or `LstCosT=0` for a missing bound, which is how the site's form sends no limit. `needs_list_page` is true for a meal or a budget as well.

### D3. The lunch ranking

For a lunch search the `ranking` sort maps to `Srt=D&SrtT=rtl&sort_mode=1`. The other sorts map as before: the archived design records `rtl` only as "lunch ranking", and lunch pages without sort parameters are already ranked, so `standard` sends nothing. Task 1 checks that `review_count` and `new_open` behave at lunch as they do without a meal, and revises D3 if they don't.

### D4. Budgets are the site's bands, rejected otherwise

`BudgetBand` is an enum of the 16 yen amounts, with their `LstCos` numbers. The tool takes `budget_min` and `budget_max` as integers, with the 16 values published as the argument's enum so the model sees the choices. An amount outside them, or a minimum above a maximum, fails `invalid_query` with the fields at fault, and nothing is rounded.

The alternative was to round to a band and report it in `criteria`. Rejected: rounding up includes restaurants above the budget, rounding down excludes some inside it, and either makes the result `partial`, which today means that a criterion was not applied because tabelog.com could not be asked. The model can do better than a rule: it sees the band list in the schema and the description, and asks the user or picks a band and says which. The error gives it a second chance at no request.

### D5. Meal, budget and the criteria

`SearchCriteria` gains `meal`, `budget_min` and `budget_max`. They are applied only by the list page, so the top-page fallback applies none of them and the result is `partial`, as for genre and sort. The budget applies to the dinner budget unless the meal is lunch (`RdoCosTp=2` or `1`).

### D6. Tool schema and description

Three arguments are added to `search_restaurants`. The description gains a short paragraph: `meal` is for lunch, a budget is the dinner budget unless the meal is lunch, and amounts are the listed bands (ask the user, or choose a band and say which). The `invalid_query` field names are the argument names, as today.

## Risks / Trade-offs

- [The lunch parameters are from an earlier capture] → task 1 requests each of the paths and query strings of the spec with a solver and confirms the title and a plausible total; any difference is fixed in D2 or D3 and the spec before code.
- [`RdoCosTp` may not be needed with a `lunch/` path] → sent as the site's own lunch links send it. Task 1 checks that dropping it changes the result; if it doesn't, it is still sent.
- [Without a solver, lunch and budget searches are `partial`] → the same as genre and sort; the existing description tells the model to report which criteria were not applied.
- [A budget between bands is an error for a model that does not read the schema] → the error names the field, and the schema lists the bands.
