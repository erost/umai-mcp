# restaurant-details Specification

## Purpose

Gives MCP clients one restaurant's details from its tabelog.com page (address, opening hours, closing days, budget, phone, reservations, access and more) by id or URL as a search returns them, falling back to the search summary when the page can't be retrieved, and keeps what searches and lookups learn in memory.

## Requirements

### Requirement: The get_restaurant_details tool returns one restaurant's details
The server SHALL offer an MCP tool `get_restaurant_details` with one argument, `restaurant`: a tabelog restaurant id (digits, e.g. `13009310`) or the URL of its page on `tabelog.com`, as a search result gives them. It SHALL fetch at most one restaurant page per call, and only when called. The reply SHALL have a `status`, the restaurant's `id`, `url` and `name`, its search `summary` when a recent search listed it, and its `details` when `status` is `complete`.

#### Scenario: Tool call by id
- **WHEN** `get_restaurant_details` is called with `restaurant` `13009310`
- **THEN** the reply holds `status`, `id` `13009310`, the page `url` and the `name`

#### Scenario: Tool call by URL
- **WHEN** it is called with `https://tabelog.com/tokyo/A1303/A130302/13009310/`
- **THEN** the reply is the same as for the id `13009310`

#### Scenario: Not a restaurant
- **WHEN** it is called with `restaurant` `ueno` or with the URL `https://example.com/tokyo/A1303/A130302/13009310/`
- **THEN** no request is sent, and the tool returns an error whose text is `{"error": "invalid_query", "fields": ["restaurant"]}`

### Requirement: A bare id is resolved through tabelog's redirect
When `restaurant` is an id that no recent search listed, the tool SHALL find the restaurant's page by resolving the id through the access layer, with one request that is not a page fetch. An id that tabelog.com does not know SHALL be reported as `restaurant_not_found`, whether or not pages are being challenged. An id a recent search listed SHALL use that result's URL and send no such request.

#### Scenario: Id never seen in a search
- **GIVEN** no search listed restaurant `13009310`
- **WHEN** the tool is called with `13009310`
- **THEN** its page path is `/tokyo/A1303/A130302/13009310/`, taken from the redirect of its detail address

#### Scenario: Id seen in a search
- **GIVEN** a search listed restaurant `13009310` with its URL
- **WHEN** the tool is called with `13009310`
- **THEN** the page is requested at that URL's path, with no id lookup before it

#### Scenario: Unknown id
- **WHEN** the tool is called with `99999999`, and tabelog.com answers its detail address with 404
- **THEN** the tool returns an error whose text is `{"error": "restaurant_not_found"}`, even when the solver is off

### Requirement: Complete details come from the restaurant page's 店舗情報 table
When the restaurant page is retrieved, the reply SHALL have `status` `complete` and `details` read from the page's 店舗情報 table: `address`, `opening_hours`, `closed_days`, `budget`, `phone`, `reservations` and `access`. The reply's `name` SHALL be the one the page shows.

#### Scenario: Details with a page
- **WHEN** the tool is called with the id of a restaurant whose page is retrieved
- **THEN** the reply has `status` `complete`, and `details` with its address, opening hours, closed days, budget, phone, reservations and access

#### Scenario: Not a restaurant page
- **WHEN** the page that is retrieved has no 店舗情報 table
- **THEN** the tool returns an error whose text is `{"error": "tabelog_unavailable"}`, and the detail is logged

### Requirement: Details hold the page's text, and only what it shows
Each details value SHALL be the text the page shows, NFKC-normalised, with line breaks kept; opening hours are not split into structured days. When the table shows them, `details` SHALL also have `seats`, `private_rooms`, `smoking`, `payment_methods`, `service_charge`, `parking`, `website` and `opened`. A row the page does not show, or shows as missing, SHALL be absent from `details`, not empty text.

#### Scenario: Extra rows
- **WHEN** the page's table also shows seats and payment methods
- **THEN** `details` has `seats` and `payment_methods`, and no other extra field

#### Scenario: Missing values
- **WHEN** the table has no phone row
- **THEN** `details` has no `phone`

#### Scenario: Text as shown
- **WHEN** the page shows opening hours on several lines
- **THEN** `opening_hours` is that text, with its line breaks

