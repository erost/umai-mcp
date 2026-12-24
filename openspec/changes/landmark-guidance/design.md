# Design

## D1. The model resolves the landmark, not the server

A landmark name can't be resolved cheaply: the site's suggestions return nothing for it, its spot index is ordered by popularity and read 20 per page, and a person reaches a landmark only through links on pages of a place they already know. A lookup would send up to a dozen sequential requests for a result that can silently miss. The caller already holds the knowledge the server lacks, so the description asks the caller to map the landmark to a station first.

Considered and dropped: a bounded spot-index scan (proposal #68, closed), and tabelog's mobile app API (undocumented, not meant for third parties).

## D2. Only the description changes

The result stays free of prose, so there is no new error text and no hint field. The description is the one place a model reads before it calls the tool; it names the steps (nearest station, then the station by name with its kind and a radius) and the fallback (ask the user). It does not depend on a web search tool: "if you have one".

## D3. Be honest about what the results are

A station search is around the station, not the landmark. The description tells the model to say so, and that a radius of 500 or 1,000 m keeps the results close to it. The server can't know the distance to the landmark, so it reports nothing about it.

## D4. The wording stays within the rules

The description does not mention challenge handling, Cloudflare or a solver, nor how tabelog.com organises landmarks.
