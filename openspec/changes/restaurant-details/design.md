# Design

## Context

See proposal.md (Why) for motivation. The behaviour is in `specs/restaurant-details/spec.md`, `specs/restaurant-search/spec.md` and `specs/tabelog-access/spec.md`.

Current state:
- `search_restaurants` returns `RestaurantSummary` entries (id, name, url, rating, counts, budgets, station text, genres, closed days, rank, awards) and a `status` of `complete` or `partial`. Nothing keeps them after the reply.
- `TabelogClient.fetch_page` caches pages by path (`UMAI_MCP_CACHE_TTL`, default 600 s, at most 128). Challenged pages go through the solver when it is configured, otherwise `ChallengeBlockedError` (cause `solver_off`, `solver_failed` or `still_challenged`). `read_redirect` requests a path without following the redirect.
- Typed JSON errors are in `tools/errors.py` (`failure`, `failure_of`). `NotFoundError` maps to `location_not_found`.
- `AppContext` holds the client, catalogue and resolver.

Checked 2026-12-17 (issue #36) and 2026-12-18, one request each, no solver:
- A restaurant's page and its `dtlmap/` page are answered with a challenge.
- `GET /tokyo/rstdtl/13009310/` answers 302 to `/tokyo/A1303/A130302/13009310/`. `/osaka/rstdtl/13009310/` answers the same, so the prefecture slug is not checked. `/tokyo/rstdtl/99999999/` answers 404. None of the three was challenged. `/rstdtl/13009310/` (no slug) answers 404.

## Goals / Non-Goals

**Goals:**
- One tool for the details of one restaurant, on demand, with a useful answer when the page is not available.
- Details and summaries kept in memory only, and no more requests than a call needs.

**Non-Goals:**
- Reviews, photos, booking, the map page and coordinates, as in the issue.
- Structuring the opening hours into days, or the access text into stations: values stay the page's text.
- Persisting anything to SQLite.
- A field that says why a result is partial. `status` is the whole signal for now.

## Decisions

### D1. One argument, an id or a URL

`get_restaurant_details(restaurant: str)`. A value of digits only is an id. A value starting `https://tabelog.com/` whose path matches `/<prefecture>/A\d{4}/A\d{6}/<id>/` (and the shorter forms tabelog uses for cities and towns, as `paths.py` already reads them) gives the id and the path. Anything else fails `invalid_query` with `fields: ["restaurant"]`, before any request. The page path is rebuilt from the parsed parts, never taken from the input, so the client only ever requests a path the tool built (AGENTS.md rule on building paths).

Alternative: two arguments (`id`, `url`). Rejected: a client has one value from a search result either way, and two arguments need a "not both" rule.

### D2. Finding the page path

In order: the memory's summary for the id (its `url`), the path of a URL argument, then `client.read_redirect("/tokyo/rstdtl/<id>/")`. The lookup is one unchallenged request, made only for an id no search showed. A 404 from it is `restaurant_not_found` for certain, so an unknown id is reported even with no solver. The slug `tokyo` is a constant: any slug redirected the same way, and it is used only to build the lookup.

Alternative: require a URL for an unseen id. Rejected: the issue's scenarios call the tool by id, and the lookup costs one cheap request.

### D3. `RestaurantMemory`

`tabelog/restaurants.py`: `RestaurantMemory(ttl, clock, limit)` with two maps by restaurant id, summaries and details, each entry stamped with its time. It is created in the server lifespan from `Settings.restaurant_cache_ttl` and put in `AppContext`. `remember(summaries)` is called by `run_search` after a successful search; `summary(id)`, `details(id)`, `keep(id, details)` serve the tool. TTL `0` makes every method a no-op. Each map holds at most 1000 entries and drops the oldest first. The limit is an assumption (a search lists up to 20, so about 50 searches); the issue sets none and memory use stays small either way.

Separate from the client's page cache, which stays 10 minutes and 128 pages: its keys are paths and its pages are raw HTML, while this memory is keyed by id, holds parsed values and lasts a session. A details hit sends no request, not even the id lookup, because the memory holds the page path with the details.

Alternative: raise `UMAI_MCP_CACHE_TTL`'s reach by caching pages for 12 hours. Rejected: it would keep every list page that long as well, and searches would go stale.

### D4. The call, in order

1. Parse `restaurant` (D1). Fail `invalid_query` if it is not one.
2. Details in memory for the id: reply `complete` with them.
3. Find the path (D2). `NotFoundError` from the lookup becomes `RestaurantNotFoundError`.
4. `client.fetch_page(path)`:
   - success: `parse_restaurant_page`, keep the details, reply `complete`;
   - `ChallengeBlockedError`: the summary in memory gives a `partial` reply, otherwise the error passes as `tabelog_blocked`;
   - `NotFoundError`: `RestaurantNotFoundError`, even if a summary exists (the restaurant closed or moved);
   - any other `TabelogError` passes through unchanged.

A partial reply is not kept, so each later call tries the page again. With the solver off this costs one direct request that gets challenged, at the request interval; it keeps the tool correct when tabelog.com stops challenging.

### D5. Reply and errors

`RestaurantReply`: `status` (the same `complete | partial` values as a search, reusing `SearchStatus`), `id`, `url`, `name`, `summary` (`RestaurantSummary | None`, present when a search listed the restaurant) and `details` (`RestaurantDetails | None`, present only when complete). For an id no search listed, `summary` is absent and `name` comes from the page. The tool returns `Annotated[CallToolResult, RestaurantReply]` as the others do, so the output schema is published.

`RestaurantNotFoundError(TabelogError)` is new and separate from `NotFoundError`, which `failure_of` maps to the location codes. `tools/errors.py` gains `RestaurantFailure` with `error: "restaurant_not_found"`, and `failure_of` maps the new error to it. The tool passes `{"restaurant": "restaurant"}` as its `ARGUMENTS`.

### D6. The page parser

`tabelog/parsers/restaurant_page.py`: `parse_restaurant_page(page) -> RestaurantPage`, pure, with `SELECTORS` exported. A capture (2026-12-22) shows the details in four `table.rstinfo-table__table` tables of label (`th`) and value (`td`) rows, and the name in `h2.display-name`. The parser maps labels, ignoring spaces and line breaks in them, to fields: 住所 `address` (read from `.rstinfo-table__address`, not the cell, which also holds map links), 営業時間 `opening_hours`, 予算 `budget` (one `Dinner:` and one `Lunch:` line, from the cell's budget items), 予約・お問い合わせ or 電話番号 `phone`, 予約可否 `reservations`, 交通手段 `access`; 席数 `seats`, 個室 `private_rooms`, 禁煙・喫煙 `smoking`, 支払い方法 `payment_methods` (one row, with the card, e-money and QR lines), サービス料・チャージ `service_charge`, 駐車場 `parking`, ホームページ `website`, オープン日 `opened`. Other rows are ignored. There is no 定休日 row on the captured page: the closing days are the `■ 定休日` section of the opening hours cell's free text, which the parser splits off (from that line to the next `■` line), so `opening_hours` keeps the other lines, without the cell's "updated" note. A 定休日 row, if a page has one, wins. `opened` is mapped by its expected label, but the captured restaurant did not show one, so that label is not confirmed. A value is the cell's text lines, NFKC-normalised and joined by line breaks; `-` or nothing means absent. A page with no such table raises `ParseError`.

The fixture follows `capture_fixture.py` and `synthesize_fixture.py`: a real page kept in the gitignored `tests/fixtures/raw/`, a committed fixture with generated names, numbers, addresses and phone numbers. A synthesis step keeps only what `SELECTORS` match.

### D7. Description and server instructions

The description states what `complete` and `partial` hold, that `partial` means the full details could not be retrieved, and the codes. It gives no cause, in line with "Solver settings and messages name no product". `INSTRUCTIONS` gains a short mention of the tool. The README documents the tool and the new setting by the same wording.

### D8. Recording search results

`run_search` takes the memory and calls `remember(results.restaurants)` after a successful search, with the other confirming steps. The summaries are those of the page fetched, so a search that fell back to the top page remembers those.

## Risks / Trade-offs

- [The page's markup is unknown until captured] → task 1 captures it first, and the parser, fixture and field list follow it. If a label the issue lists is not on the page, the field is dropped from the spec before apply continues.
- [Every call for a blocked restaurant sends one challenged request] → it is one request at the request interval, and only when called. A stale summary is not a reason to skip the attempt.
- [A summary can be 12 hours old] → it is the search's own data, and `partial` says only that the full details are missing. A fresh search replaces it.
- [The id lookup's slug] → any slug redirected the same way in the 2026-12-18 checks; if tabelog.com begins checking it, an unseen bare id fails as `restaurant_not_found`, and a URL still works.
- [The 1000-entry limit is a guess] → a constant in one place, easy to change.
- [The client's solver reaches `fetch_page` only] → the id lookup is never solved, which is fine: it is not challenged today, and a challenge there is `tabelog_blocked`.
