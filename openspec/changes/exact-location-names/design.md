# Design

## Context

See proposal.md (Why) for motivation. The required behaviour is in `specs/location-catalogue/spec.md`, `specs/restaurant-search/spec.md` and `specs/tabelog-access/spec.md`.

This change builds on `search-without-solver` (PR #39): its page choice, fallback, `status`/`criteria` and coded errors are assumed.

**Archive order is enforced.** The `restaurant-search` delta MODIFIES "Failed searches are reported with error codes", which `search-without-solver` adds. `openspec validate exact-location-names --strict` reports: "Archive would refuse this delta: restaurant-search MODIFIED failed for header "### Requirement: Failed searches are reported with error codes" - not found". So archiving this change before `search-without-solver` fails.

Current state:
- `run_search` resolves a name with `LocationCatalogue.resolve`. That ranks catalogue entries (exact, prefix, substring) and, without an exact match, crawls location pages within `catalogue_fetch_budget`. It then searches the best match, even a partial one, and lists the rest in `other_matches`.
- `TabelogClient.fetch_page` returns HTML pages, follows redirects (`follow_redirects=True`) and caches by path.
- `Location` has levels `area`, `sub_area` and `station`. `LocationKind` has `prefecture`, `area`, `sub_area` and `station`. `SearchQuery` takes A and R codes only.
- After `search-without-solver`, `search_restaurants` returns its errors as `CallToolResult(is_error=True)` with the text `f"{code}: {message}"`, rather than raising `ToolError`, because the SDK prefixes a raised `ToolError` with `Error executing tool …`. It also validates `prefecture`, `genre` and `sort` itself (typed `str`, enum published with `WithJsonSchema`), so bad values are `invalid_query` too.

Findings, checked 2026-12-16 (comments on #34, script `probe34.py`), with the solver off and no challenge on any of these:
- **Suggestions:** `GET /web-api/v1/search-suggestions/area?area=<text>` returns `suggestResult: [{name, type, typeId, latitude, longitude}]`. It matches substrings, nationwide, and returns at most about 10 entries.
- **Suggestion types seen:** `Prefecture`, `AddressMaster` (city or ward, `C` code), `Town` (`C` code under a city), `RailroadStation` (`typeId` = station code without the `R`) and `Area2` (sub-area). Whether `Area1` (area) appears is unchecked.
- **Redirect:** `GET /rst/rstsearch/?sa=<name>&area_id=<typeId>&area_datatype=<type>` answers `302` to `https://tabelog.com/<location path>/rstLst/?vs=1&sa=…`. Following it would hit a challenged `rstLst` page.
- **Qualifiers:** a prefecture (`府中駅（東京都）`, `北区(東京都)`), a city (`北区(大阪市)`), a prefecture and a city (`本町(東京都 中野区)`) or a railway line (`浅草駅（つくばＥＸＰ）`). Full-width or half-width brackets.
- **C-tree top pages:** `/tokyo/C13114/` and `/tokyo/C13114/C36655/` load without a challenge and `parse_restaurant_list` reads them.

## Goals / Non-Goals

**Goals:**
- One rule for what a name means, with no ranking and no guessing.
- A bounded, small number of requests per new name, and none for a known one.
- Errors that a model can act on: a code, plus typed fields where they help.

**Non-Goals:**
- `find_locations`: it keeps the catalogue's ranked lookup and crawl until #35. Its errors are unchanged.
- Code arguments for cities and towns (`city`, `town`). They are reached by name only, and the reply carries their codes.
- Making `prefecture` optional.
- Romaji, aliases and landmarks.

## Decisions

### D1. Two client methods, same discipline as `fetch_page`

`TabelogClient` gets two methods:
- `fetch_json(path) -> object` parses the body as JSON.
- `read_redirect(path) -> str` sends the request with `follow_redirects=False`. It returns the `Location` target's path with `rstLst/…` and the query removed. A non-3xx answer, or a target off `tabelog.com`, raises `UpstreamError`.

Both go through `validate_path`, robots.txt, `_wait_turn` and challenge detection. A challenge raises `ChallengeBlockedError(cause="solver_off" | …)`, but neither method retries through the solver. A solver returns the final page after following redirects, so it can't read a redirect, and it wraps JSON in HTML. Suggestions and redirects have never been challenged so far. If they are one day, the search fails with `tabelog_blocked`, a clear signal.

`fetch_json` shares the page cache, keyed by path. `read_redirect` isn't cached in the client: the resolver cache keeps its result (D5).

*Alternative:* reuse `fetch_page` and parse JSON from `Page.html`. Rejected, because `Page` means "an HTML page for a parser", and a redirect can't be read with `follow_redirects=True`.

### D2. A resolver module, separate from the catalogue

`tabelog/resolver.py` holds `LocationResolver.resolve(prefecture, name, kind) -> Resolved | Ambiguous | NotFound`:

1. **Suggestions:** from the cache (D5) or `fetch_json`. Map each type to a kind (D3) and drop unknown types.
2. **Prefecture drop:** remove suggestions whose qualifier contains another prefecture's Japanese name (`東京都`, `大阪府`, …). This uses the 47 prefectures in code, and qualifiers are used for nothing else.
3. **Match:** NFKC-normalise the requested name and each suggestion's name. A suggestion matches when its base name (the name without a trailing `(…)`) or its full name equals the requested name, and its kind equals `kind` if given.
4. **Count:**
   - **0 matches:** `NotFound(alternatives=step 2's list)`.
   - **More than 3 matches:** `Ambiguous(alternatives=matches)`, with no redirect (D4).
   - **1 to 3 matches:** read each one's redirect (cached by type and id), and keep those whose path starts with `/<prefecture>/`. Then 0 left is `NotFound(alternatives=step 2's list)`, 1 left is `Resolved(path, kind, name)`, and 2 or 3 left is `Ambiguous(alternatives=the kept ones)`.

Two refinements, found while implementing (checked live on 2026-12-17):
- **A qualified name asks for its base name.** tabelog.com suggests nothing for `本町(東京都 中野区)` or `本町（東京都 中野区）`. So step 1 sends the name without its trailing qualifier (`本町`), and step 3 matches the full name. Without this, an alternative sent back would only resolve while the cache still held it.
- **Places known only from other lookups get a second chance.** When the candidates came from the `places` table (D5, step 2) rather than the name's own suggestions, and nothing in the prefecture matches, the suggestions are fetched before reporting "not found".

`Resolved` carries the path. `search.py` turns it into a `SearchQuery` with `parse_location_path` (D6). Names for the reply's `Location` come from the page's breadcrumb, as the parser already reads it.

`SearchOutcome.other_matches` goes: an exact resolution has no other matches, and ambiguity is an error with alternatives. `location_name` stays, holding the requested name.

The catalogue (`LocationCatalogue`) stays for `find_locations` and for `check`/`confirm`, unchanged apart from the shared store. `run_search` takes the resolver instead of calling `catalogue.resolve`.

*Alternative:* put the resolver in `LocationCatalogue`. Rejected, because the catalogue is built around the crawl and its budget, which #35 removes. A separate module keeps this change additive, and #35 can then delete the crawl cleanly.

### D3. Kinds and the type mapping

`LocationKind` gains `CITY = "city"` and `TOWN = "town"`.

| Suggestion type | Kind |
|---|---|
| `Prefecture` | `prefecture` |
| `Area1` | `area` (not yet seen; mapped so it works if it appears) |
| `Area2` | `sub_area` |
| `AddressMaster` | `city` |
| `Town` | `town` |
| `RailroadStation` | `station` |

Any other type is ignored: it's neither matched nor listed. The tool's `kind` argument uses this enum. The match is a pure filter, as the spec requires: `恵比寿` with `station` doesn't become `恵比寿駅`.

### D4. Redirect cap: 3

A lookup sends at most 1 + 3 requests. Three covers every case seen so far: 府中町 in Hiroshima has exactly 3 candidates after the prefecture drop, and 浅草駅 in Tokyo has 2. With more than 3 matches, the name is reported as ambiguous **without** checking prefectures. The alternatives may then include a place outside the requested prefecture (a station with no qualifier). That's acceptable: the model asks the user, and the follow-up with `kind` or a full name checks the prefecture on the way.

*Alternatives:*
- **No cap:** a common name could cost 10 paced requests (about 30 s).
- **Cap 1:** 府中町 in Hiroshima would always be ambiguous without telling the user the real candidates.

### D5. Resolver cache in the catalogue store

`catalogue_store.py` gets two tables:
- `suggestions(query TEXT PRIMARY KEY, entries TEXT, fetched_at REAL)`: the normalised query text and the JSON list of `(type, id, name)`.
- `places(type TEXT, id TEXT, name TEXT, normalised TEXT, path TEXT, learnt_at REAL, PRIMARY KEY (type, id))`. Every suggestion seen is upserted, with `path` NULL until its redirect is read. There's an index on `normalised`.

Lookup order:
1. `suggestions` row for the normalised name.
2. Otherwise, `places` rows whose normalised full name equals the name. This is how an alternative sent back resolves without a suggestion request.
3. Otherwise, fetch the suggestions.

Entries older than `UMAI_MCP_CATALOGUE_MAX_AGE` count as missing.

`SCHEMA_VERSION` stays at 1, because nothing has been published. Developers delete their local `catalogue.sqlite3`. When a published version changes the format later, raising the version discards the file, as the store already does. There's never a migration.

### D6. City and town paths in the query model

`SearchQuery` and `LocationInput` gain `city: CityCode | None` and `town: TownCode | None`, both `C` plus digits. They're exclusive with `area`/`sub_area`/`station`, and a town requires a city. `top_page_path` and `list_page_path` build `/<prefecture>/C…/[C…/]`, with the same `rstLst/<genre>/` and sort rules. `parse_location_path(path)` reads a redirect path back into codes and rejects anything else.

`Location` gains `city: Place | None` and `town: Place | None`, and `kind`/`code`/`name` consider them. The breadcrumb reader also accepts city and town paths: their pages have the same breadcrumb as area pages, and a city and a town code have the same shape, so they are told apart by position. Picker links to cities stay ignored, as before. The tool keeps its code arguments as they are (non-goal). `catalogue.check`/`confirm` only handle A and R codes and skip C codes.

### D7. Typed JSON errors

`tools/search.py` replaces `search-without-solver`'s `f"{code}: {message}"` text with `json.dumps(payload, ensure_ascii=False)`, still returned as `CallToolResult(is_error=True)`: a raised `ToolError` would be prefixed by the SDK, and the text would no longer be a JSON object. `structuredContent` stays unset, so the published output schema keeps describing successful replies only. Many hosts give the model only the text anyway.

| Code | Fields | From |
|---|---|---|
| `tabelog_unreachable` | none | `NetworkError` |
| `tabelog_unavailable` | none | `UpstreamError`, `ParseError` |
| `tabelog_blocked` | none | `ChallengeBlockedError` |
| `location_not_found` | `alternatives` (always present, maybe `[]`) | `NotFound`, `NotFoundError` |
| `location_ambiguous` | `alternatives` | `Ambiguous` |
| `invalid_query` | `fields`: names of the arguments at fault | `InvalidQueryError`, `InvalidPathError`, argument validation |

`alternatives` items are `{name, kind}`, with `name` in tabelog's spelling. Payloads are pydantic models, one per code, serialised in a fixed field order. The log line `search.failed` keeps the details.

`invalid_query` gets `fields` because "no prose" would otherwise leave the model unable to tell which argument was wrong. This is a decision beyond the issue. A field-level error names its field; a rule between location fields (a name with codes, a kind without a name, a sub-area without an area) names every location argument given, but never `prefecture`. `fields` uses the tool's argument names (`location`, not `name`).

### D8. Tool description

The description gains a short paragraph covering these points:
- the name must match one place exactly;
- on `location_ambiguous` or `location_not_found`, ask the user which place they mean, or for the prefecture, and don't pick one yourself;
- send an alternative back with both `name` and `kind`.

The 駅 hint for stations stays as advice for translating romaji.

## Risks / Trade-offs

- **[Internal, undocumented APIs change]** → Live tests cover a suggestion lookup and a redirect. A changed shape fails as `tabelog_unavailable`, not as a wrong match.
- **[Suggestions capped at about 10]** An exact match ranked below the cap is missed, and the result is `location_not_found` with the 10 suggestions shown. → The model asks the user, and a fuller name, which is what tabelog ranks first, resolves. The task list checks whether the API takes a limit parameter.
- **[More than 3 matches skip the prefecture check]** → The model asks the user. The follow-up with `kind` or a full name is checked.
- **[Bare names that used to work now fail]** (`上野` used to search an area) → They fail with alternatives (`上野駅`, …), and the model asks the user. This is what #34 asks for.
- **[A redirect target outside location paths]** (for example, for a type mapped by mistake) → `parse_location_path` rejects it, and the result is `tabelog_unavailable`.

## Migration Plan

Delete local `catalogue.sqlite3` files. Nothing has been published, so the format version stays. Rollback is the previous image.

## Open Questions

Both answered live on 2026-12-17 (task 7.1):
- **Whether `Area1` suggestions exist:** no. Even an exact area name (`上野・浅草・日暮里`, `渋谷・恵比寿・代官山`) gets no suggestions at all, and common names (`銀座`, `新宿`) only get stations and towns. The mapping stays, harmless; areas are reached by code.
- **Whether the suggestion API accepts a limit:** not under `limit`, `size`, `count`, `max` or `per_page`: the answer stays at 10 entries.
