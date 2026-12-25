# Design

## D1. The map's own search, by bounding box

The site's map page loads its restaurants with one request, `/xml/rstmap`, taking the visible box (`minLat`, `maxLat`, `minLon`, `maxLon`), `lst` (20, 50 or 100 per answer), `pg`, `SrtT` and the search form's fields. It answers `<markers>` with a `<srchinfo cnt="…">` total and one `<marker>` per restaurant: id, page path, name, genre, `lat`, `lng`, score, review count, price bands and nearest station. Checked on 2026-12-25 with plain requests: no solver was needed; robots.txt (`User-agent: *`) has no rule for `/xml`; paging has no overlap and a page past the end is empty; `cnt` is not capped; `SrtT=rt` is ranking, `trend` the default; budget (`LstCos`, `LstCosT`) uses the list pages' 16 bands; a box outside Japan, or an empty one, answers 200 with `cnt="0"` and no markers, and so does a page past the end (so a past-end page can't be told from an empty area by its own answer); an inverted box (minimum above maximum) or a coordinate beyond ±90 or ±180 makes the site ignore the box and list everything (`cnt` 909,643), while a box ending exactly at 90 or 180 works; `cat0` takes the six coarse categories (`RC`, `MC`, `SC`, `BC`, `YC`, `ZZ`).

It is undocumented, used by the site's own page and not a published API. It may change without notice. The risk is accepted as for any page we read: a parser with a fixture and a live test that notice a change, and `tabelog_unavailable` when it breaks. (A review question.)

## D2. A separate tool, for any coordinates

`search_restaurants` needs a prefecture and a place, and its results come from list pages. A point has neither. `search_around_point` has its own arguments, results and requirement set, and no existing requirement changes. Its radius is `distance` (metres), not `radius`, because `radius` is the station's own set of values.

## D3. The site sees a coarse area

A position is private. The box sent is the circle's bounding box, widened outward to the grid of 0.0025° (about 275 m in latitude, 225 m in longitude at Tokyo's latitude), so the request path holds only grid values. The client logs paths and keeps its cache by path, so logs and cache hold the grid area, never the point. The exact point lives only in the arguments of the search and in the distances it computes. The tool's errors and logs name fields, never values.

The box is built on integer grid units, clamped to ±90 and ±180, and checked to have each minimum below its maximum before it is sent: the site answers an inverted or out-of-range box with every restaurant it has, which would pass for a valid result. Near a pole the longitude half-width (distance over the cosine of the latitude) reaches 180°, and the box then spans every longitude.

## D4. The area is the box, not the circle

Cutting the box to a circle would make pages uneven (a page of 20 would drop the corners) and force the total to come from fetching everything. So the whole snapped box is the area: `total` is the site's count for it, pages are the site's pages, and each restaurant has `distance_m`, computed from the exact point with an equirectangular approximation (exact enough under 10 km). The description tells the model that results may lie beyond `distance`. Sorting by distance is out of scope: it would need every page of the box.

How coarse that is (measured 2026-12-25 at latitude 35.66): the box is 452 × 557 m at 100 m, 1,357 × 1,113 m (1.5 km²) at 500 m and 2,261 × 2,226 m at 1,000 m, against a circle of 0.79 km² at 500 m; the restaurants come in the site's own order, so page 1 around Tokyo Tower held nothing nearer than 353 m, and a 500 m box held 553 restaurants there, 2,577 at Shibuya Station and 3,513 at Shinjuku Station. Decision (maintainer, 2026-12-25): no distance order and no exact circle; the description tells the model to start with the smallest distance, 100 m, in a dense area and to offer a wider one when too few restaurants come back, and the default stays 500 m.

## D5. Only what the endpoint is known to apply

Sort: standard (`trend`) and ranking (`rt`); the others are rejected as invalid. Budget: the dinner bands. Category: the six coarse ones. Genre slugs and lunch are not offered, instead of being accepted and not applied, so there is no `partial` here. A later change can add them once their parameters are known.

Task 1.1 checked what else the endpoint applies (2026-12-25, plain requests): `SrtT=rvcn` (review count) and `SrtT=nod` (new open) change the order, and `SrtT=rtl` is the lunch ranking, so those sorts could be offered; the lunch budget filter works with `RdoCosTp=1` (63 of 265 in the sample box against 265 unfiltered), but `LunchFlg=1` changes nothing, so "open for lunch" has no parameter found; a page far past the end (`pg=2000`, 100 per answer) answers empty, so there is no page cap to respect beyond the server's own. The sub-genre codes come from the page's own list, `/xml/list_category1?Cat=<cat0>&type=search` (for `MC`: `MC01`, ラーメン・つけ麺), and work as `cat1` (`cat0=MC&cat1=MC01` gave the same 6 restaurants as `cat0=MC` in the sample box); deeper levels were not traced. Mapping them to the server's genre slugs would be a change of its own. None of these is in this change; they are candidates for a later one.

## D6. Access

One request per search, through the client's usual pacing, robots.txt check and cache. The client gets a method for the map's XML answer, as it has one for JSON. An answer that is not the expected XML is an unexpected-page error; a challenge is `tabelog_blocked`. No fallback exists, because there is no other page to ask.

## D7. Parsing

selectolax's lexbor reads the XML (the markers' attributes and `srchinfo`), so there is no new dependency, and the banned XML libraries stay banned. The parser exports `SELECTORS`, has a synthetic fixture (generated names, ids and coordinates) and a snapshot, per AGENTS.md.

## D8. Outside Japan, and bad values

Only values that can't be coordinates are rejected (non-finite numbers, latitude outside ±90, longitude outside ±180, a `distance` outside 100 to 5000, a page that is not a positive integer). A valid point with no restaurants, such as one outside Japan, returns total 0 with no restaurants; the server holds no map of Japan.

## D9. Where the coordinates come from is the caller's job

The tool takes a point and does not care whose it is: the user's, or a place's. Its name and description say "around a point", not "near me", so a model uses it for "near me" (position from a host location tool, or asked) and for "near X" (X's coordinates from its knowledge, its own map or web search, or asked). Coordinates known only roughly are used with a wider `distance`. Places the site already knows by name (a station, area, city) keep using `search_restaurants`, whose results come from the site's own list pages.

## D10. Empty pages

A page past the end and an empty area both answer `cnt="0"`. For page 1 that is the empty result. For page 2 or later the search asks for page 1 of the same search (the same box, sort, budget and category), one more request and only in this case, to tell them apart: a search with restaurants makes it an invalid `page`, as for `search_restaurants`; one with none stays an empty result. Dropping the filters would call a filtered search with no matches an invalid page.

## D11. Details memory

The restaurants listed are kept in the same memory as `search_restaurants`' (summaries, replaced by later searches), so `get_restaurant_details` has its fallback for a restaurant first seen here. The marker's two price bands are lunch (the first) and dinner (the second): checked on 2026-12-25, a dinner budget filter of ¥3,000 to ¥4,000 returned only markers whose second band is `￥3,000～￥3,999`. A missing value shows as `－`, a score of 0.0 with no reviews, or an empty station, and is returned as absent, as on list pages.

The map gives fewer fields than a list page (no save count, closed days, rank or awards): those are absent. The result model is `RestaurantSummary` itself with `distance_m` added, and the memory keeps the summary part, so the two tools' results and the details fallback cannot diverge. Its `location` holds the marker's `station_name` text as given, which names the nearest station(s) with no distance; `distance_m` is the distance from the searched point, a different thing.