### Requirement: Details that cannot be retrieved fall back to the search summary
When the restaurant page cannot be retrieved because tabelog.com challenged the request and it could not be solved, the tool SHALL, if a recent search listed the restaurant, return `status` `partial` with the `summary` and without `details` and without any note text. Otherwise it SHALL return an error whose text is `{"error": "tabelog_blocked"}`. Other failures SHALL NOT fall back: an unreachable or failing tabelog.com is reported as `tabelog_unreachable` or `tabelog_unavailable`.

#### Scenario: Blocked, restaurant seen in a search
- **GIVEN** the solver is off, or fails
- **AND** a search within the cache window listed the restaurant
- **WHEN** the tool is called with its id
- **THEN** the reply has `status` `partial` and the search summary, and no `details`

#### Scenario: Blocked, restaurant not seen
- **GIVEN** the solver is off, or fails
- **AND** no search within the cache window listed the restaurant
- **WHEN** the tool is called with its id
- **THEN** the tool returns an error whose text is `{"error": "tabelog_blocked"}`

#### Scenario: Unreachable is not partial
- **GIVEN** a search listed the restaurant
- **WHEN** the page request fails because tabelog.com cannot be reached
- **THEN** the tool returns an error whose text is `{"error": "tabelog_unreachable"}`

### Requirement: A restaurant page that is gone is reported as not found
When the restaurant page was actually answered with 404, the tool SHALL return an error whose text is `{"error": "restaurant_not_found"}`, even if a recent search listed the restaurant.

#### Scenario: Listed, then gone
- **GIVEN** a search listed the restaurant
- **WHEN** the tool is called and tabelog.com answers its page with 404
- **THEN** the tool returns an error whose text is `{"error": "restaurant_not_found"}`

### Requirement: Failed calls are reported with error codes
When `get_restaurant_details` fails, the tool SHALL return an error result whose text is a JSON object with an `error` field holding a stable code, and only the fields that code defines, in the same form as `search_restaurants`. The codes SHALL be `tabelog_unreachable`, `tabelog_unavailable`, `tabelog_blocked`, `restaurant_not_found` and `invalid_query`. It SHALL contain no prose and SHALL NOT mention Cloudflare, the solver, HTTP statuses or paths. The details SHALL be logged.

#### Scenario: Error text
- **WHEN** a call fails with `restaurant_not_found`
- **THEN** the error text is exactly `{"error": "restaurant_not_found"}`

### Requirement: Restaurant details are kept in memory
The server SHALL keep each restaurant's details in memory for the configured restaurant cache TTL (`UMAI_MCP_RESTAURANT_CACHE_TTL`, in seconds, default `43200`), and SHALL answer a repeated call for that restaurant within the window without sending any request. The TTL `0` SHALL disable keeping both details and search summaries. A `partial` reply SHALL NOT be kept as details. Entries SHALL be limited in number, dropping the oldest first. Nothing SHALL be written to disk.

#### Scenario: Asked again
- **GIVEN** the details of a restaurant were fetched within the restaurant cache window
- **WHEN** the tool is called again with the same id, or with its URL
- **THEN** no request is sent, and the reply is the same

#### Scenario: Asked again after the window
- **WHEN** the tool is called again for it after the window has passed
- **THEN** its page is requested again

#### Scenario: Partial is retried
- **GIVEN** a call returned `partial`
- **WHEN** the tool is called again for the same restaurant
- **THEN** its page is requested again

#### Scenario: Cache disabled
- **GIVEN** `UMAI_MCP_RESTAURANT_CACHE_TTL` is `0`
- **WHEN** the tool is called for a restaurant listed in a search
- **THEN** its page is requested, and if it is blocked the tool returns `tabelog_blocked`, not a partial reply

#### Scenario: Not persisted
- **WHEN** the server restarts
- **THEN** no restaurant details or summaries are kept

### Requirement: The tool description states what partial means
The `get_restaurant_details` tool description SHALL state that `complete` includes the restaurant page's details, that `partial` holds only the search summary because the full details could not be retrieved, and the error codes. It SHALL NOT say why they could not be retrieved, and SHALL NOT mention Cloudflare, a solver or challenges.

#### Scenario: Listed tool
- **WHEN** a client lists the server's tools
- **THEN** the description of `get_restaurant_details` names `complete`, `partial`, "could not be retrieved", `tabelog_blocked` and `restaurant_not_found`, and has none of `Cloudflare`, `solver` or `challenge`
