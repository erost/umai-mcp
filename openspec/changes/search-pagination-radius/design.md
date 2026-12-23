# Design

## Context

See proposal.md (Why) for motivation. The behaviour is in `specs/restaurant-search/spec.md`.

Current state:
- `SearchQuery` (prefecture, location codes, genre, sort) builds the top page path or the list path, `…/rstLst/<genre>/` with the sort parameters (`tabelog/search.py`: `top_page_path`, `list_page_path`, `needs_list_page`).
- `search_restaurants` fetches the list page when a genre or a sort needs it and a solver is configured, and falls back to the top page (`partial`) when there is no solver or the list page stays challenged (`_degraded`).
- `SearchCriteria(genre, sort)` and `CriteriaComparison` give `status`; `SearchOutcome` carries both.
- `run_search` catches `NotFoundError` from the page and evicts the location from the catalogue.
- Typed errors: `InvalidQueryError(fields)` becomes `invalid_query` with the tool's argument names.

Checked 2026-12-20: `/tokyo/A1302/rstLst/2/` and `/tokyo/A1302/rstLst/100/` are answered with a challenge without a solver, so no page after the first can be read without one.

Measured 2026-12-23 with a solver (task 1.1): `/tokyo/rstLst/60/` (of 139,871 restaurants) is served, and `/tokyo/rstLst/61/`, `/100/` and `/1000/` are answered with HTTP 200 and a generic error page (title "このページを表示することができません", no result count): the limit is 60 pages, 1,200 restaurants. A page past the end of a short list (`…/R1528/rstLst/ramen/4/` of 53 restaurants) is a list page with "0 件を表示 / 全 0 件" and a few suggested restaurants, the same page a search with no match gets, so the list parser already reads it as no restaurants. Neither is a 404. The list page's links and forms have no page-size parameter (only `LstRange`, `SrtT` and other filters), so the size is 20. `LstRange` works with a page segment (`…/R1528/rstLst/2/?LstRange=SF` is page 2 of 975), and `SF` and `SE` changed the station's total from 1,883 to 975 and 85,075. The URL forms come from the archived `add-restaurant-search` design (page segment `udon/2/`, 20 results per page, `LstRange` codes).

## Goals / Non-Goals

**Goals:**
- Pagination and the station radius, as the site's own links write them.
- An agent that asks for "more" never gets the same restaurants twice.

**Non-Goals:**
- The lunch mode and the budget (the next change), `cond` filters, several pages in one call, new genres.
- A cursor or `has_more` flag: `page` and `last_page` are enough to ask for the next page.

## Decisions

### D1. `page` and `radius` are part of the query

`SearchQuery` gains `page: int = 1` and `radius: Radius | None = None`. `Radius` is the enum of the seven distances a client may ask for, each with its `LstRange` code except 800 m, the site's default, which has none: the site's own links and forms leave `LstRange` empty, and a code it doesn't know (`SA`, `SH`, empty) is ignored and gives the same page as none (checked 2026-12-23), so there is nothing to send for it. The enum is the one list of values: the tool publishes it as the argument's enum and checks the raw value itself (typed `object`, so the SDK doesn't coerce `true` or `"300"`). `SearchQuery` turns 800 into no radius, so a client that always sends a radius gets the plain search, and 800 on a search with no station is not an error. A radius without a `station` fails in the query's validator with `fields=("radius",)`, before any request. A page outside `1..max_page` fails the same way with `("page",)`; `max_page` comes from `Settings.search_max_page` and is passed to the query validation by the caller.

### D2. Path and query string

`list_page_path` appends the page segment after the genre when the page is above 1, then the query string: the sort parameters, then `LstRange`. `needs_list_page` is true for a genre, a sort, a radius or a page above 1. Page 1 with none of them is still the top page.

### D3. Radius is a criterion, page is not

`SearchCriteria` gains `radius: Radius | None`. The top page applies none, so a search that falls back to it is `partial` and `applied.radius` is none, as for genre and sort. The page is not a criterion: asking for page 2 and not getting it is an error (D4), never a `partial` result of page 1.

### D4. Page 2 and later: no fallback

In `search_restaurants()` (`tabelog/search.py`), a query with `page > 1` calls `fetch_page(list_page_path)` and lets `ChallengeBlockedError` pass; with no solver the direct request is still made, is challenged, and fails as `tabelog_blocked`, the same code as every other blocked case. That costs one challenged request at the request interval.

Alternative: return page 1's top page as `partial` with `page: 1`. Rejected: the agent asked for page 2, and showing page 1 again looks like a result.

### D5. Pages that do not exist

For `page > 1`, a `NotFoundError` from the page, or a page that parses but lists no restaurants, becomes `InvalidQueryError(fields=("page",))`. `run_search` does not evict the location in that case: a missing page says nothing about the location, which page 1 or an earlier call showed to exist. Beyond the last page tabelog.com serves a list with no restaurants (HTTP 200, total 0), which the parser reads as such, so it is an invalid `page`; the check is `results.total == 0` for a page above 1. A page above the limit is the generic error page, which the parser rejects: the default maximum page keeps it from being requested, and the setting cannot be raised past 60, so that error page is never requested.

### D6. `page` and `last_page` in the result

`SearchOutcome` gains `page` (the requested page) and `last_page`, `max(1, min(ceil(total / 20), max_page))`. The page size is a constant, 20, next to the parser: it is what every captured list page showed, and no page-size parameter is known (checked in task 1.1; if the site has one, a later change can offer it). The reply stays flat: no nested paging object.

### D7. The maximum page

The page size is tabelog.com's, not ours: the only thing configured here is how far a client may page.

`Settings.search_max_page` (`UMAI_MCP_SEARCH_MAX_PAGE`, an integer from 1 to 60) defaults to 60, tabelog.com's own limit on page numbers (measured, see Context). It can be lowered but not raised, because a page past 60 is an error page on the site; a value above 60 fails at startup. The issue asked for no cap of our own beyond tabelog.com's.

### D8. Description

The description gains a short paragraph: results come 20 at a time, ask for the next `page` only when the user wants more, `last_page` says where to stop, and the radius is for station searches. The input schema gets the radius values and the page's range.

## Risks / Trade-offs

- [Pages cannot be read without a solver] → page 2 fails as `tabelog_blocked` with no solver, and the tool description states that errors can be `tabelog_blocked`. A page 1 request is unaffected.
- [The page limit is tabelog.com's] → 60 pages (measured 2026-12-23); if it changes, a page above it is served as an error page, and the operator can lower or raise the setting.
- [A client that asks for pages in a loop] → each call is one request at the request interval, and `last_page` and the description discourage it; there is no limit per conversation.
- [A client that always sends 800] → 800 is the default and is normalised to none, so with an area search it gets a plain search, not an error.
- [Radius makes a search `partial` without a solver] → as genre and sort do; the description already tells the model to report which criteria were not applied.
