# Design

## Context

See proposal.md (Why). Research, 2026-12-24, with plain requests and no solver unless said. Names below are public landmarks; nothing else about the pages is kept.

**Pages**
- A spot's page is `/<prefecture>/S<category>/S<code>/` (東京タワー: `/tokyo/S7/S111538/`); a premise's is `/<prefecture>/P<code>/` (`/tokyo/P002691/`). Both answer 200 without a solver. Their canonical form (`…/COND-0-0-0-0-0-0-0/`, `…/premiseLst/`) is challenged, so are the genre forms.
- The page lists 20 restaurants with `1～20 件を表示 ／ 全 788 件` in the `.c-page-count` element and the `.list-rst[data-rst-id]` items the list parser reads: `parse_restaurant_list` returned 18 of 18 for a premise. The page lists the 788 restaurants around 東京タワー in 40 pages.
- `?PG=N` is page N (`PG=2` gave `21～40`, `PG=40` gave `781～788`); `PG=41` is a "0 件" page. `/2/` after the code is a 404. The sorts are the usual query strings (`?SrtT=rvcn&Srt=D`, `?Srt=D&SrtT=rt&sort_mode=1`), with their own titles.
- The category segment is not used: `S7`, `S1` and `S99` gave the same page. The prefecture is: another prefecture's path gave a page with 0 restaurants. An unknown code is a 404.
- The breadcrumb ends with the nearest station: `東京 > 六本木 > 神谷町 > 神谷町駅 > 東京タワー` for the spot, and the station building's station for a premise. The list parser's breadcrumb reader returns no location for these pages.
- robots.txt (`User-agent: *`) disallows none of these paths.

**Finding landmarks**
- The site's suggestions return `[]` for 東京タワー, 浅草寺, アトレ上野 and 下谷神社; スカイツリー returns only the station.
- `/<prefecture>/S<category>/` is an index of the prefecture's spots in that category (`/tokyo/S7/`, 名所・旧跡), 20 per page, `/tokyo/S7/N/` for page N, most popular first (東京タワー was on page 4). A page past the end repeats page 1. Categories seen: S1 温泉, S2 テーマパーク, S3 動物園, S5 博物館・美術館, S6 公園・植物園, S7 名所・旧跡, S8 社寺・仏閣, S9 自然・景勝地, S10 乗り物, S11 道の駅, S12 ホテル, S20 ショッピング, S22 祭り・イベント.
- A station's page links to its nearby spots and premises (11 links on one station), so premises are known only through stations.

## Goals / Non-Goals

**Goals:**
- A landmark name that tabelog.com has a spot for gives restaurants around it, with no solver.
- A landmark that is not there is reported, with places to try instead, and nothing is guessed.

**Non-Goals:**
- Geocoding or distances on the server.
- Filters on a landmark's listing: they need the challenged form (D4).
- Finding a premise by name (D2).

## Decisions

### D1. Landmarks are two more kinds of place

`LocationKind` gains `spot` and `premise`. A landmark has a prefecture and a code (`S111538`, `P002691`), a name, and an optional nearest station. They sit outside the area tree (a spot is not a child of its station for browsing), but the catalogue keeps the station as a link so a result can name it. `find_locations` accepts the kinds for a name; listing children is unchanged.

### D2. Names are looked up in the spot index, premises come from stations

When the suggestions give nothing for a name, the resolver reads the prefecture's spot index pages, category by category, and keeps every spot it reads (name and code) in the catalogue. It stops at the first exact match. A premise has no index: it is learnt from a station's page when one is fetched (which a station search does), and named like any other kind. A lookup for a premise name that no station page has taught is `location_not_found`.

Alternative: ask the model for a station and read the station's panel only. Rejected as the only route: it is what fails today when the model doesn't know the station.

### D3. A lookup is bounded and remembers what it read

An index scan is up to 13 categories of tens of pages, each request paced (3 s). One lookup fetches at most `UMAI_MCP_LANDMARK_MAX_PAGES` index pages (default 12), most popular categories first (S7, S8, S6, S10, S20, then the rest), and every spot read is kept, so the next lookup starts where the catalogue's knowledge ends and a repeated name costs no request. A name not found within the bound is `location_not_found`, and says what was searched (the model can retry, or use a station). The cap and the order are open to review.

### D4. A landmark search takes page and sort, and reports the rest

The landmark's plain page with `?PG=N` and the sort parameters is requested, so it needs no solver and never falls back. Genre, meal and budget are criteria the page can't apply: they are requested and not applied, so the status is `partial` and `criteria.applied` shows what the results reflect. This is the existing partial mechanism, with no new field. A radius is not one of them: it is around a station, so for a landmark it fails as an invalid `radius`, as for any search with no station. Page 2 and later of a landmark behave as for other lists: a page past the end is an invalid `page`.

### D5. The path is built from the code and the prefecture

The server sends `S<category>` as learnt, and `S7` for a spot given by code that the catalogue does not know (the site ignores the segment). A spot belongs to one prefecture: its code under another prefecture gives a page with 0 restaurants, a valid empty result like any search with no matches. When the catalogue knows the code, a mismatch fails locally without a request, as for area codes.

### D6. The tool and its description

`search_restaurants` accepts `kind` `spot` and `premise` with `location`, and codes `spot` and `premise`. The description says a landmark is searched by name, that only page and sort apply to it, and what to tell the user when the status is partial.

## Risks / Trade-offs

- [An index scan is slow and heavy on tabelog.com] → bounded per lookup (D3), paced like every request, and kept; a name looked up once is free after.
- [A popular landmark can sit deep in an index] → the order tries the most popular categories first; 東京タワー and スカイツリー were on page 4 of S7. A miss is reported, not guessed.
- [Two landmarks share a name] → the exact-match rules of the resolver apply: several matches are `location_ambiguous` with alternatives.
- [Spot data is tabelog's and large] → it is learnt at runtime and never committed, as areas and stations are; fixtures keep codes and generate names.
- [Landmark searches can't be filtered] → reported as `partial`; a challenged filtered form could be a later change.
